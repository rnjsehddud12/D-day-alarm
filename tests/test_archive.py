from datetime import datetime, timedelta, timezone

import pytest
from PySide6.QtCore import QTimer

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.logic import restore_project, stored_projects
from dday_alarm.models import AppData, Milestone, Project, ProjectStatus, Settings
from dday_alarm.ui import theme
from dday_alarm.ui.archive_dialog import ArchiveDialog
from dday_alarm.ui.views import stored_rows

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 6, 9, 0, tzinfo=KST)


def project(name: str, status=ProjectStatus.ACTIVE, completed_days_ago=None, **fields) -> Project:
    completed = None if completed_days_ago is None else NOW - timedelta(days=completed_days_ago)
    return Project(name=name, color="#4F7CFF", status=status, completed_at=completed, **fields)


def test_stored_projects_are_done_and_archived_only_recent_first():
    items = [
        project("진행", ProjectStatus.ACTIVE),
        project("보관나", ProjectStatus.ARCHIVED),
        project("오래전", ProjectStatus.DONE, 30),
        project("보관가", ProjectStatus.ARCHIVED),
        project("최근", ProjectStatus.DONE, 1),
    ]

    assert [item.name for item in stored_projects(items)] == ["최근", "오래전", "보관가", "보관나"]


def test_restore_makes_project_active_and_clears_completion():
    item = project("가", ProjectStatus.DONE, 1)

    restore_project(item)

    assert item.status is ProjectStatus.ACTIVE
    assert item.completed_at is None


def test_rows_show_status_completion_day_and_last_due():
    done = project(
        "완료",
        ProjectStatus.DONE,
        1,
        milestones=[
            Milestone(title="가", due=datetime(2026, 11, 1, 17, 0, tzinfo=KST)),
            Milestone(title="나", due=datetime(2026, 11, 4, 23, 59, tzinfo=KST)),
        ],
    )
    archived = project("보관", ProjectStatus.ARCHIVED)

    first, second = stored_rows(AppData(projects=[archived, done]), NOW)

    assert first.status_text == f"{theme.TEXT_STATUS_DONE} · 11월 5일"
    assert first.detail == theme.TEXT_LAST_DUE.format(due="11월 4일 (수) 23:59")
    assert second.status_text == theme.TEXT_STATUS_ARCHIVED
    assert second.detail == theme.TEXT_NO_DUE_LINE


def test_dialog_lists_rows_and_shows_empty_message(qtbot):
    dialog = ArchiveDialog(())
    qtbot.addWidget(dialog)
    assert dialog.row_widgets == []

    dialog.set_rows(stored_rows(AppData(projects=[project("가", ProjectStatus.DONE, 1)]), NOW))

    assert len(dialog.row_widgets) == 1


@pytest.fixture
def controller(qapp):
    data = AppData(
        settings=Settings(default_notify_offsets_hours=[]),
        projects=[
            project("진행 중", milestones=[Milestone(title="가", due=NOW + timedelta(days=30))]),
            project("완료한 것", ProjectStatus.DONE, 1),
            project("보관한 것", ProjectStatus.ARCHIVED),
        ],
    )
    app_controller = AppController(data)
    app_controller.start()
    yield app_controller
    app_controller.refresh_timer.stop()
    app_controller.fullscreen_timer.stop()
    app_controller.tray.hide()
    app_controller.overlay.deleteLater()


def run_in_archive(controller, act) -> dict:
    seen = {}

    def step() -> None:
        dialog = controller._archive_dialog
        seen["before"] = [row.name for row in dialog.rows]
        act(dialog)
        seen["after"] = [row.name for row in dialog.rows]
        dialog.accept()

    QTimer.singleShot(0, step)
    controller.archive_action.trigger()
    return seen


def test_tray_menu_opens_archive_with_stored_projects(controller):
    seen = run_in_archive(controller, lambda dialog: None)

    assert seen["before"] == ["완료한 것", "보관한 것"]
    assert controller._archive_dialog is None


def test_restoring_brings_project_back_to_widget_and_keeps_dialog_open(controller):
    target = controller._data.projects[1]

    seen = run_in_archive(controller, lambda dialog: dialog.row_widgets[0].restore_button.click())

    assert seen["after"] == ["보관한 것"]
    assert target.status is ProjectStatus.ACTIVE
    assert "완료한 것" in [row.name for row in controller.overlay._rows]
    assert storage.load().data.projects[1].status is ProjectStatus.ACTIVE


def test_deleting_forever_confirms_first(controller, monkeypatch):
    asked = []
    monkeypatch.setattr(controller, "_ask_delete", lambda text: asked.append(text) or True)

    seen = run_in_archive(controller, lambda dialog: dialog.row_widgets[1].delete_button.click())

    assert "보관한 것" in asked[0]
    assert seen["after"] == ["완료한 것"]
    assert [item.name for item in storage.load().data.projects] == ["진행 중", "완료한 것"]


def test_cancelled_delete_keeps_project(controller, monkeypatch):
    monkeypatch.setattr(controller, "_ask_delete", lambda _text: False)

    seen = run_in_archive(controller, lambda dialog: dialog.row_widgets[1].delete_button.click())

    assert seen["after"] == seen["before"]
    assert len(controller._data.projects) == 3


def test_archive_does_not_open_twice(controller):
    nested = []

    def act(dialog) -> None:
        controller.open_archive()
        nested.append(controller._archive_dialog is dialog)

    run_in_archive(controller, act)

    assert nested == [True]


def test_completed_from_widget_appears_in_archive(controller):
    target = controller._data.projects[0]
    controller.mark_project_done(target.id)

    seen = run_in_archive(controller, lambda dialog: None)

    assert seen["before"][0] == "진행 중"
