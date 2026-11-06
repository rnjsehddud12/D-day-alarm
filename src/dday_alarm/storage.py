"""data.json 로드/저장. 원자적 저장, 백업, 손상 파일 처리, 마이그레이션. Qt를 import하지 않는다."""

import json
import logging
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from dday_alarm.models import AppData

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 4
DATA_DIR_ENV = "DDAY_ALARM_DATA_DIR"


def _migrate_v1_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    """표시 설정 추가: always_on_top, dday_show_minutes."""
    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        return raw  # 형식 오류는 로드 단계에서 손상으로 처리한다.
    defaults = {"always_on_top": True, "dday_show_minutes": False}
    return {**raw, "settings": {**defaults, **settings}}


def _migrate_v2_to_v3(raw: dict[str, Any]) -> dict[str, Any]:
    """알림 기록 추가: milestone.notified_hours. 형식 오류는 로드 단계에서 손상으로 처리한다."""
    projects = raw.get("projects", [])
    for project in projects if isinstance(projects, list) else []:
        milestones = project.get("milestones", []) if isinstance(project, dict) else []
        for milestone in milestones if isinstance(milestones, list) else []:
            if isinstance(milestone, dict):
                milestone.setdefault("notified_hours", [])
    return raw


def _migrate_v3_to_v4(raw: dict[str, Any]) -> dict[str, Any]:
    """표시 설정 추가: show_all_projects. 지금처럼 "외 N개"로 시작한다."""
    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        return raw  # 형식 오류는 로드 단계에서 손상으로 처리한다.
    return {**raw, "settings": {"show_all_projects": False, **settings}}


# {이전 버전: 다음 버전으로 올리는 함수}. 스키마를 바꿀 때 여기에 추가한다.
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: _migrate_v1_to_v2,
    2: _migrate_v2_to_v3,
    3: _migrate_v3_to_v4,
}

# 파일 내용이 잘못되었을 때 나는 예외. OSError는 내용 문제가 아니므로 포함하지 않는다.
_INVALID_CONTENT_ERRORS = (ValueError, TypeError, KeyError, AttributeError)


@dataclass(slots=True)
class LoadResult:
    data: AppData = field(default_factory=AppData)
    corrupt_backup: Path | None = None  # 손상 파일을 옮긴 위치. 있으면 UI가 사용자에게 알린다.


def data_dir() -> Path:
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "DdayAlarm"


def data_path() -> Path:
    return data_dir() / "data.json"


def load() -> LoadResult:
    """data.json을 읽는다. 파일이 없으면 빈 데이터, 내용이 잘못되었으면 옮겨 두고 빈 데이터.

    읽기 자체가 실패한 경우(OSError)는 파일이 멀쩡할 수 있으므로 그대로 올린다.
    여기서 빈 데이터를 돌려주면 다음 저장 때 사용자 데이터를 덮어쓰게 된다.
    """
    path = data_path()
    try:
        # 메모장이 붙이는 BOM도 허용한다.
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return LoadResult()
    except UnicodeDecodeError as error:
        return _set_aside_corrupt(path, error)

    try:
        return LoadResult(data=_parse(text))
    except _INVALID_CONTENT_ERRORS as error:
        return _set_aside_corrupt(path, error)


def save(data: AppData) -> None:
    """임시 파일에 다 쓴 뒤 교체한다. 실패하면 OSError가 올라가고 기존 data.json은 그대로다."""
    path = data_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    payload = {"schema_version": SCHEMA_VERSION, **data.to_dict()}
    try:
        with tmp_path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _parse(text: str) -> AppData:
    raw = json.loads(text)
    if not isinstance(raw, dict):
        raise ValueError("최상위가 객체가 아님")
    migrated = _migrate(raw)
    body = {key: value for key, value in migrated.items() if key != "schema_version"}
    return AppData.from_dict(body)


def _migrate(raw: dict[str, Any]) -> dict[str, Any]:
    version = raw.get("schema_version")
    if type(version) is not int or version < 1:
        raise ValueError(f"schema_version 오류: {version!r}")
    if version > SCHEMA_VERSION:
        raise ValueError(f"이 앱보다 새로운 스키마: {version}")
    while version < SCHEMA_VERSION:
        if version not in MIGRATIONS:
            raise ValueError(f"마이그레이션 없음: {version}")
        raw = MIGRATIONS[version](raw)
        version += 1
    return raw


def _set_aside_corrupt(path: Path, error: Exception) -> LoadResult:
    backup = _corrupt_backup_path(path)
    os.replace(path, backup)
    logger.warning("data.json을 읽을 수 없어 %s로 옮겼습니다: %s", backup, error)
    return LoadResult(corrupt_backup=backup)


def _corrupt_backup_path(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"data.corrupt-{stamp}.json")
    count = 1
    # 같은 초에 또 깨져도 앞서 옮겨 둔 파일을 덮어쓰지 않는다.
    while candidate.exists():
        candidate = path.with_name(f"data.corrupt-{stamp}-{count}.json")
        count += 1
    return candidate
