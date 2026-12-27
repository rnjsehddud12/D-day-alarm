"""화면에 그릴 값을 데이터에서 계산한다. Qt를 import하지 않아 테스트하기 쉽다.

값 객체라서 == 로 비교할 수 있다. 내용이 같으면 화면을 다시 만들지 않는 데 쓴다.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path

from dday_alarm.board import JobStage, board_groups
from dday_alarm.logic import (
    DdayInfo,
    Progress,
    Urgency,
    all_milestones_done,
    current_milestone,
    days_until,
    dday_info,
    dday_label,
    format_due,
    has_due_time,
    project_progress,
    resources_by_type,
    sorted_active_projects,
    sorted_milestones,
    stored_projects,
    urgency_for_days,
)
from dday_alarm.models import (
    AppData,
    ProgressMode,
    Project,
    ProjectStatus,
    ResourceType,
)
from dday_alarm.storage import BackupInfo
from dday_alarm.ui import theme

PREVIEW_LIMIT = 5  # 목록에서 미리 보여주는 차후 단계 수


@dataclass(frozen=True, slots=True)
class ResourceGroupView:
    resource_type: ResourceType
    count: int
    tooltip: str


@dataclass(frozen=True, slots=True)
class UpcomingStepView:
    day: str
    title: str
    label: str
    urgency: Urgency


@dataclass(frozen=True, slots=True)
class ProjectRowView:
    project_id: str
    name: str
    color: str
    label: str
    urgency: Urgency
    line: str
    step: str  # 현재 단계 이름과 마감. 단계가 없으면 둘 다 비고 line만 보인다.
    due: str
    progress: Progress | None
    groups: tuple[ResourceGroupView, ...]
    has_current_step: bool
    upcoming: tuple[UpcomingStepView, ...] = ()  # 현재 단계 다음의 끝내지 않은 단계
    upcoming_more: int = 0


@dataclass(frozen=True, slots=True)
class MilestoneView:
    milestone_id: str
    title: str
    subtitle: str
    right: str
    urgency: Urgency
    done: bool
    current: bool


@dataclass(frozen=True, slots=True)
class ResourceView:
    resource_id: str
    resource_type: ResourceType
    label: str
    target: str
    missing: bool


@dataclass(frozen=True, slots=True)
class DetailView:
    project_id: str
    name: str
    color: str
    pinned: bool
    label: str
    urgency: Urgency
    line: str
    all_done: bool
    progress: Progress | None
    progress_mode: ProgressMode
    milestones: tuple[MilestoneView, ...]
    resources: tuple[ResourceView, ...]
    # 메모가 바뀌어도 패널을 다시 만들지 않는다. 다시 만들면 입력 중인 커서가 사라진다.
    memo: str = field(default="", compare=False)


@dataclass(frozen=True, slots=True)
class StoredRowView:
    project_id: str
    name: str
    color: str
    status_text: str
    detail: str


@dataclass(frozen=True, slots=True)
class BackupRowView:
    path: Path
    title: str
    detail: str


def backup_rows(backups: Iterable[BackupInfo], now: datetime) -> tuple[BackupRowView, ...]:
    return tuple(
        BackupRowView(
            backup.path,
            f"{format_day(backup.saved_at, now)} {backup.saved_at.astimezone(now.tzinfo):%H:%M}",
            theme.TEXT_BACKUP_DETAIL.format(
                kind=theme.BACKUP_KIND_NAMES[backup.prefix], count=backup.project_count
            ),
        )
        for backup in backups
    )


def stored_rows(data: AppData, now: datetime) -> tuple[StoredRowView, ...]:
    rows = []
    for project in stored_projects(data.projects):
        if project.status is ProjectStatus.DONE:
            status = theme.TEXT_STATUS_DONE
            if project.completed_at is not None:
                status = f"{status} · {format_day(project.completed_at, now)}"
        else:
            status = theme.TEXT_STATUS_ARCHIVED
        milestones = sorted_milestones(project)
        detail = (
            theme.TEXT_LAST_DUE.format(due=format_due(milestones[-1].due, now))
            if milestones
            else theme.TEXT_NO_DUE_LINE
        )
        rows.append(StoredRowView(project.id, project.name, project.color, status, detail))
    return tuple(rows)


def format_day(moment: datetime, now: datetime) -> str:
    local = moment.astimezone(now.tzinfo)
    year = f"{local.year}년 " if local.year != now.year else ""
    return f"{year}{local.month}월 {local.day}일"


def dday_text(info: DdayInfo) -> str:
    if info.urgency is Urgency.OVERDUE:
        return f"{info.label} {theme.TEXT_OVERDUE_SUFFIX}"
    return info.label


def _project_line(project: Project, info: DdayInfo, now: datetime) -> str:
    if info.milestone is not None:
        return f"{info.milestone.title} · {format_due(info.milestone.due, now)}"
    return theme.TEXT_ALL_STEPS_DONE if project.milestones else theme.TEXT_NO_DUE_LINE


def _resource_groups(project: Project) -> tuple[ResourceGroupView, ...]:
    groups = []
    for resource_type, group in resources_by_type(project).items():
        if len(group) == 1:
            tooltip = group[0].label or group[0].target
        else:
            tooltip = theme.TEXT_RESOURCE_COUNT.format(
                type_name=theme.RESOURCE_TYPE_NAMES[resource_type], count=len(group)
            )
        groups.append(ResourceGroupView(resource_type, len(group), tooltip))
    return tuple(groups)


def _upcoming_steps(project: Project, now: datetime) -> tuple[UpcomingStepView, ...]:
    steps = []
    for milestone in [item for item in sorted_milestones(project) if not item.done][1:]:
        local = milestone.due.astimezone(now.tzinfo)
        steps.append(
            UpcomingStepView(
                day=f"{local.month}/{local.day:02d}",
                title=milestone.title,
                label=dday_label(milestone.due, now).split(" ")[0],
                urgency=urgency_for_days(days_until(milestone.due, now)),
            )
        )
    return tuple(steps)


def list_rows(data: AppData, now: datetime) -> tuple[ProjectRowView, ...]:
    rows = []
    for project in sorted_active_projects(data.projects):
        info = dday_info(project, now, data.settings.dday_show_minutes)
        upcoming = _upcoming_steps(project, now)
        rows.append(
            ProjectRowView(
                project_id=project.id,
                name=project.name,
                color=project.color,
                label=dday_text(info),
                urgency=info.urgency,
                line=_project_line(project, info, now),
                step=info.milestone.title if info.milestone else "",
                due=format_due(info.milestone.due, now) if info.milestone else "",
                progress=project_progress(project, now),
                groups=_resource_groups(project),
                has_current_step=info.milestone is not None,
                upcoming=upcoming[:PREVIEW_LIMIT],
                upcoming_more=max(0, len(upcoming) - PREVIEW_LIMIT),
            )
        )
    return tuple(rows)


WEEKDAYS = "일월화수목금토"  # 달력은 일요일부터 시작한다.
UPCOMING_LIMIT = 4
CALENDAR_DAYS = 42  # 6주. 달마다 줄 수가 달라지면 아래 내용이 움직인다.


@dataclass(frozen=True, slots=True)
class DayEntryView:
    """달력에 올릴 단계 하나."""

    day: date
    project_id: str
    name: str
    color: str
    title: str
    facts: tuple[str, ...]  # 종류, 몇 번째 단계인지, 시각
    label: str
    urgency: Urgency
    done: bool


@dataclass(frozen=True, slots=True)
class OverviewView:
    today: date
    overdue_count: int
    today_count: int
    week_count: int
    entries: tuple[DayEntryView, ...]  # 마감이 이른 순


@dataclass(frozen=True, slots=True)
class ListView:
    """펼친 목록 화면 전체."""

    rows: tuple[ProjectRowView, ...]
    overview: OverviewView


def list_view(data: AppData, now: datetime) -> ListView:
    return ListView(list_rows(data, now), overview_view(data, now))


def overview_view(data: AppData, now: datetime) -> OverviewView:
    """진행 중인 프로젝트의 모든 단계. 개수는 끝내지 않은 단계만 센다."""
    dated = []
    pending_days = []
    for project in sorted_active_projects(data.projects):
        milestones = sorted_milestones(project)
        for index, milestone in enumerate(milestones, start=1):
            days = days_until(milestone.due, now)
            if not milestone.done:
                pending_days.append(days)
            facts = [theme.MILESTONE_KIND_NAMES[milestone.kind]]
            if len(milestones) > 1:
                facts.append(theme.TEXT_STEP_POSITION.format(index=index, total=len(milestones)))
            if has_due_time(milestone.due, now):
                facts.append(f"{milestone.due.astimezone(now.tzinfo):%H:%M}")
            entry = DayEntryView(
                day=milestone.due.astimezone(now.tzinfo).date(),
                project_id=project.id,
                name=project.name,
                color=project.color,
                title=milestone.title,
                facts=tuple(facts),
                # 시각은 facts에 있으므로 D-DAY 뒤에는 붙이지 않는다.
                label=theme.TEXT_STEP_DONE
                if milestone.done
                else dday_label(milestone.due, now).split(" ")[0],
                urgency=Urgency.NONE if milestone.done else urgency_for_days(days),
                done=milestone.done,
            )
            dated.append((milestone.due, entry))
    dated.sort(key=lambda item: item[0])
    return OverviewView(
        today=now.date(),
        overdue_count=sum(days < 0 for days in pending_days),
        today_count=sum(days == 0 for days in pending_days),
        week_count=sum(1 <= days <= 7 for days in pending_days),
        entries=tuple(entry for _, entry in dated),
    )


def entries_on(view: OverviewView, day: date) -> list[DayEntryView]:
    return [entry for entry in view.entries if entry.day == day]


def _counted_from(entry: DayEntryView, base: date) -> DayEntryView:
    """남은 날짜를 오늘이 아니라 base부터 센다. 끝낸 단계는 "완료" 그대로다."""
    if entry.done:
        return entry
    days = (entry.day - base).days
    label = f"D-{days}" if days > 0 else "D-DAY"
    return replace(entry, label=label, urgency=urgency_for_days(days))


def selected_entries(view: OverviewView, day: date) -> list[DayEntryView]:
    """고른 날의 단계. 남은 날짜는 고른 날 기준이다."""
    return [_counted_from(entry, day) for entry in entries_on(view, day)]


def next_from(view: OverviewView, day: date) -> DayEntryView | None:
    """고른 날 다음에 오는 첫 마감. 남은 날짜는 고른 날 기준이다."""
    entry = next(iter(upcoming_after(view, day, 1)), None)
    return None if entry is None else _counted_from(entry, day)


def upcoming_after(
    view: OverviewView, day: date, limit: int = UPCOMING_LIMIT
) -> list[DayEntryView]:
    """day 다음 날부터의 끝내지 않은 단계."""
    return [entry for entry in view.entries if entry.day > day and not entry.done][:limit]


def month_grid(year: int, month: int) -> list[date]:
    """그 달 1일이 있는 주의 일요일부터 6주."""
    first = date(year, month, 1)
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    return [start + timedelta(days=offset) for offset in range(CALENDAR_DAYS)]


def shift_month(year: int, month: int, step: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + step
    return index // 12, index % 12 + 1


def weekday_name(day: date) -> str:
    return WEEKDAYS[(day.weekday() + 1) % 7]


def relative_day(day: date, today: date) -> str:
    days = (day - today).days
    if days == 0:
        return theme.TEXT_SUMMARY_TODAY
    return f"{days}일 후" if days > 0 else f"{-days}일 전"


def detail_view(
    project: Project, data: AppData, now: datetime, missing_ids: Collection[str] = ()
) -> DetailView:
    """missing_ids는 경로가 없는 리소스. 디스크 확인은 호출하는 쪽에서 창을 열 때 한 번만 한다."""
    info = dday_info(project, now, data.settings.dday_show_minutes)
    current = current_milestone(project)
    milestones = []
    for milestone in sorted_milestones(project):
        days = days_until(milestone.due, now)
        milestones.append(
            MilestoneView(
                milestone_id=milestone.id,
                title=milestone.title,
                subtitle=(
                    f"{theme.MILESTONE_KIND_NAMES[milestone.kind]} · "
                    f"{format_due(milestone.due, now)}"
                    + (
                        f" · {theme.TEXT_MILESTONE_AUTO_NOTE}"
                        if milestone.auto_done and not milestone.done
                        else ""
                    )
                ),
                right=theme.TEXT_STEP_DONE if milestone.done else dday_label(milestone.due, now),
                urgency=Urgency.NONE if milestone.done else urgency_for_days(days),
                done=milestone.done,
                current=milestone is current,
            )
        )
    return DetailView(
        project_id=project.id,
        name=project.name,
        color=project.color,
        pinned=project.pinned,
        label=dday_text(info),
        urgency=info.urgency,
        line=_project_line(project, info, now),
        all_done=all_milestones_done(project),
        progress=project_progress(project, now),
        progress_mode=project.progress_mode,
        milestones=tuple(milestones),
        resources=tuple(
            ResourceView(
                resource.id,
                resource.type,
                resource.label or resource.target,
                resource.target,
                resource.id in missing_ids,
            )
            for resource in project.resources
        ),
        memo=project.memo,
    )


@dataclass(frozen=True, slots=True)
class BoardCardView:
    project_id: str
    name: str
    color: str
    detail: str
    active: bool


@dataclass(frozen=True, slots=True)
class BoardColumnView:
    stage: JobStage
    title: str
    cards: tuple[BoardCardView, ...]


def board_columns(data: AppData, now: datetime) -> tuple[BoardColumnView, ...]:
    columns = []
    for stage, projects in board_groups(data.projects).items():
        # 결과는 앱에서 고르지 않는다. 파일에 적힌 것이 있을 때만 보여준다.
        if not projects and stage in (JobStage.OFFER, JobStage.REJECTED):
            continue
        cards = []
        for project in projects:
            info = dday_info(project, now)
            active = project.status is ProjectStatus.ACTIVE
            detail = _project_line(project, info, now)
            if not active:
                status = (
                    theme.TEXT_STATUS_DONE
                    if project.status is ProjectStatus.DONE
                    else theme.TEXT_STATUS_ARCHIVED
                )
                detail = f"{status} · {detail}"
            cards.append(BoardCardView(project.id, project.name, project.color, detail, active))
        columns.append(BoardColumnView(stage, theme.JOB_STAGE_NAMES[stage], tuple(cards)))
    return tuple(columns)
