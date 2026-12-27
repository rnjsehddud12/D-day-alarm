"""Claude가 보내는 일정 명령 (SPEC §8). Qt를 import하지 않는다.

검사를 모두 마친 뒤에만 데이터를 바꾼다. 그래서 실패한 명령은 아무것도 바꾸지 않는다.
앱이 켜져 있으면 앱이, 꺼져 있으면 MCP 서버가 같은 함수를 부른다.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path, PureWindowsPath
from typing import Any, TypeVar

from dday_alarm.logic import (
    DEFAULT_MILESTONE_TITLE,
    MilestoneInput,
    ProjectInput,
    add_project,
    archive_project,
    complete_project,
    dday_info,
    dday_label,
    delete_project,
    due_from_local,
    find_project,
    has_due_time,
    new_resource,
    normalize_url,
    project_progress,
    restore_project,
    set_memo,
    set_milestone_done,
    set_pinned,
    sorted_active_projects,
    sorted_milestones,
    stored_projects,
    update_project,
)
from dday_alarm.models import (
    AppData,
    Category,
    Milestone,
    MilestoneKind,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
)
from dday_alarm.templates import load_templates, template_milestones
from dday_alarm.ui.theme import PROJECT_COLORS

E = TypeVar("E", bound=StrEnum)
T = TypeVar("T", Milestone, Resource)

MAX_ITEMS = 100  # 한 번에 추가하는 단계나 연결 수


class CommandError(Exception):
    """명령을 실행할 수 없다. 메시지는 Claude와 사용자에게 그대로 보인다."""


@dataclass(frozen=True, slots=True)
class Context:
    data: AppData
    now: datetime
    user_dir: Path | None = None  # 사용자 템플릿이 있는 폴더
    # 되돌리기 어려운 변경 직전에 부른다. 실패하면 예외를 올려서 변경을 막는다.
    before_destructive: Callable[[], None] = lambda: None


# --- 인자 검사


class Args:
    """받은 인자를 꺼내며 타입을 확인한다. 모르는 인자는 오타일 수 있으므로 거절한다."""

    def __init__(self, raw: Any, allowed: Iterable[str], where: str = "인자") -> None:
        if not isinstance(raw, dict):
            raise CommandError(f"{where}가 객체가 아닙니다")
        unknown = sorted(set(raw) - set(allowed))
        if unknown:
            raise CommandError(f"{where}에 알 수 없는 항목이 있습니다: {', '.join(unknown)}")
        self._raw = raw
        self._where = where

    def __contains__(self, key: str) -> bool:
        return self._raw.get(key) is not None

    def _value(self, key: str, expected: type, required: bool) -> Any:
        value = self._raw.get(key)
        if value is None:
            if required:
                raise CommandError(f"{self._where}에 {key}이(가) 필요합니다")
            return None
        if type(value) is not expected:
            raise CommandError(f"{key}의 형식이 올바르지 않습니다: {value!r}")
        return value

    def text(self, key: str, required: bool = False) -> str | None:
        value = self._value(key, str, required)
        if value is not None and any("\ud800" <= character <= "\udfff" for character in value):
            raise CommandError(
                f"{key}에 저장할 수 없는 글자가 있습니다"
            )  # 저장이 계속 실패하게 된다.
        if required and not value.strip():
            raise CommandError(f"{key}이(가) 비어 있습니다")
        return value

    def flag(self, key: str) -> bool | None:
        return self._value(key, bool, False)

    def items(self, key: str, required: bool = False) -> list[Any]:
        value = self._value(key, list, required) or []
        if required and not value:
            raise CommandError(f"{key}이(가) 비어 있습니다")
        if len(value) > MAX_ITEMS:
            raise CommandError(f"{key}은(는) 한 번에 {MAX_ITEMS}개까지 넣을 수 있습니다")
        return value

    def choice(self, key: str, enum_type: type[E]) -> E | None:
        value = self.text(key)
        if value is None:
            return None
        try:
            return enum_type(value)
        except ValueError:
            names = ", ".join(enum_type)
            raise CommandError(f"{key}은(는) {names} 중 하나여야 합니다: {value!r}") from None


def parse_due(text: str) -> datetime:
    """ "2026-12-31"이면 그날 끝(시각 없음), "2026-12-31T17:00"이면 그 시각(로컬)."""
    try:
        if len(text) == 10:
            return due_from_local(date.fromisoformat(text))
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo else parsed.astimezone()
    except (ValueError, OverflowError, OSError):
        raise CommandError(
            f"날짜를 읽을 수 없습니다: {text!r} (YYYY-MM-DD 또는 YYYY-MM-DDTHH:MM)"
        ) from None


def _parse_color(text: str) -> str:
    if len(text) != 7 or text[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in text[1:]):
        raise CommandError(f"색은 #RRGGBB 형식이어야 합니다: {text!r}")
    return text.upper()


def _parse_milestones(raw: list[Any]) -> list[tuple[MilestoneInput, bool]]:
    """(단계, 종류를 직접 정했는지) 목록."""
    result = []
    for item in raw:
        args = Args(item, ("title", "due", "kind", "auto_done"), "단계")
        kind = args.choice("kind", MilestoneKind)
        due = parse_due(args.text("due", required=True))
        title = args.text("title", required=True).strip()
        auto_done = args.flag("auto_done") or False
        values = MilestoneInput(title, due, kind or MilestoneKind.GOAL, auto_done=auto_done)
        result.append((values, kind is not None))
    return result


def _parse_resources(raw: list[Any]) -> list[Resource]:
    """경로가 있는지는 MCP 서버가 먼저 확인한다. 느린 드라이브 때문에 앱이 멈추지 않게 한다."""
    result = []
    for item in raw:
        args = Args(item, ("type", "target", "label"), "연결")
        resource_type = args.choice("type", ResourceType)
        target = args.text("target", required=True).strip()
        if resource_type is None:
            raise CommandError("연결에 type이 필요합니다")
        if resource_type is ResourceType.URL:
            url = normalize_url(target)
            if url is None:
                raise CommandError(f"열 수 있는 http(s) 주소가 아닙니다: {target!r}")
            target = url
        elif not PureWindowsPath(target).is_absolute():
            raise CommandError(f"전체 경로가 필요합니다: {target!r}")
        result.append(new_resource(resource_type, target, args.text("label") or ""))
    return result


def _project(context: Context, args: Args) -> Project:
    project_id = args.text("project_id", required=True)
    project = find_project(context.data, project_id)
    if project is None:
        raise CommandError(f"프로젝트를 찾을 수 없습니다: {project_id!r} (list_projects로 확인)")
    return project


def _pick(items: list[T], ids: list[Any], name: str) -> list[T]:
    by_id = {item.id: item for item in items}
    missing = [
        str(item_id) for item_id in ids if not isinstance(item_id, str) or item_id not in by_id
    ]
    if missing:
        raise CommandError(f"{name}을(를) 찾을 수 없습니다: {', '.join(missing)}")
    return [by_id[item_id] for item_id in dict.fromkeys(ids)]


# --- 결과


def _milestone_view(milestone: Milestone, now: datetime) -> dict[str, Any]:
    timed = has_due_time(milestone.due, now)
    local = milestone.due.astimezone(now.tzinfo)
    return {
        "id": milestone.id,
        "title": milestone.title,
        "kind": milestone.kind.value,
        "due": local.isoformat(timespec="minutes") if timed else local.date().isoformat(),
        "dday": "완료" if milestone.done else dday_label(milestone.due, now),
        "done": milestone.done,
        "auto_done": milestone.auto_done,
    }


def project_view(project: Project, now: datetime) -> dict[str, Any]:
    progress = project_progress(project, now)
    return {
        "id": project.id,
        "name": project.name,
        "category": project.category.value,
        "status": project.status.value,
        "pinned": project.pinned,
        "color": project.color,
        "dday": dday_info(project, now).label,
        "progress": progress.text if progress else None,
        "milestones": [_milestone_view(item, now) for item in sorted_milestones(project)],
        "resources": [
            {"id": item.id, "type": item.type.value, "label": item.label, "target": item.target}
            for item in project.resources
        ],
        "memo": project.memo,
    }


# --- 명령


class ListScope(StrEnum):
    ACTIVE = "active"
    STORED = "stored"
    ALL = "all"


def _list_projects(context: Context, args: Args) -> dict[str, Any]:
    scope = args.choice("scope", ListScope) or ListScope.ACTIVE
    projects: list[Project] = []
    if scope is not ListScope.STORED:
        projects += sorted_active_projects(context.data.projects)
    if scope is not ListScope.ACTIVE:
        projects += stored_projects(context.data.projects)
    return {
        "now": context.now.isoformat(timespec="minutes"),
        "projects": [project_view(project, context.now) for project in projects],
    }


def _list_templates(context: Context, args: Args) -> dict[str, Any]:
    return {
        "templates": [
            {
                "id": template.id,
                "name": template.name,
                "category": template.category.value,
                "steps": [
                    {"title": step.title, "offset_days": step.offset_days}
                    for step in template.steps
                ],
            }
            for template in load_templates(context.user_dir)
        ]
    }


def _least_used_color(data: AppData) -> str:
    used = [project.color.upper() for project in data.projects if project.status == "active"]
    return min((color for color, _ in PROJECT_COLORS), key=lambda color: used.count(color.upper()))


def _merged(
    project: Project | None, new: list[tuple[MilestoneInput, bool]]
) -> list[MilestoneInput]:
    """기존 단계 뒤에 새 단계를 더한다. 정하지 않은 종류는 날짜 순서로 정한다 (SPEC §5.3a)."""
    existing = [
        (MilestoneInput.of(item), False) for item in (project.milestones if project else [])
    ]
    ordered = sorted([*existing, *new], key=lambda pair: pair[0].due)
    result = []
    for index, (item, fixed) in enumerate(ordered):
        first, last = index == 0, index == len(ordered) - 1
        kind = item.kind
        if not fixed and item.id is None:
            kind = MilestoneKind.WAYPOINT
            if last:
                kind = MilestoneKind.GOAL
            elif first:
                kind = MilestoneKind.START
        elif not fixed and kind is MilestoneKind.GOAL and not last:
            # 목적지 뒤에 단계가 생기면 출발이나 경유로 바꾼다. 추가/수정 창과 같은 규칙이다.
            kind = MilestoneKind.START if first else MilestoneKind.WAYPOINT
        result.append(replace(item, kind=kind))
    return result


def _rewrite(project: Project, milestones: list[MilestoneInput]) -> None:
    update_project(project, ProjectInput(project.name, project.color, tuple(milestones)))


def _add_project(context: Context, args: Args) -> dict[str, Any]:
    name = args.text("name", required=True)
    category = args.choice("category", Category)
    color = args.text("color")
    milestones = _parse_milestones(args.items("milestones"))
    resources = _parse_resources(args.items("resources"))
    memo = args.text("memo")
    template_id, start = args.text("template_id"), args.text("template_start")
    if template_id is not None:
        if milestones:
            raise CommandError("template_id와 milestones는 함께 쓸 수 없습니다")
        template = next((t for t in load_templates(context.user_dir) if t.id == template_id), None)
        if template is None:
            raise CommandError(f"템플릿을 찾을 수 없습니다: {template_id!r}")
        day = parse_due(start).astimezone().date() if start else context.now.date()
        milestones = [(item, True) for item in template_milestones(template, day)]
        category = category or template.category
    elif start is not None:
        raise CommandError("template_start는 template_id와 함께 써야 합니다")
    color = _parse_color(color) if color else _least_used_color(context.data)

    values = ProjectInput(
        name, color, tuple(_merged(None, milestones)), tuple(_unique(resources)), category
    )
    project = add_project(context.data, values)
    if memo:
        set_memo(project, memo)
    return {"project": project_view(project, context.now)}


def _update_project(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    name = args.text("name")
    if name is not None and not name.strip():
        raise CommandError("name이(가) 비어 있습니다")
    category = args.choice("category", Category)
    color = args.text("color")
    color = _parse_color(color) if color else None
    memo, pinned = args.text("memo"), args.flag("pinned")
    status = args.choice("status", ProjectStatus)

    if memo is not None and project.memo and memo != project.memo:
        context.before_destructive()  # 적어 둔 메모를 덮어쓴다.
    if name is not None:
        project.name = name.strip()
    if category is not None:
        project.category = category
    if color is not None:
        project.color = color
    if memo is not None:
        set_memo(project, memo)
    if pinned is not None:
        set_pinned(project, pinned)
    if status is not None and status is not project.status:
        if status is ProjectStatus.ACTIVE:
            restore_project(project)
        elif status is ProjectStatus.DONE:
            complete_project(project, context.now)
        else:
            archive_project(project)
    return {"project": project_view(project, context.now)}


def _delete_project(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    if args.text("name", required=True).strip() != project.name:
        # id를 헷갈려 다른 프로젝트를 지우지 않게 이름도 확인한다.
        raise CommandError(f"이름이 다릅니다. 이 id의 프로젝트는 '{project.name}'입니다")
    context.before_destructive()
    delete_project(context.data, project.id)
    return {"deleted": project.name}


def _add_milestones(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    new = _parse_milestones(args.items("milestones", required=True))
    _rewrite(project, _merged(project, new))
    return {"project": project_view(project, context.now)}


def _update_milestone(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    (target,) = _pick(project.milestones, [args.text("milestone_id", required=True)], "단계")
    title, due = args.text("title"), args.text("due")
    new_due = parse_due(due) if due else target.due
    kind, done = args.choice("kind", MilestoneKind), args.flag("done")
    auto_done = args.flag("auto_done")
    inputs = []
    for item in project.milestones:
        values = MilestoneInput.of(item)
        if item is target:
            values = replace(
                values,
                title=item.title if title is None else title.strip() or DEFAULT_MILESTONE_TITLE,
                due=new_due,
                kind=kind or item.kind,
                auto_done=item.auto_done if auto_done is None else auto_done,
            )
        inputs.append(values)
    _rewrite(project, inputs)
    if done is not None and done != target.done:
        set_milestone_done(target, done, context.now)
    return {"project": project_view(project, context.now)}


def _delete_milestones(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    targets = _pick(project.milestones, args.items("milestone_ids", required=True), "단계")
    removed = {item.id for item in targets}
    context.before_destructive()
    project.milestones = [item for item in project.milestones if item.id not in removed]
    return {
        "deleted": [item.title for item in targets],
        "project": project_view(project, context.now),
    }


def _unique(resources: list[Resource], existing: Iterable[Resource] = ()) -> list[Resource]:
    seen = {(item.type, item.target) for item in existing}
    result = []
    for item in resources:
        if (item.type, item.target) not in seen:
            seen.add((item.type, item.target))
            result.append(item)
    return result


def _add_resources(context: Context, args: Args) -> dict[str, Any]:
    project = _project(context, args)
    resources = _parse_resources(args.items("resources", required=True))
    added = _unique(resources, project.resources)
    project.resources.extend(added)
    return {
        "added": len(added),
        "already_linked": len(resources) - len(added),
        "project": project_view(project, context.now),
    }


def _delete_resources(context: Context, args: Args) -> dict[str, Any]:
    """연결만 끊는다. 폴더나 파일 자체는 건드리지 않는다."""
    project = _project(context, args)
    targets = _pick(project.resources, args.items("resource_ids", required=True), "연결")
    removed = {item.id for item in targets}
    context.before_destructive()
    project.resources = [item for item in project.resources if item.id not in removed]
    return {
        "unlinked": [item.label for item in targets],
        "project": project_view(project, context.now),
    }


# --- 명령 목록과 설명 (MCP 도구로 그대로 보인다)


@dataclass(frozen=True, slots=True)
class Command:
    run: Callable[[Context, Args], dict[str, Any]]
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...] = ()
    read_only: bool = False
    destructive: bool = False


def _string(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _array(items: dict[str, Any], description: str) -> dict[str, Any]:
    return {"type": "array", "items": items, "description": description, "maxItems": MAX_ITEMS}


_PROJECT_ID = {"project_id": _string("list_projects가 돌려준 프로젝트 id")}
_CATEGORY = {"category": _string("분류", enum=list(Category))}
_COLOR = {"color": _string("#RRGGBB. 생략하면 앱이 고른다")}
_DUE = _string("YYYY-MM-DD(날짜만) 또는 YYYY-MM-DDTHH:MM(로컬 시각)")
_KIND = _string("출발/경유/목적지. 생략하면 날짜 순서로 정한다", enum=list(MilestoneKind))
_AUTO_DONE = {
    "type": "boolean",
    "description": "true면 때가 지났을 때 저절로 완료된다. 접수 시작, 설명회, 발표일처럼 "
    "직접 끝낼 일이 아닌 일정에 쓴다. 제출이나 시험처럼 해야 하는 일은 false(기본)",
}
_MILESTONES = _array(
    {
        "type": "object",
        "properties": {
            "title": _string("단계 이름"),
            "due": _DUE,
            "kind": _KIND,
            "auto_done": _AUTO_DONE,
        },
        "required": ["title", "due"],
        "additionalProperties": False,
    },
    "마감 단계 목록",
)
_RESOURCES = _array(
    {
        "type": "object",
        "properties": {
            "target": _string("폴더나 파일의 전체 경로, 또는 http(s) 주소"),
            "type": _string("생략하면 대상을 보고 정한다", enum=list(ResourceType)),
            "label": _string("표시 이름. 생략하면 폴더/파일 이름이나 사이트 주소"),
        },
        "required": ["target"],
        "additionalProperties": False,
    },
    "연결할 폴더, 파일, 링크",
)

COMMANDS: dict[str, Command] = {
    "list_projects": Command(
        _list_projects,
        "프로젝트와 마감 단계, 연결, 메모, 현재 시각을 읽는다. "
        "바꾸기 전에 먼저 불러 id를 확인한다.",
        {"scope": _string("active(진행 중, 기본), stored(보관함), all", enum=list(ListScope))},
        read_only=True,
    ),
    "list_templates": Command(
        _list_templates, "새 프로젝트에 쓸 수 있는 단계 템플릿을 읽는다.", {}, read_only=True
    ),
    "add_project": Command(
        _add_project,
        "프로젝트(일정)를 추가한다. 마감이 하나뿐이면 milestones에 하나만 넣는다.",
        {
            "name": _string("프로젝트 이름"),
            **_CATEGORY,
            **_COLOR,
            "milestones": _MILESTONES,
            "resources": _RESOURCES,
            "memo": _string("메모"),
            "template_id": _string("list_templates의 id. milestones와 함께 쓸 수 없다"),
            "template_start": _string("템플릿 첫 단계 날짜 YYYY-MM-DD. 생략하면 오늘"),
        },
        ("name",),
    ),
    "update_project": Command(
        _update_project,
        "프로젝트의 이름, 분류, 색, 메모, 고정, 상태를 바꾼다. 준 항목만 바뀐다. "
        "memo는 전체를 바꾸므로 덧붙이려면 기존 내용을 포함해서 보낸다.",
        {
            **_PROJECT_ID,
            "name": _string("새 이름"),
            **_CATEGORY,
            **_COLOR,
            "memo": _string("새 메모 전체"),
            "pinned": {"type": "boolean", "description": "맨 위에 고정"},
            "status": _string(
                "active(진행 중), done(완료), archived(보관)", enum=list(ProjectStatus)
            ),
        },
        ("project_id",),
        destructive=True,
    ),
    "delete_project": Command(
        _delete_project,
        "프로젝트를 삭제한다. 사용자가 삭제를 분명히 요청했을 때만 쓴다. "
        "끝난 일정이면 update_project의 status=done이 맞다.",
        {**_PROJECT_ID, "name": _string("확인용 프로젝트 이름. 정확히 같아야 한다")},
        ("project_id", "name"),
        destructive=True,
    ),
    "add_milestones": Command(
        _add_milestones,
        "프로젝트에 마감 단계를 더한다. 로드맵을 채울 때 여러 단계를 한 번에 넣는다. "
        "기존 단계는 그대로 둔다.",
        {**_PROJECT_ID, "milestones": _MILESTONES},
        ("project_id", "milestones"),
    ),
    "update_milestone": Command(
        _update_milestone,
        "단계 하나의 이름, 날짜, 종류, 완료 여부, 자동 완료를 바꾼다. 준 항목만 바뀐다.",
        {
            **_PROJECT_ID,
            "milestone_id": _string("단계 id"),
            "title": _string("새 이름"),
            "due": _DUE,
            "kind": _KIND,
            "done": {"type": "boolean", "description": "완료 여부"},
            "auto_done": _AUTO_DONE,
        },
        ("project_id", "milestone_id"),
        destructive=True,
    ),
    "delete_milestones": Command(
        _delete_milestones,
        "단계를 삭제한다. 끝난 단계는 삭제하지 말고 update_milestone의 done=true를 쓴다.",
        {**_PROJECT_ID, "milestone_ids": _array({"type": "string"}, "단계 id 목록")},
        ("project_id", "milestone_ids"),
        destructive=True,
    ),
    "add_resources": Command(
        _add_resources,
        "프로젝트에 폴더, 파일, 링크를 연결한다. 이미 연결된 것은 건너뛴다.",
        {**_PROJECT_ID, "resources": _RESOURCES},
        ("project_id", "resources"),
    ),
    "delete_resources": Command(
        _delete_resources,
        "연결을 끊는다. 실제 폴더나 파일은 지우지 않는다.",
        {**_PROJECT_ID, "resource_ids": _array({"type": "string"}, "연결 id 목록")},
        ("project_id", "resource_ids"),
        destructive=True,
    ),
}


def find_command(name: Any) -> Command:
    command = COMMANDS.get(name) if isinstance(name, str) else None
    if command is None:
        raise CommandError(f"알 수 없는 명령입니다: {name!r}")
    return command


def execute(context: Context, name: Any, arguments: Any) -> dict[str, Any]:
    command = find_command(name)
    return command.run(context, Args(arguments, command.properties))
