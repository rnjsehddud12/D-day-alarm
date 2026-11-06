from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QInputMethodEvent, QKeyEvent
from PySide6.QtWidgets import QApplication

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.models import AppData, Milestone, Project, Settings, now_local
from dday_alarm.ui.shell import Mode
from dday_alarm.ui.views import detail_view


def project(memo: str = "") -> Project:
    milestone = Milestone(title="단계", due=now_local() + timedelta(days=30))
    return Project(name="가", color="#4F7CFF", milestones=[milestone], memo=memo)


@pytest.fixture
def controller(qapp):
    created = []

    def make(item: Project) -> AppController:
        app_controller = AppController(
            AppData(settings=Settings(default_notify_offsets_hours=[]), projects=[item])
        )
        app_controller.start()
        app_controller.open_detail(item.id)
        created.append(app_controller)
        return app_controller

    yield make
    for app_controller in created:
        app_controller.refresh_timer.stop()
        app_controller.fullscreen_timer.stop()
        app_controller.memo_save_timer.stop()
        app_controller.tray.hide()
        app_controller.shell.collapse()
        app_controller.overlay.deleteLater()


def type_korean(widget, text: str) -> None:
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(widget, event)


def memo_edit(app_controller):
    return app_controller.shell.panel.content().memo_edit


def test_detail_shows_saved_memo(controller):
    app_controller = controller(project("면접 복장 확인"))

    assert memo_edit(app_controller).toPlainText() == "면접 복장 확인"


def test_typing_updates_data_at_once_and_saves_after_pause(qtbot, controller):
    item = project()
    app_controller = controller(item)

    type_korean(memo_edit(app_controller), "포트폴리오 PDF")

    assert item.memo == "포트폴리오 PDF"
    assert not storage.data_path().exists() or storage.load().data.projects[0].memo == ""
    assert app_controller.memo_save_timer.isActive()
    qtbot.waitUntil(lambda: not app_controller.memo_save_timer.isActive(), timeout=3000)
    assert storage.load().data.projects[0].memo == "포트폴리오 PDF"


def test_continuous_typing_saves_once(qtbot, controller, monkeypatch):
    item = project()
    app_controller = controller(item)
    saves = []
    real_save = storage.save
    monkeypatch.setattr(storage, "save", lambda data: (saves.append(1), real_save(data)))

    for character in "자기소개서":
        type_korean(memo_edit(app_controller), character)

    qtbot.waitUntil(lambda: not app_controller.memo_save_timer.isActive(), timeout=3000)
    assert saves == [1]
    assert item.memo == "자기소개서"


def test_typing_does_not_rebuild_panel_or_lose_cursor(controller):
    app_controller = controller(project())
    editor = memo_edit(app_controller)

    type_korean(editor, "가나다")
    app_controller.refresh()

    assert memo_edit(app_controller) is editor
    assert editor.textCursor().position() == 3


def test_memo_survives_rebuild_from_other_change(controller):
    item = project()
    app_controller = controller(item)
    type_korean(memo_edit(app_controller), "아직 저장 전")

    app_controller.shell.panel.content().pin_button.click()

    assert memo_edit(app_controller).toPlainText() == "아직 저장 전"


def test_pending_memo_is_saved_when_app_quits(controller):
    item = project()
    app_controller = controller(item)
    type_korean(memo_edit(app_controller), "끄기 직전")

    QApplication.instance().aboutToQuit.emit()

    assert not app_controller.memo_save_timer.isActive()
    assert storage.load().data.projects[0].memo == "끄기 직전"


def test_flush_without_pending_memo_does_not_save(controller):
    app_controller = controller(project())

    app_controller.flush_pending_save()

    assert not storage.data_path().exists()


def test_escape_in_memo_still_closes_panel(controller):
    app_controller = controller(project())
    editor = memo_edit(app_controller)

    QApplication.sendEvent(
        editor, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )

    assert app_controller.shell.mode is Mode.COLLAPSED


def test_memo_does_not_affect_view_equality():
    item = project("가")
    first = detail_view(item, AppData(projects=[item]), now_local())
    item.memo = "나"
    second = detail_view(item, AppData(projects=[item]), now_local())

    assert first == second
    assert second.memo == "나"
