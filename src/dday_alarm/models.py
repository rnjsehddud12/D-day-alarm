"""데이터 모델과 dict 변환. 스키마는 docs/SPEC.md §3 참고. Qt를 import하지 않는다."""

from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime
from enum import Enum, StrEnum
from typing import Any, Self


class Category(StrEnum):
    GENERAL = "general"
    JOB = "job"
    EXAM = "exam"
    STUDY = "study"


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    ARCHIVED = "archived"


class ProgressMode(StrEnum):
    STEPS = "steps"
    TIME = "time"


class MilestoneKind(StrEnum):
    START = "start"
    WAYPOINT = "waypoint"
    GOAL = "goal"


class ResourceType(StrEnum):
    FOLDER = "folder"
    FILE = "file"
    URL = "url"


class DisplayMode(StrEnum):
    FLOATING = "floating"
    EDGE = "edge"


class Theme(StrEnum):
    DARK = "dark"
    LIGHT = "light"


def new_id() -> str:
    # 새 항목을 만들 때만 필요하므로 그때 불러온다 (SPEC §10).
    import uuid

    return uuid.uuid4().hex


def now_local() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


_REQUIRED = object()
_NoneType = type(None)


def _get(data: dict[str, Any], key: str, expected: type | tuple[type, ...], default=_REQUIRED):
    """필드를 꺼내 타입을 확인한다. 어긋나면 ValueError (storage가 손상으로 처리한다)."""
    if key not in data:
        if default is _REQUIRED:
            raise ValueError(f"필수 필드 없음: {key}")
        return default
    value = data[key]
    types = expected if isinstance(expected, tuple) else (expected,)
    # bool은 int의 하위 타입이라 따로 걸러낸다.
    if not isinstance(value, types) or (isinstance(value, bool) and bool not in types):
        raise ValueError(f"필드 타입 오류: {key}={value!r}")
    return value


def _enum(data: dict[str, Any], key: str, enum_type: type[StrEnum], default=_REQUIRED):
    return enum_type(_get(data, key, str, default))


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    # 직접 고친 파일에 오프셋이 없으면 로컬 시간으로 본다. 그대로 두면 비교할 때 TypeError가 난다.
    return parsed if parsed.tzinfo else parsed.astimezone()


def _datetime(data: dict[str, Any], key: str) -> datetime:
    return _parse_datetime(_get(data, key, str))


def _optional_datetime(data: dict[str, Any], key: str) -> datetime | None:
    value = _get(data, key, (str, _NoneType), None)
    return None if value is None else _parse_datetime(value)


def _checked_hours(value: list[Any] | None) -> list[int] | None:
    if value is not None and any(type(hours) is not int for hours in value):
        raise ValueError(f"알림 시점 오류: {value!r}")
    return value


def _extra(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    known = {f.name for f in fields(cls)} - {"extra"}
    return {key: value for key, value in data.items() if key not in known}


def _to_json(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_to_json(item) for item in value]
    if is_dataclass(value):
        result = {f.name: _to_json(getattr(value, f.name)) for f in fields(value)}
        # 알 수 없는 필드는 원래 자리인 같은 객체에 다시 펼쳐서 보존한다.
        result.update(result.pop("extra"))
        return result
    return value


@dataclass(slots=True, kw_only=True)
class Settings:
    max_visible: int = 3
    show_all_projects: bool = False  # 켜면 max_visible과 "외 N개" 없이 모두 보인다.
    opacity: float = 0.92
    hover_expand_ms: int = 300
    collapse_delay_ms: int = 500
    hide_on_fullscreen: bool = True
    display_mode: DisplayMode = DisplayMode.FLOATING
    always_on_top: bool = True
    dday_show_minutes: bool = False
    default_notify_offsets_hours: list[int] = field(default_factory=lambda: [72, 24, 3])
    notify_hour: int = 9  # 날짜만 정한 마감을 알리는 시각(시)
    position: dict[str, Any] | None = None
    theme: Theme = Theme.DARK
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        defaults = cls()
        return cls(
            max_visible=_get(data, "max_visible", int, defaults.max_visible),
            show_all_projects=_get(data, "show_all_projects", bool, defaults.show_all_projects),
            opacity=_get(data, "opacity", (int, float), defaults.opacity),
            hover_expand_ms=_get(data, "hover_expand_ms", int, defaults.hover_expand_ms),
            collapse_delay_ms=_get(data, "collapse_delay_ms", int, defaults.collapse_delay_ms),
            hide_on_fullscreen=_get(data, "hide_on_fullscreen", bool, defaults.hide_on_fullscreen),
            display_mode=_enum(data, "display_mode", DisplayMode, defaults.display_mode),
            always_on_top=_get(data, "always_on_top", bool, defaults.always_on_top),
            dday_show_minutes=_get(data, "dday_show_minutes", bool, defaults.dday_show_minutes),
            default_notify_offsets_hours=_checked_hours(
                _get(
                    data,
                    "default_notify_offsets_hours",
                    list,
                    defaults.default_notify_offsets_hours,
                )
            ),
            notify_hour=_get(data, "notify_hour", int, defaults.notify_hour),
            position=_get(data, "position", (dict, _NoneType), None),
            theme=_enum(data, "theme", Theme, defaults.theme),
            extra=_extra(cls, data),
        )


@dataclass(slots=True, kw_only=True)
class Milestone:
    id: str = field(default_factory=new_id)
    kind: MilestoneKind = MilestoneKind.GOAL
    title: str
    due: datetime
    auto_done: bool = False  # 접수 시작, 설명회처럼 때가 지나면 저절로 완료되는 일정
    done: bool = False
    done_at: datetime | None = None
    note: str = ""
    notified_hours: list[int] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            id=_get(data, "id", str),
            kind=_enum(data, "kind", MilestoneKind),
            title=_get(data, "title", str),
            due=_datetime(data, "due"),
            auto_done=_get(data, "auto_done", bool, False),
            done=_get(data, "done", bool, False),
            done_at=_optional_datetime(data, "done_at"),
            note=_get(data, "note", str, ""),
            notified_hours=_checked_hours(_get(data, "notified_hours", list, [])),
            extra=_extra(cls, data),
        )


@dataclass(slots=True, kw_only=True)
class Resource:
    id: str = field(default_factory=new_id)
    type: ResourceType
    label: str = ""
    target: str
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            id=_get(data, "id", str),
            type=_enum(data, "type", ResourceType),
            label=_get(data, "label", str, ""),
            target=_get(data, "target", str),
            extra=_extra(cls, data),
        )


@dataclass(slots=True, kw_only=True)
class Project:
    id: str = field(default_factory=new_id)
    name: str
    color: str
    category: Category = Category.GENERAL
    status: ProjectStatus = ProjectStatus.ACTIVE
    pinned: bool = False
    progress_mode: ProgressMode = ProgressMode.STEPS
    created_at: datetime = field(default_factory=now_local)
    completed_at: datetime | None = None
    milestones: list[Milestone] = field(default_factory=list)
    resources: list[Resource] = field(default_factory=list)
    memo: str = ""
    notify_offsets_hours: list[int] | None = None
    job: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            id=_get(data, "id", str),
            name=_get(data, "name", str),
            color=_get(data, "color", str),
            category=_enum(data, "category", Category, Category.GENERAL),
            status=_enum(data, "status", ProjectStatus, ProjectStatus.ACTIVE),
            pinned=_get(data, "pinned", bool, False),
            progress_mode=_enum(data, "progress_mode", ProgressMode, ProgressMode.STEPS),
            created_at=_datetime(data, "created_at"),
            completed_at=_optional_datetime(data, "completed_at"),
            milestones=[Milestone.from_dict(item) for item in _get(data, "milestones", list, [])],
            resources=[Resource.from_dict(item) for item in _get(data, "resources", list, [])],
            memo=_get(data, "memo", str, ""),
            notify_offsets_hours=_checked_hours(
                _get(data, "notify_offsets_hours", (list, _NoneType), None)
            ),
            job=_get(data, "job", (dict, _NoneType), None),
            extra=_extra(cls, data),
        )


@dataclass(slots=True, kw_only=True)
class AppData:
    settings: Settings = field(default_factory=Settings)
    projects: list[Project] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            settings=Settings.from_dict(_get(data, "settings", dict, {})),
            projects=[Project.from_dict(item) for item in _get(data, "projects", list, [])],
            extra=_extra(cls, data),
        )

    def to_dict(self) -> dict[str, Any]:
        return _to_json(self)
