"""지원 현황 보드 (SPEC §7.2): 채용 프로젝트를 전형 단계별로 나눈다. Qt를 import하지 않는다."""

from collections.abc import Iterable
from enum import StrEnum

from dday_alarm.logic import current_milestone, sorted_milestones
from dday_alarm.models import Category, Project


class JobStage(StrEnum):
    APPLIED = "applied"
    DOCUMENT_PASSED = "document_passed"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"


class JobResult(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"


INTERVIEW_WORD = "면접"


def job_result(project: Project) -> JobResult:
    """직접 고친 파일의 알 수 없는 값은 진행 중으로 본다."""
    value = (project.job or {}).get("result")
    try:
        return JobResult(value)
    except ValueError:
        return JobResult.PENDING


def set_job_result(project: Project, result: JobResult) -> None:
    # 회사, 직무 같은 다른 값은 그대로 둔다.
    project.job = {**(project.job or {}), "result": result.value}


def job_stage(project: Project) -> JobStage:
    """결과를 정했으면 결과, 아니면 지금 단계의 위치로 정한다.

    - 지금 단계까지 이름에 '면접'이 들어간 단계가 있으면 면접
    - 첫 단계(보통 서류 마감)를 지났으면 서류 합격
    - 그 전이면 지원
    """
    result = job_result(project)
    if result is JobResult.PASSED:
        return JobStage.OFFER
    if result is JobResult.FAILED:
        return JobStage.REJECTED
    milestones = sorted_milestones(project)
    if not milestones:
        return JobStage.APPLIED
    current = current_milestone(project)
    position = milestones.index(current) if current is not None else len(milestones) - 1
    if any(INTERVIEW_WORD in milestone.title for milestone in milestones[: position + 1]):
        return JobStage.INTERVIEW
    if position >= 1:
        return JobStage.DOCUMENT_PASSED
    return JobStage.APPLIED


def job_projects(projects: Iterable[Project]) -> list[Project]:
    """완료하거나 보관한 것도 포함한다. 시즌이 끝난 뒤 돌아보는 데 쓴다."""
    return [project for project in projects if project.category is Category.JOB]


def board_groups(projects: Iterable[Project]) -> dict[JobStage, list[Project]]:
    groups: dict[JobStage, list[Project]] = {stage: [] for stage in JobStage}
    for project in job_projects(projects):
        groups[job_stage(project)].append(project)
    for group in groups.values():
        group.sort(key=lambda project: project.name.casefold())
    return groups
