"""지나면 저절로 완료되는 단계 (SPEC §4)."""

from datetime import datetime, timedelta, timezone

import pytest

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.board import JobStage, job_stage
from dday_alarm.commands import Context, execute
from dday_alarm.logic import (
    MilestoneInput,
    ProjectInput,
    complete_passed_milestones,
    current_milestone,
    due_from_local,
    set_milestone_done,
    update_project,
)
from dday_alarm.models import (
    AppData,
    Category,
    Milestone,
    MilestoneKind,
    Project,
    ProjectStatus,
    now_local,
)
from dday_alarm.ui import theme
from dday_alarm.ui.project_dialog import ProjectDialog
from dday_alarm.ui.views import detail_view

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 12, 30, 14, 0, tzinfo=KST)


def step(title: str, due: datetime, auto: bool = False, **fields) -> Milestone:
    return Milestone(title=title, due=due, auto_done=auto, **fields)


def data_with(*milestones: Milestone, **fields) -> AppData:
    return AppData(
        projects=[Project(name="p", color="#000000", milestones=[*milestones], **fields)]
    )


@pytest.mark.parametrize(
    ("offset", "done"),
    [
        pytest.param(timedelta(minutes=1), False, id="one-minute-before"),
        pytest.param(timedelta(0), True, id="exactly-due"),
        pytest.param(-timedelta(days=3), True, id="app-was-off"),
    ],
)
def test_auto_step_completes_when_due_passes(offset, done):
    talk = step("설명회", NOW + offset, auto=True)

    changed = complete_passed_milestones(data_with(talk), NOW)

    assert (changed, talk.done) == (done, done)
    assert talk.done_at == (talk.due if done else None)


def test_date_only_auto_step_stays_until_the_day_ends():
    opening = step("접수 시작", due_from_local(NOW.date()), auto=True)
    data = data_with(opening)

    assert not complete_passed_milestones(data, opening.due - timedelta(minutes=1))
    assert complete_passed_milestones(data, opening.due)


def test_ordinary_step_stays_overdue_and_next_step_follows_auto_step():
    deadline = step("제출", NOW - timedelta(days=1))
    assert not complete_passed_milestones(data_with(deadline), NOW)

    after = step("지원 마감", NOW + timedelta(days=9))
    data = data_with(step("설명회", NOW, auto=True), after)
    complete_passed_milestones(data, NOW)
    assert current_milestone(data.projects[0]) is after


def test_stored_projects_are_left_alone():
    data = data_with(step("설명회", NOW, auto=True), status=ProjectStatus.ARCHIVED)

    assert not complete_passed_milestones(data, NOW)


def test_undoing_a_passed_auto_step_keeps_it_open():
    talk = step("설명회", NOW - timedelta(days=1), auto=True)
    data = data_with(talk)
    complete_passed_milestones(data, NOW)

    set_milestone_done(talk, False, NOW)

    assert not talk.auto_done
    assert not complete_passed_milestones(data, NOW)


def test_undoing_a_future_auto_step_keeps_the_mark():
    talk = step("설명회", NOW + timedelta(days=1), auto=True, done=True)

    set_milestone_done(talk, False, NOW)

    assert talk.auto_done


def test_postponed_auto_step_waits_again_but_manual_completion_stays():
    talk = step("설명회", NOW, auto=True)
    early = step("미리 끝낸 일정", NOW, auto=True, done=True, done_at=NOW - timedelta(days=1))
    data = data_with(talk, early)
    complete_passed_milestones(data, NOW)
    later = NOW + timedelta(days=2)
    inputs = tuple(MilestoneInput(m.title, later, m.kind, m.id, m.auto_done) for m in (talk, early))

    update_project(data.projects[0], ProjectInput("p", "#000000", inputs))

    assert (talk.done, talk.done_at) == (False, None)
    assert early.done


def test_board_does_not_count_auto_steps_as_passed_screening():
    talk = step("설명회", NOW - timedelta(days=1), auto=True, done=True)
    documents = step("서류 마감", NOW + timedelta(days=1))
    test = step("인적성", NOW + timedelta(days=9))
    project = data_with(talk, documents, test, category=Category.JOB).projects[0]
    assert job_stage(project) is JobStage.APPLIED

    documents.done = True
    assert job_stage(project) is JobStage.DOCUMENT_PASSED


def test_dialog_edits_the_mark(qtbot):
    talk = step("설명회", now_local() + timedelta(days=3), auto=True)
    dialog = ProjectDialog(data_with(talk).projects[0])
    qtbot.addWidget(dialog)
    row = dialog.milestone_rows[0]
    assert row.auto_check.isChecked()

    row.auto_check.setChecked(False)

    assert dialog.values().milestones[0].auto_done is False


def test_detail_explains_pending_auto_step():
    data = data_with(step("설명회", NOW + timedelta(days=1), auto=True))

    view = detail_view(data.projects[0], data, NOW)

    assert view.milestones[0].subtitle.endswith(theme.TEXT_MILESTONE_AUTO_NOTE)


def test_claude_can_set_the_mark_and_other_edits_keep_it():
    data = data_with(step("서류", NOW + timedelta(days=5)))
    project = data.projects[0]
    context = Context(data, NOW)
    talk = {"title": "설명회", "due": "2027-01-02T14:00", "auto_done": True}
    execute(context, "add_milestones", {"project_id": project.id, "milestones": [talk]})
    added = next(m for m in project.milestones if m.title == "설명회")
    assert added.auto_done

    ids = {"project_id": project.id, "milestone_id": added.id}
    result = execute(context, "update_milestone", {**ids, "title": "온라인 설명회"})
    assert added.auto_done
    assert [m["auto_done"] for m in result["project"]["milestones"]] == [True, False]

    execute(context, "update_milestone", {**ids, "auto_done": False})
    assert not added.auto_done


def test_running_app_completes_saves_and_moves_on(qapp):
    talk = step("설명회", now_local() - timedelta(minutes=1), auto=True)
    after = step("지원 마감", now_local() + timedelta(days=9), kind=MilestoneKind.GOAL)
    controller = AppController(data_with(talk, after))

    controller.refresh()

    saved = storage.load().data.projects[0]
    assert [m.done for m in saved.milestones] == [True, False]
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_v5_file_gets_defaults():
    path = storage.data_path()
    path.parent.mkdir(parents=True)
    milestone = '{"id": "m", "kind": "goal", "title": "t", "due": "2027-01-01T23:59:00+09:00"}'
    path.write_text(
        '{"schema_version": 5, "settings": {"max_visible": 5}, "projects": [{"id": "p",'
        f' "name": "n", "color": "#000000", "created_at": "2026-12-01T00:00:00+09:00",'
        f' "milestones": [{milestone}]}}]}}',
        encoding="utf-8",
    )

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.settings.notify_hour == 9
    assert result.data.settings.max_visible == 5
    assert result.data.projects[0].milestones[0].auto_done is False
