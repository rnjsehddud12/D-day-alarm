"""프로젝트 템플릿 (SPEC §7.1). 코드가 아니라 JSON 데이터로 정의한다. Qt를 import하지 않는다.

기본 템플릿은 패키지의 templates.json에 있다. 데이터 폴더의 templates.json도 함께 읽는다.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from dday_alarm.logic import DEFAULT_DUE_TIME, MilestoneInput, due_from_local
from dday_alarm.models import Category, MilestoneKind

logger = logging.getLogger(__name__)

BUILTIN_PATH = Path(__file__).with_name("templates.json")
USER_FILE_NAME = "templates.json"


@dataclass(frozen=True, slots=True)
class TemplateStep:
    title: str
    kind: MilestoneKind
    offset_days: int


@dataclass(frozen=True, slots=True)
class Template:
    id: str
    name: str
    category: Category
    steps: tuple[TemplateStep, ...]


def _parse_step(raw: Any) -> TemplateStep:
    if not isinstance(raw, dict):
        raise ValueError("단계가 객체가 아님")
    title, offset = raw.get("title"), raw.get("offset_days", 0)
    if not isinstance(title, str) or not title.strip():
        raise ValueError("단계 이름 없음")
    if type(offset) is not int or offset < 0:
        raise ValueError(f"offset_days 오류: {offset!r}")
    return TemplateStep(title.strip(), MilestoneKind(raw.get("kind", "goal")), offset)


def _parse_template(raw: Any) -> Template:
    if not isinstance(raw, dict):
        raise ValueError("템플릿이 객체가 아님")
    template_id, name, steps = raw.get("id"), raw.get("name"), raw.get("steps")
    if not isinstance(template_id, str) or not isinstance(name, str) or not name.strip():
        raise ValueError("id나 name 없음")
    if not isinstance(steps, list) or not steps:
        raise ValueError("단계 없음")
    return Template(
        template_id,
        name.strip(),
        Category(raw.get("category", "general")),
        tuple(_parse_step(step) for step in steps),
    )


def _read(path: Path) -> list[Template]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, list):
        raise ValueError("최상위가 목록이 아님")
    return [_parse_template(item) for item in raw]


def load_templates(user_dir: Path | None = None) -> list[Template]:
    """기본 템플릿 뒤에 사용자 템플릿을 붙인다. 같은 id면 사용자 것이 기본을 대신한다.

    사용자 파일이 잘못되었으면 무시하고 기록만 남긴다. 템플릿 때문에 앱이 멈추면 안 된다.
    """
    templates = {template.id: template for template in _read(BUILTIN_PATH)}
    user_path = user_dir / USER_FILE_NAME if user_dir is not None else None
    if user_path is not None and user_path.exists():
        try:
            for template in _read(user_path):
                templates[template.id] = template
        except (OSError, ValueError) as error:
            logger.warning("사용자 템플릿을 읽지 못했습니다 (%s): %s", user_path, error)
    return list(templates.values())


def template_milestones(template: Template, start: date) -> tuple[MilestoneInput, ...]:
    """시작일에서 각 단계의 간격만큼 떨어진 날로 미리 채운다. 시각은 기본 23:59."""
    return tuple(
        MilestoneInput(
            title=step.title,
            due=due_from_local(start + timedelta(days=step.offset_days), DEFAULT_DUE_TIME),
            kind=step.kind,
        )
        for step in template.steps
    )
