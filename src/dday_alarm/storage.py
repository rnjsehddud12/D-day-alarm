"""data.json 로드/저장. 원자적 저장, 백업, 손상 파일 처리, 마이그레이션. Qt를 import하지 않는다."""

import json
import logging
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from dday_alarm.models import AppData

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 6
DATA_DIR_ENV = "DDAY_ALARM_DATA_DIR"
BACKUP_DIR_NAME = "backups"
BACKUP_KEEP = 10  # 종류(날짜별, 가져오기 전, Claude 변경 전)마다 남기는 개수
DAILY_BACKUP_PREFIX = "data-"
IMPORT_BACKUP_PREFIX = "before-import-"
CLAUDE_BACKUP_PREFIX = "before-claude-"
# 백신이나 검색 색인이 파일을 잠깐 잡고 있으면 교체가 거부된다.
# 화면이 멈춰 보이지 않게 합쳐서 0.3초만 기다린다.
REPLACE_RETRY_DELAYS_S = (0.05, 0.1, 0.15)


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


def _migrate_v4_to_v5(raw: dict[str, Any]) -> dict[str, Any]:
    """표시 설정 추가: theme. 지금처럼 어두운 화면으로 시작한다."""
    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        return raw  # 형식 오류는 로드 단계에서 손상으로 처리한다.
    return {**raw, "settings": {"theme": "dark", **settings}}


def _migrate_v5_to_v6(raw: dict[str, Any]) -> dict[str, Any]:
    """알림 시각(settings.notify_hour)과 자동 완료(milestone.auto_done) 추가."""
    projects = raw.get("projects", [])
    for project in projects if isinstance(projects, list) else []:
        milestones = project.get("milestones", []) if isinstance(project, dict) else []
        for milestone in milestones if isinstance(milestones, list) else []:
            if isinstance(milestone, dict):
                milestone.setdefault("auto_done", False)
    settings = raw.get("settings", {})
    if not isinstance(settings, dict):
        return raw  # 형식 오류는 로드 단계에서 손상으로 처리한다.
    return {**raw, "settings": {"notify_hour": 9, **settings}}


# {이전 버전: 다음 버전으로 올리는 함수}. 스키마를 바꿀 때 여기에 추가한다.
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: _migrate_v1_to_v2,
    2: _migrate_v2_to_v3,
    3: _migrate_v3_to_v4,
    4: _migrate_v4_to_v5,
    5: _migrate_v5_to_v6,
}

# 파일 내용이 잘못되었을 때 나는 예외. OSError는 내용 문제가 아니므로 포함하지 않는다.
_INVALID_CONTENT_ERRORS = (ValueError, TypeError, KeyError, AttributeError)


class InvalidDataError(ValueError):
    """가져오려는 파일이 이 앱의 데이터가 아니거나 내용이 잘못되었다."""


@dataclass(slots=True)
class LoadResult:
    data: AppData = field(default_factory=AppData)
    corrupt_backup: Path | None = None  # 손상 파일을 옮긴 위치. 있으면 UI가 사용자에게 알린다.


@dataclass(frozen=True, slots=True)
class BackupInfo:
    path: Path
    prefix: str  # 백업 종류
    saved_at: datetime  # 이 내용이 마지막으로 저장된 때
    project_count: int


def data_dir() -> Path:
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "DdayAlarm"


def data_path() -> Path:
    return data_dir() / "data.json"


def backup_dir() -> Path:
    return data_dir() / BACKUP_DIR_NAME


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
    _write_atomic(data, path, before_replace=_keep_previous)


def export_data(data: AppData, target: Path) -> None:
    """data.json과 같은 형식으로 다른 곳에 저장한다. 실패하면 OSError가 올라간다."""
    _write_atomic(data, target)


def read_export(source: Path) -> AppData:
    """내보낸 파일이나 백업을 읽는다. 사용자의 파일이므로 잘못되었어도 옮기거나 고치지 않는다."""
    try:
        return _parse(source.read_text(encoding="utf-8-sig"))
    except _INVALID_CONTENT_ERRORS as error:
        raise InvalidDataError(str(error)) from error


def list_backups() -> list[BackupInfo]:
    """되돌릴 수 있는 백업. 최근 상태부터. 읽을 수 없는 파일은 뺀다."""
    backups = []
    for prefix in (DAILY_BACKUP_PREFIX, IMPORT_BACKUP_PREFIX, CLAUDE_BACKUP_PREFIX):
        for path in backup_dir().glob(f"{prefix}[0-9]*.json"):
            try:
                count = len(read_export(path).projects)
                # 날짜별 백업은 원본의 수정 시각까지 복사하므로 이름보다 정확하다.
                saved_at = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
            except (InvalidDataError, OSError) as error:
                logger.warning("백업을 읽지 못했습니다 (%s): %s", path, error)
                continue
            backups.append(BackupInfo(path, prefix, saved_at, count))
    return sorted(backups, key=lambda backup: backup.saved_at, reverse=True)


def backup_before_import(data: AppData) -> Path:
    """가져오기로 바뀌기 직전 상태를 남긴다. 실패하면 OSError가 올라가므로 가져오지 않아야 한다."""
    return _backup_now(data, IMPORT_BACKUP_PREFIX)


def backup_before_claude(data: AppData) -> Path:
    """Claude가 지우거나 덮어쓰기 직전 상태를 남긴다. 실패하면 OSError가 올라간다."""
    return _backup_now(data, CLAUDE_BACKUP_PREFIX)


def _backup_now(data: AppData, prefix: str) -> Path:
    directory = backup_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = directory / f"{prefix}{stamp}.json"
    _write_atomic(data, target)
    _prune_backups(prefix)
    return target


def _write_atomic(
    data: AppData, path: Path, before_replace: Callable[[Path], None] | None = None
) -> None:
    tmp_path = path.with_name(path.name + ".tmp")
    payload = {"schema_version": SCHEMA_VERSION, **data.to_dict()}
    try:
        with tmp_path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        if before_replace is not None:
            before_replace(path)
        _replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _replace(source: Path, target: Path) -> None:
    """os.replace. 다른 프로그램이 잠깐 막으면 다시 시도하고, 계속 막히면 PermissionError."""
    for delay in REPLACE_RETRY_DELAYS_S:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(source, target)


def _keep_previous(path: Path) -> None:
    if not path.exists():
        return
    shutil.copy2(path, path.with_name(path.name + ".bak"))
    try:
        _backup_daily(path)
    except OSError:
        # 백업을 못 했다고 사용자의 변경까지 잃으면 안 된다.
        logger.exception("날짜별 백업을 만들지 못했습니다")


def _backup_daily(path: Path) -> None:
    """그날 처음 저장할 때, 바뀌기 전 내용을 하루 하나씩 남긴다."""
    directory = backup_dir()
    target = directory / f"{DAILY_BACKUP_PREFIX}{datetime.now():%Y%m%d}.json"
    if target.exists():
        return
    directory.mkdir(parents=True, exist_ok=True)
    # 복사하다 멈춘 파일이 정상 백업으로 보이지 않게 한다.
    tmp_path = target.with_name(target.name + ".tmp")
    try:
        shutil.copy2(path, tmp_path)
        _replace(tmp_path, target)
    finally:
        tmp_path.unlink(missing_ok=True)
    _prune_backups(DAILY_BACKUP_PREFIX)


def _prune_backups(prefix: str) -> None:
    # 앱이 만든 이름만 지운다. 이름에 날짜가 있어서 이름순이 곧 시간순이다.
    backups = sorted(backup_dir().glob(f"{prefix}[0-9]*.json"))
    for old in backups[:-BACKUP_KEEP]:
        try:
            old.unlink()
        except OSError:
            logger.warning("오래된 백업을 지우지 못했습니다: %s", old)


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
