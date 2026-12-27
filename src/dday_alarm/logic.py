"""D-day 계산, 현재 마일스톤, 정렬, 임박도. 규칙은 docs/SPEC.md §4 참고. Qt를 import하지 않는다.

현재 시각은 항상 인자(now)로 받는다. 시계에 의존하지 않아야 경계값을 테스트할 수 있다.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from math import ceil
from pathlib import PureWindowsPath
from typing import Any, Self

from dday_alarm.models import (
    AppData,
    Category,
    Milestone,
    MilestoneKind,
    ProgressMode,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
    Theme,
)

NO_DUE_LABEL = "기한 없음"
ALL_DONE_LABEL = "완료 처리?"
DEFAULT_MILESTONE_TITLE = "마감"
DEFAULT_DUE_TIME = time(23, 59)
LIGHT_MIN_OPACITY = 0.85

# 남은 일수가 이 값 이하이면 해당 단계다. 단계별 색상은 ui/theme.py가 정한다.
URGENT_MAX_DAYS = 3
SOON_MAX_DAYS = 7


class Urgency(StrEnum):
    NONE = "none"  # 현재 마일스톤 없음
    CALM = "calm"  # 8일 이상
    SOON = "soon"  # 4~7일
    URGENT = "urgent"  # 1~3일
    TODAY = "today"  # D-DAY
    OVERDUE = "overdue"  # 지남


@dataclass(frozen=True, slots=True)
class MilestoneInput:
    """추가/수정 창의 단계 한 줄. id가 있으면 기존 마일스톤을 고친다."""

    title: str
    due: datetime
    kind: MilestoneKind = MilestoneKind.GOAL
    id: str | None = None
    auto_done: bool = False

    @classmethod
    def of(cls, milestone: Milestone) -> Self:
        return cls(
            milestone.title, milestone.due, milestone.kind, milestone.id, milestone.auto_done
        )


@dataclass(frozen=True, slots=True)
class ProjectInput:
    """프로젝트 추가/수정 창에서 받은 값."""

    name: str
    color: str
    milestones: tuple[MilestoneInput, ...] = ()
    resources: tuple[Resource, ...] | None = None  # None이면 기존 연결을 그대로 둔다.
    category: Category | None = None  # None이면 바꾸지 않는다.


@dataclass(frozen=True, slots=True)
class DdayInfo:
    """위젯 한 행에 필요한 마감 정보."""

    milestone: Milestone | None
    days: int | None
    label: str
    urgency: Urgency


@dataclass(frozen=True, slots=True)
class Progress:
    fraction: float  # 0~1
    text: str


def days_until(due: datetime, now: datetime) -> int:
    """달력 날짜 차이. 시각 차이가 아니므로 내일 00:00은 1분 뒤여도 1이다."""
    return (due.astimezone(now.tzinfo).date() - now.date()).days


def remaining_text(remaining: timedelta) -> str:
    # 올림해서 마감 전에 "0분"이 나오지 않게 한다.
    hours, minutes = divmod(ceil(remaining.total_seconds() / 60), 60)
    if hours >= 24:
        days, left_hours = divmod(hours, 24)
        return f"{days}일 {left_hours}시간" if left_hours else f"{days}일"
    if hours and minutes:
        return f"{hours}시간 {minutes}분"
    if hours:
        return f"{hours}시간"
    return f"{minutes}분"


def dday_label(due: datetime, now: datetime, show_minutes: bool = False) -> str:
    """show_minutes가 켜져 있으면 D-day 당일에 마감 시각 대신 남은 시간을 보여준다."""
    days = days_until(due, now)
    if days > 0:
        return f"D-{days}"
    if days < 0:
        return f"D+{-days}"
    if due <= now:
        return "D-DAY"
    if show_minutes:
        return f"D-DAY {remaining_text(due - now)}"
    if not has_due_time(due, now):
        return "D-DAY"
    return f"D-DAY {due.astimezone(now.tzinfo):%H:%M}"


def urgency_for_days(days: int) -> Urgency:
    if days < 0:
        return Urgency.OVERDUE
    if days == 0:
        return Urgency.TODAY
    if days <= URGENT_MAX_DAYS:
        return Urgency.URGENT
    if days <= SOON_MAX_DAYS:
        return Urgency.SOON
    return Urgency.CALM


def current_milestone(project: Project) -> Milestone | None:
    """미완료 중 due가 가장 이른 마일스톤. 지난 미완료 마일스톤이 있으면 자연히 그것이 된다."""
    pending = (milestone for milestone in project.milestones if not milestone.done)
    return min(pending, key=lambda milestone: milestone.due, default=None)


def dday_info(project: Project, now: datetime, show_minutes: bool = False) -> DdayInfo:
    milestone = current_milestone(project)
    if milestone is None:
        label = ALL_DONE_LABEL if project.milestones else NO_DUE_LABEL
        return DdayInfo(milestone=None, days=None, label=label, urgency=Urgency.NONE)
    days = days_until(milestone.due, now)
    return DdayInfo(
        milestone=milestone,
        days=days,
        label=dday_label(milestone.due, now, show_minutes),
        urgency=urgency_for_days(days),
    )


def sorted_active_projects(projects: Iterable[Project]) -> list[Project]:
    """위젯 표시 순서: pinned → 현재 마일스톤 due → 기한 없음 → 이름순. active만 남긴다."""

    def sort_key(project: Project) -> tuple:
        milestone = current_milestone(project)
        due_key = (1,) if milestone is None else (0, milestone.due)
        return (not project.pinned, due_key, project.name.casefold())

    active = (project for project in projects if project.status is ProjectStatus.ACTIVE)
    return sorted(active, key=sort_key)


def update_settings(data: AppData, **changes: Any) -> None:
    data.settings = replace(data.settings, **changes)


def min_opacity(theme: Theme) -> float:
    """밝은 화면은 배경이 비치면 글자가 금방 묻히므로 덜 투명하게 제한한다."""
    return LIGHT_MIN_OPACITY if theme is Theme.LIGHT else 0.0


def effective_opacity(settings: Settings) -> float:
    """실제로 그릴 불투명도. 저장된 값은 그대로 두어 어두운 테마로 돌아가면 되살아난다."""
    return max(settings.opacity, min_opacity(settings.theme))


def due_from_local(day: date, at: time = DEFAULT_DUE_TIME) -> datetime:
    """로컬 날짜와 시각을 오프셋이 붙은 마감 시각으로 만든다."""
    return datetime.combine(day, at).astimezone()


def has_due_time(due: datetime, now: datetime | None = None) -> bool:
    """시각을 직접 정한 마감인지. 날짜만 정하면 그날 끝(DEFAULT_DUE_TIME)으로 저장된다."""
    local = due.astimezone(now.tzinfo if now is not None else None)
    return local.time().replace(second=0, microsecond=0) != DEFAULT_DUE_TIME


def find_project(data: AppData, project_id: str) -> Project | None:
    return next((project for project in data.projects if project.id == project_id), None)


def sorted_milestones(project: Project) -> list[Milestone]:
    return sorted(project.milestones, key=lambda milestone: milestone.due)


def all_milestones_done(project: Project) -> bool:
    return bool(project.milestones) and all(milestone.done for milestone in project.milestones)


def set_milestone_done(milestone: Milestone, done: bool, now: datetime) -> None:
    milestone.done = done
    milestone.done_at = now if done else None
    if not done and milestone.due <= now:
        # 이미 지난 단계를 되돌렸다면 직접 챙기겠다는 뜻이다. 켜 두면 곧바로 다시 완료된다.
        milestone.auto_done = False


def complete_passed_milestones(data: AppData, now: datetime) -> bool:
    """때가 지난 자동 완료 단계를 완료한다. 바뀐 것이 있으면 True.

    완료 시각은 지금이 아니라 마감 시각이다. 앱이 꺼져 있었어도 결과가 같다.
    """
    changed = False
    for project in data.projects:
        if project.status is not ProjectStatus.ACTIVE:
            continue
        for milestone in project.milestones:
            if milestone.auto_done and not milestone.done and milestone.due <= now:
                milestone.done, milestone.done_at = True, milestone.due
                changed = True
    return changed


def complete_current_milestone(project: Project, now: datetime) -> bool:
    """현재 마일스톤을 완료한다. 남은 단계가 없으면 False."""
    milestone = current_milestone(project)
    if milestone is None:
        return False
    set_milestone_done(milestone, True, now)
    return True


def project_progress(project: Project, now: datetime) -> Progress | None:
    """마일스톤이 없으면 None. 방식은 project.progress_mode를 따른다 (SPEC §4)."""
    milestones = sorted_milestones(project)
    if not milestones:
        return None
    if project.progress_mode is ProgressMode.STEPS:
        done = sum(milestone.done for milestone in milestones)
        return Progress(done / len(milestones), f"{done}/{len(milestones)}")
    start = min(milestones[0].due, project.created_at)
    total = (milestones[-1].due - start).total_seconds()
    fraction = 1.0 if total <= 0 else (now - start).total_seconds() / total
    fraction = min(1.0, max(0.0, fraction))
    return Progress(fraction, f"{round(fraction * 100)}%")


def format_due(due: datetime, now: datetime) -> str:
    """예: 11월 6일 (금) 17:00. 올해가 아니면 연도를 붙이고, 날짜만 정한 마감은 시각을 뺀다."""
    local = due.astimezone(now.tzinfo)
    year = f"{local.year}년 " if local.year != now.year else ""
    weekday = "월화수목금토일"[local.weekday()]
    day = f"{year}{local.month}월 {local.day}일 ({weekday})"
    return f"{day} {local:%H:%M}" if has_due_time(due, now) else day


def set_memo(project: Project, memo: str) -> None:
    project.memo = memo


def set_pinned(project: Project, pinned: bool) -> None:
    project.pinned = pinned


def set_progress_mode(project: Project, mode: ProgressMode) -> None:
    project.progress_mode = mode


def archive_project(project: Project) -> None:
    project.status = ProjectStatus.ARCHIVED


def restore_project(project: Project) -> None:
    """보관함에서 꺼낸다. 완료 시각도 지워서 다시 진행 중인 프로젝트가 된다."""
    project.status = ProjectStatus.ACTIVE
    project.completed_at = None


def stored_projects(projects: Iterable[Project]) -> list[Project]:
    """보관함에 보일 프로젝트: 완료와 보관. 최근에 완료한 것부터, 보관은 그 뒤에 이름순."""
    stored = [project for project in projects if project.status is not ProjectStatus.ACTIVE]

    def sort_key(project: Project) -> tuple:
        completed = project.completed_at
        return (
            completed is None,
            -completed.timestamp() if completed else 0,
            project.name.casefold(),
        )

    return sorted(stored, key=sort_key)


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("프로젝트 이름이 비어 있음")
    return cleaned


def add_project(data: AppData, values: ProjectInput) -> Project:
    project = Project(name=_clean_name(values.name), color=values.color)
    if values.category is not None:
        project.category = values.category
    _apply_milestones(project, values.milestones)
    if values.resources is not None:
        project.resources = list(values.resources)
    data.projects.append(project)
    return project


def update_project(project: Project, values: ProjectInput) -> None:
    """입력에 없는 마일스톤은 지운다. 남은 마일스톤의 완료 상태와 알 수 없는 필드는 유지한다."""
    project.name = _clean_name(values.name)
    project.color = values.color
    if values.category is not None:
        project.category = values.category
    if values.resources is not None:
        project.resources = list(values.resources)
    _apply_milestones(project, values.milestones)


def _apply_milestones(project: Project, inputs: Iterable[MilestoneInput]) -> None:
    existing = {milestone.id: milestone for milestone in project.milestones}
    result = []
    for values in inputs:
        title = values.title.strip() or DEFAULT_MILESTONE_TITLE
        milestone = existing.get(values.id)
        if milestone is None:
            result.append(
                Milestone(kind=values.kind, title=title, due=values.due, auto_done=values.auto_done)
            )
            continue
        # 마감을 옮기면 새 일정이므로 알림을 다시 받는다.
        if milestone.due != values.due:
            milestone.notified_hours = []
            if milestone.auto_done and milestone.done_at == milestone.due:
                # 저절로 완료된 일정이 미뤄졌으면 다시 기다린다. 여전히 지났으면 곧 다시 완료된다.
                milestone.done, milestone.done_at = False, None
        milestone.kind = values.kind
        milestone.title = title
        milestone.due = values.due
        milestone.auto_done = values.auto_done
        result.append(milestone)
    project.milestones = sorted(result, key=lambda milestone: milestone.due)


def resources_by_type(project: Project) -> dict[ResourceType, list[Resource]]:
    """종류별로 묶는다. 키 순서는 폴더, 파일, 링크이고 항목이 있는 종류만 넣는다."""
    groups: dict[ResourceType, list[Resource]] = {}
    for resource_type in ResourceType:
        group = [resource for resource in project.resources if resource.type is resource_type]
        if group:
            groups[resource_type] = group
    return groups


def normalize_url(text: str) -> str | None:
    """http(s) 주소로 정리한다. 열 수 없는 주소면 None. 스킴이 없으면 https를 붙인다."""
    cleaned = text.strip()
    if not cleaned or any(character.isspace() for character in cleaned):
        return None
    candidate = cleaned if "://" in cleaned else f"https://{cleaned}"
    # 링크를 다룰 때만 필요하므로 그때 불러온다 (SPEC §10).
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(candidate)
        _ = parts.port  # 잘못된 포트는 여기서 ValueError가 난다.
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    # mailto:a@b.com을 잘못 받아들이지 않고, 접속지를 속이는 a.com@b.com 형태도 막는다.
    if "@" in parts.netloc:
        return None
    # 끌어온 글자나 오타("글자", "example")를 링크로 만들지 않는다. IPv6 주소에는 ':'가 있다.
    host = parts.hostname
    if host != "localhost" and "." not in host and ":" not in host:
        return None
    return candidate


def default_resource_label(resource_type: ResourceType, target: str) -> str:
    if resource_type is ResourceType.URL:
        from urllib.parse import urlsplit

        return urlsplit(target).hostname or target
    # C:\ 같은 드라이브 루트는 이름이 비어 있다.
    return PureWindowsPath(target).name or target


def attach_resources(project: Project, items: Iterable[tuple[ResourceType, str]]) -> int:
    """끌어다 놓은 항목을 연결한다. 이미 연결된 것은 건너뛰고 새로 연결한 개수를 돌려준다."""
    existing = {(resource.type, resource.target) for resource in project.resources}
    added = 0
    for resource_type, target in items:
        if (resource_type, target) in existing:
            continue
        project.resources.append(new_resource(resource_type, target))
        existing.add((resource_type, target))
        added += 1
    return added


def new_resource(resource_type: ResourceType, target: str, label: str = "") -> Resource:
    cleaned = label.strip() or default_resource_label(resource_type, target)
    return Resource(type=resource_type, label=cleaned, target=target)


def complete_project(project: Project, now: datetime) -> None:
    """목록에서만 빠진다. 데이터는 남겨서 나중에 보관함에서 복원할 수 있게 한다."""
    project.status = ProjectStatus.DONE
    project.completed_at = now


def delete_project(data: AppData, project_id: str) -> None:
    data.projects = [project for project in data.projects if project.id != project_id]
