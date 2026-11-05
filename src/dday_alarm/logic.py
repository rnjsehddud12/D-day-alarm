"""D-day 계산, 현재 마일스톤, 정렬, 임박도. 규칙은 docs/SPEC.md §4 참고. Qt를 import하지 않는다.

현재 시각은 항상 인자(now)로 받는다. 시계에 의존하지 않아야 경계값을 테스트할 수 있다.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from math import ceil
from pathlib import PureWindowsPath
from typing import Any

from dday_alarm.models import (
    AppData,
    Milestone,
    MilestoneKind,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
)

NO_DUE_LABEL = "기한 없음"
ALL_DONE_LABEL = "완료 처리?"
DEFAULT_MILESTONE_TITLE = "마감"
DEFAULT_DUE_TIME = time(23, 59)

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
class ProjectInput:
    """프로젝트 추가/수정 창에서 받은 값."""

    name: str
    color: str
    milestone_title: str = DEFAULT_MILESTONE_TITLE
    due: datetime | None = None
    resources: tuple[Resource, ...] | None = None  # None이면 기존 연결을 그대로 둔다.


@dataclass(frozen=True, slots=True)
class DdayInfo:
    """위젯 한 행에 필요한 마감 정보."""

    milestone: Milestone | None
    days: int | None
    label: str
    urgency: Urgency


def days_until(due: datetime, now: datetime) -> int:
    """달력 날짜 차이. 시각 차이가 아니므로 내일 00:00은 1분 뒤여도 1이다."""
    return (due.astimezone(now.tzinfo).date() - now.date()).days


def _remaining_text(remaining: timedelta) -> str:
    # 올림해서 마감 전에 "0분"이 나오지 않게 한다.
    hours, minutes = divmod(ceil(remaining.total_seconds() / 60), 60)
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
        return f"D-DAY {_remaining_text(due - now)}"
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


def due_from_local(day: date, at: time = DEFAULT_DUE_TIME) -> datetime:
    """로컬 날짜와 시각을 오프셋이 붙은 마감 시각으로 만든다."""
    return datetime.combine(day, at).astimezone()


def find_project(data: AppData, project_id: str) -> Project | None:
    return next((project for project in data.projects if project.id == project_id), None)


def edit_target_milestone(project: Project) -> Milestone | None:
    """수정 창이 다루는 마일스톤. 현재 마일스톤, 모두 완료했으면 가장 늦은 마일스톤."""
    current = current_milestone(project)
    if current is not None:
        return current
    return max(project.milestones, key=lambda milestone: milestone.due, default=None)


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("프로젝트 이름이 비어 있음")
    return cleaned


def add_project(data: AppData, values: ProjectInput) -> Project:
    project = Project(name=_clean_name(values.name), color=values.color)
    if values.due is not None:
        project.milestones.append(_new_milestone(values))
    if values.resources is not None:
        project.resources = list(values.resources)
    data.projects.append(project)
    return project


def update_project(project: Project, values: ProjectInput) -> None:
    """마일스톤 하나만 고친다. 다른 마일스톤과 알 수 없는 필드는 그대로 둔다."""
    project.name = _clean_name(values.name)
    project.color = values.color
    if values.resources is not None:
        project.resources = list(values.resources)
    target = edit_target_milestone(project)
    if values.due is None:
        if target is not None:
            project.milestones.remove(target)
    elif target is None:
        project.milestones.append(_new_milestone(values))
    else:
        target.title = _milestone_title(values)
        target.due = values.due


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
    return candidate


def default_resource_label(resource_type: ResourceType, target: str) -> str:
    if resource_type is ResourceType.URL:
        from urllib.parse import urlsplit

        return urlsplit(target).hostname or target
    # C:\ 같은 드라이브 루트는 이름이 비어 있다.
    return PureWindowsPath(target).name or target


def new_resource(resource_type: ResourceType, target: str, label: str = "") -> Resource:
    cleaned = label.strip() or default_resource_label(resource_type, target)
    return Resource(type=resource_type, label=cleaned, target=target)


def complete_project(project: Project, now: datetime) -> None:
    """목록에서만 빠진다. 데이터는 남겨서 나중에 보관함에서 복원할 수 있게 한다."""
    project.status = ProjectStatus.DONE
    project.completed_at = now


def delete_project(data: AppData, project_id: str) -> None:
    data.projects = [project for project in data.projects if project.id != project_id]


def _milestone_title(values: ProjectInput) -> str:
    return values.milestone_title.strip() or DEFAULT_MILESTONE_TITLE


def _new_milestone(values: ProjectInput) -> Milestone:
    return Milestone(kind=MilestoneKind.GOAL, title=_milestone_title(values), due=values.due)
