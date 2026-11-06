from datetime import timedelta

import pytest
from PySide6.QtCore import QTimer

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.board import (
    JobResult,
    JobStage,
    board_groups,
    job_result,
    job_stage,
    set_job_result,
)
from dday_alarm.models import (
    AppData,
    Category,
    Milestone,
    Project,
    ProjectStatus,
    Settings,
    now_local,
)
from dday_alarm.ui import theme
from dday_alarm.ui.shell import Mode
from dday_alarm.ui.views import board_columns, detail_view

TITLES = ["서류 마감", "직무적성검사", "1차 면접", "임원 면접", "최종 발표"]


def job(name: str = "삼성전자", done: int = 0, result: str | None = None, **fields) -> Project:
    now = now_local()
    milestones = [
        Milestone(title=title, due=now + timedelta(days=7 * index), done=index < done)
        for index, title in enumerate(TITLES)
    ]
    project = Project(
        name=name, color="#4F7CFF", category=Category.JOB, milestones=milestones, **fields
    )
    if result is not None:
        project.job = {"company": "회사", "result": result}
    return project


@pytest.mark.parametrize(
    ("done", "expected"),
    [
        pytest.param(0, JobStage.APPLIED, id="before-document-deadline"),
        pytest.param(1, JobStage.DOCUMENT_PASSED, id="past-document-step"),
        pytest.param(2, JobStage.INTERVIEW, id="current-is-interview"),
        pytest.param(3, JobStage.INTERVIEW, id="second-interview"),
        pytest.param(4, JobStage.INTERVIEW, id="waiting-final-announcement"),
        pytest.param(5, JobStage.INTERVIEW, id="all-done-without-result"),
    ],
)
def test_stage_follows_progress(done, expected):
    assert job_stage(job(done=done)) is expected


def test_result_overrides_progress():
    assert job_stage(job(done=1, result="passed")) is JobStage.OFFER
    assert job_stage(job(done=4, result="failed")) is JobStage.REJECTED
    assert job_stage(job(done=1, result="pending")) is JobStage.DOCUMENT_PASSED


def test_project_without_interview_step_goes_to_document_passed():
    project = job(done=1)
    for milestone in project.milestones:
        milestone.title = milestone.title.replace("면접", "평가")

    project.milestones[1].done = True
    project.milestones[2].done = True

    assert job_stage(project) is JobStage.DOCUMENT_PASSED


def test_project_without_milestones_is_applied():
    assert job_stage(Project(name="가", color="#000", category=Category.JOB)) is JobStage.APPLIED


@pytest.mark.parametrize("value", [None, {}, {"result": "odd"}, {"result": 3}])
def test_unknown_result_is_pending(value):
    project = job()
    project.job = value

    assert job_result(project) is JobResult.PENDING


def test_set_result_keeps_other_job_fields():
    project = job(result="pending")

    set_job_result(project, JobResult.PASSED)

    assert project.job == {"company": "회사", "result": "passed"}


def test_board_has_only_job_projects_including_stored_ones_sorted_by_name():
    general = Project(name="일반", color="#000")
    archived = job("나 보관", status=ProjectStatus.ARCHIVED)
    done = job("가 완료", done=1, status=ProjectStatus.DONE)
    active = job("다 진행")

    groups = board_groups([general, active, archived, done])

    assert [p.name for p in groups[JobStage.APPLIED]] == ["나 보관", "다 진행"]
    assert [p.name for p in groups[JobStage.DOCUMENT_PASSED]] == ["가 완료"]
    assert list(groups) == list(JobStage)


def test_board_view_columns_titles_and_card_details():
    archived = job("보관", status=ProjectStatus.ARCHIVED)
    active = job("진행", done=2)

    columns = board_columns(AppData(projects=[archived, active]), now_local())

    assert [column.title for column in columns] == [
        "지원",
        "서류 합격",
        "면접",
        "최종 합격",
        "탈락",
    ]
    [card] = columns[0].cards
    assert card.active is False
    assert card.detail.startswith(f"{theme.TEXT_STATUS_ARCHIVED} · ")
    [interview] = columns[2].cards
    assert interview.active is True
    assert interview.detail.startswith("1차 면접 · ")


def test_detail_view_offers_result_only_for_job_projects():
    project = job(result="failed")
    other = Project(name="가", color="#000")

    assert detail_view(project, AppData(), now_local()).job_result is JobResult.FAILED
    assert detail_view(other, AppData(), now_local()).job_result is None


@pytest.fixture
def controller(qapp):
    data = AppData(
        settings=Settings(default_notify_offsets_hours=[]),
        projects=[
            job("삼성", done=2),
            job("LG", result="failed"),
            Project(name="일반", color="#000"),
        ],
    )
    app_controller = AppController(data)
    app_controller.start()
    yield app_controller
    app_controller.refresh_timer.stop()
    app_controller.fullscreen_timer.stop()
    app_controller.tray.hide()
    app_controller.shell.collapse()
    app_controller.overlay.deleteLater()


def test_board_opens_from_tray_with_columns(controller):
    seen = {}

    def act() -> None:
        dialog = controller._board_dialog
        seen["cards"] = sorted(dialog.cards)
        dialog.accept()

    QTimer.singleShot(0, act)
    controller.board_action.trigger()

    assert len(seen["cards"]) == 2
    assert controller._board_dialog is None


def test_clicking_active_card_opens_its_detail(controller):
    target = controller._data.projects[0]

    QTimer.singleShot(0, lambda: controller._board_dialog.cards[target.id].clicked.emit())
    controller.board_action.trigger()

    assert controller.shell.mode is Mode.DETAIL
    assert controller.shell.detail_id == target.id


def test_choosing_result_in_detail_saves_and_moves_card(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)

    controller.shell.panel.content().result_buttons[JobResult.PASSED].click()

    assert job_stage(target) is JobStage.OFFER
    assert storage.load().data.projects[0].job["result"] == "passed"
    assert controller.shell.panel.content().view.job_result is JobResult.PASSED


def test_general_project_detail_has_no_result_buttons(controller):
    controller.open_detail(controller._data.projects[2].id)

    assert not hasattr(controller.shell.panel.content(), "result_buttons")


def test_category_can_be_changed_in_edit_dialog(controller):
    target = controller._data.projects[2]

    def act() -> None:
        dialog = controller._project_dialog
        combo = dialog.category_combo
        combo.setCurrentIndex(combo.findData(Category.JOB.value))
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    controller.open_edit_project(target.id)

    assert target.category is Category.JOB
    assert storage.load().data.projects[2].category is Category.JOB


def test_edit_dialog_shows_current_category(controller):
    seen = []

    def act() -> None:
        dialog = controller._project_dialog
        seen.append(dialog.category_combo.currentData())
        dialog.reject()

    QTimer.singleShot(0, act)
    controller.open_edit_project(controller._data.projects[0].id)

    assert seen == [Category.JOB.value]
