"""화면에 그릴 값을 데이터에서 계산한다. Qt를 import하지 않아 테스트하기 쉽다.

값 객체라서 == 로 비교할 수 있다. 내용이 같으면 화면을 다시 만들지 않는 데 쓴다.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime

from dday_alarm.board import JobResult, JobStage, board_groups, job_result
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
    project_progress,
    resources_by_type,
    sorted_active_projects,
    sorted_milestones,
    stored_projects,
    urgency_for_days,
)
from dday_alarm.models import (
    AppData,
    Category,
    ProgressMode,
    Project,
    ProjectStatus,
    ResourceType,
)
from dday_alarm.ui import theme


@dataclass(frozen=True, slots=True)
class ResourceGroupView:
    resource_type: ResourceType
    count: int
    tooltip: str


@dataclass(frozen=True, slots=True)
class ProjectRowView:
    project_id: str
    name: str
    color: str
    label: str
    urgency: Urgency
    line: str
    progress: Progress | None
    groups: tuple[ResourceGroupView, ...]
    has_current_step: bool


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
    job_result: JobResult | None = None  # 채용 프로젝트만 결과를 고른다.
    # 메모가 바뀌어도 패널을 다시 만들지 않는다. 다시 만들면 입력 중인 커서가 사라진다.
    memo: str = field(default="", compare=False)


@dataclass(frozen=True, slots=True)
class StoredRowView:
    project_id: str
    name: str
    color: str
    status_text: str
    detail: str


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


def list_rows(data: AppData, now: datetime) -> tuple[ProjectRowView, ...]:
    rows = []
    for project in sorted_active_projects(data.projects):
        info = dday_info(project, now, data.settings.dday_show_minutes)
        rows.append(
            ProjectRowView(
                project_id=project.id,
                name=project.name,
                color=project.color,
                label=dday_text(info),
                urgency=info.urgency,
                line=_project_line(project, info, now),
                progress=project_progress(project, now),
                groups=_resource_groups(project),
                has_current_step=info.milestone is not None,
            )
        )
    return tuple(rows)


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
        job_result=job_result(project) if project.category is Category.JOB else None,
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
