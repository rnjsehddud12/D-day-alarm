import logging
import os
import subprocess
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QDate, QLockFile, QPoint, Qt, QTimer
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from dday_alarm import app as app_module
from dday_alarm import launcher, storage, winapi
from dday_alarm.app import (
    LOG_FILE_NAME,
    LOG_MAX_BYTES,
    REFRESH_INTERVAL_MS,
    AppController,
    BoundedFileHandler,
    SingleInstance,
    configure_logging,
    instance_lock_path,
    instance_server_name,
    load_data_or_notify,
    log_uncaught_exception,
    position_from_settings,
    tray_tooltip,
)
from dday_alarm.logic import find_project
from dday_alarm.models import (
    AppData,
    Milestone,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
    now_local,
)
from dday_alarm.ui import theme
from dday_alarm.ui.overlay import overlay_rows

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)
# 알림이 저장을 일으키면 "아무것도 저장되지 않음"을 확인하는 테스트를 방해한다.
QUIET = Settings(default_notify_offsets_hours=[])
PROCESS_TIMEOUT_S = 30
PROCESS_TIMEOUT_MS = PROCESS_TIMEOUT_S * 1000


def project_due_in(name: str, days: int, **fields) -> Project:
    milestone = Milestone(title="마감", due=NOW + timedelta(days=days))
    return Project(name=name, color="#4F7CFF", milestones=[milestone], **fields)


def test_server_name_is_stable_and_separate_per_data_folder():
    first = instance_server_name(Path("C:/a"))

    assert first == instance_server_name(Path("C:/a"))
    assert first != instance_server_name(Path("C:/b"))


def test_server_name_treats_relative_and_absolute_path_as_same_folder():
    assert instance_server_name(Path(".devdata")) == instance_server_name(Path.cwd() / ".devdata")


def test_tooltip_without_projects():
    assert theme.TEXT_NO_PROJECTS in tray_tooltip(AppData(), NOW)


def test_tooltip_shows_most_urgent_project():
    data = AppData(projects=[project_due_in("나중", 30), project_due_in("캡스톤", 2)])

    assert tray_tooltip(data, NOW) == f"{theme.APP_NAME}\n캡스톤 D-2"


@pytest.fixture
def isolated_instance_name(request, tmp_path, qapp):
    return instance_server_name(tmp_path / request.node.name)


def test_first_instance_acquires_and_second_calls_it(qtbot, isolated_instance_name):
    first = SingleInstance(isolated_instance_name)
    second = SingleInstance(isolated_instance_name)

    assert first.acquire() is True
    with qtbot.waitSignal(first.activated, timeout=PROCESS_TIMEOUT_MS):
        assert second.acquire() is False


def test_acquire_holds_lock_from_check_until_listen(isolated_instance_name, monkeypatch):
    # 동시 실행 경합은 구간이 짧아 프로세스 테스트로는 재현되지 않으므로 잠금을 직접 확인한다.
    instance = SingleInstance(isolated_instance_name)
    other = QLockFile(instance_lock_path(isolated_instance_name))
    acquired_during_check = []

    def check_lock() -> bool:
        acquired_during_check.append(other.tryLock(0))
        return False

    monkeypatch.setattr(instance, "_call_running_instance", check_lock)

    assert instance.acquire() is True
    assert acquired_during_check == [False]
    assert other.tryLock(0) is True
    other.unlock()


def test_instance_name_is_free_again_after_first_is_gone(isolated_instance_name):
    first = SingleInstance(isolated_instance_name)
    assert first.acquire() is True
    first._server.close()

    assert SingleInstance(isolated_instance_name).acquire() is True


@pytest.fixture
def controller(qapp):
    app_controller = AppController(
        AppData(settings=QUIET, projects=[project_due_in("캡스톤", 2)]),
    )
    yield app_controller
    app_controller.refresh_timer.stop()
    app_controller.fullscreen_timer.stop()
    app_controller.tray.hide()
    app_controller.overlay.close()
    app_controller.overlay.deleteLater()


def test_tray_menu_is_short_and_settings_live_in_settings_window(controller):
    texts = [action.text() for action in controller.menu.actions() if not action.isSeparator()]

    assert texts == [
        theme.TEXT_NEW_PROJECT,
        theme.TEXT_BOARD,
        theme.TEXT_ARCHIVE_TITLE,
        theme.TEXT_HIDE_WIDGET,
        theme.TEXT_SETTINGS,
        theme.TEXT_QUIT,
    ]
    assert controller.tray.contextMenu() is controller.menu
    assert controller.toggle_widget_action.isEnabled()


def fill_and_save_dialog(controller, name: str, due_date: QDate | None = None) -> None:
    """모달 exec가 시작된 뒤에 실제 창을 채워 저장한다."""

    def act() -> None:
        dialog = controller._project_dialog
        dialog.name_edit.setText(name)
        if due_date is not None:
            dialog.milestone_rows[0].date_edit.setDate(due_date)
        dialog.save_button.click()

    QTimer.singleShot(0, act)


def test_new_project_action_is_enabled_and_opens_real_dialog(qapp, controller):
    assert controller.new_project_action.isEnabled()
    fill_and_save_dialog(controller, "새 과제", QDate(2026, 12, 1))

    controller.new_project_action.trigger()

    names = [row.name for row in controller.overlay._rows]
    assert "새 과제" in names


def test_new_project_survives_restart(qapp, controller):
    fill_and_save_dialog(controller, "새 과제", QDate(2026, 12, 1))

    controller.open_new_project()

    reloaded = storage.load().data
    created = next(item for item in reloaded.projects if item.name == "새 과제")
    assert created.milestones[0].due.date().isoformat() == "2026-12-01"
    assert created.milestones[0].due.time().strftime("%H:%M") == "23:59"
    assert created.milestones[0].due.utcoffset() is not None


def test_cancelled_dialog_changes_nothing(qapp, controller):
    QTimer.singleShot(0, lambda: controller._project_dialog.reject())

    controller.open_new_project()

    assert not storage.data_path().exists()
    assert controller._project_dialog is None


def test_edit_project_applies_immediately_and_survives_restart(qapp, controller):
    project_id = controller._data.projects[0].id
    fill_and_save_dialog(controller, "이름 바꿈")

    controller.open_edit_project(project_id)

    assert controller.overlay._rows[0].name == "이름 바꿈"
    assert controller.tray.toolTip().splitlines()[1].startswith("이름 바꿈")
    reloaded = storage.load().data
    assert reloaded.projects[0].id == project_id
    assert reloaded.projects[0].name == "이름 바꿈"


def test_edit_unknown_project_does_nothing(controller):
    controller.open_edit_project("없는 id")

    assert controller._project_dialog is None


def test_second_dialog_does_not_open_while_one_is_open(qapp, controller):
    project_id = controller._data.projects[0].id
    seen = []

    def act() -> None:
        first = controller._project_dialog
        controller.open_new_project()
        controller.open_edit_project(project_id)
        seen.append(controller._project_dialog is first)
        first.reject()

    QTimer.singleShot(0, act)

    controller.open_new_project()

    assert seen == [True]
    assert len(controller._data.projects) == 1


def test_row_right_click_opens_real_menu_with_edit_complete_delete(qapp, controller):
    project_id = controller._data.projects[0].id
    shown = []

    def act() -> None:
        popup = qapp.activePopupWidget()
        shown.append([action.text() for action in popup.actions() if not action.isSeparator()])
        popup.close()

    QTimer.singleShot(0, act)

    controller.overlay.row_context_requested.emit(project_id, QPoint(5, 6))

    assert shown == [
        [
            theme.TEXT_EDIT,
            theme.TEXT_COMPLETE,
            theme.TEXT_DELETE,
            theme.TEXT_NEW_PROJECT,
            theme.TEXT_SETTINGS,
        ]
    ]


def test_clicking_empty_widget_opens_new_project_and_adds_it(qapp):
    controller = AppController(AppData())
    controller.refresh()
    fill_and_save_dialog(controller, "첫 프로젝트", QDate(2026, 12, 1))

    controller.overlay.new_project_requested.emit()

    assert [row.name for row in controller.overlay._rows] == ["첫 프로젝트"]
    assert storage.load().data.projects[0].name == "첫 프로젝트"
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_right_click_on_background_offers_new_project(qapp):
    controller = AppController(AppData())
    shown = []

    def act() -> None:
        popup = qapp.activePopupWidget()
        shown.append([action.text() for action in popup.actions() if not action.isSeparator()])
        fill_and_save_dialog(controller, "우클릭으로 추가")
        popup.actions()[0].trigger()
        popup.close()

    QTimer.singleShot(0, act)

    controller.overlay.background_context_requested.emit(QPoint(5, 6))

    assert shown == [
        [theme.TEXT_NEW_PROJECT, theme.TEXT_BOARD, theme.TEXT_ARCHIVE_TITLE, theme.TEXT_SETTINGS]
    ]
    assert controller._data.projects[0].name == "우클릭으로 추가"
    controller.tray.hide()
    controller.overlay.deleteLater()


@pytest.fixture
def opened(monkeypatch):
    """실제 창이 열리지 않도록 launcher의 시스템 호출만 기록한다."""
    calls = []
    monkeypatch.setattr(launcher.os, "startfile", calls.append)
    monkeypatch.setattr(webbrowser, "open", lambda url: calls.append(url) or True)
    return calls


@pytest.fixture
def notices(monkeypatch):
    shown = []
    monkeypatch.setattr(
        app_module.QToolTip,
        "showText",
        lambda _position, text, _widget=None: shown.append(text),
    )
    return shown


@pytest.fixture
def resource_controller(qapp, tmp_path):
    existing_a = tmp_path / "이력서.pdf"
    existing_b = tmp_path / "자소서.pdf"
    existing_a.touch()
    existing_b.touch()
    project = project_due_in("캡스톤", 2)
    project.resources = [
        Resource(type=ResourceType.FOLDER, label="폴더", target=str(tmp_path)),
        Resource(type=ResourceType.FILE, label="이력서", target=str(existing_a)),
        Resource(type=ResourceType.FILE, label="자소서", target=str(existing_b)),
        Resource(type=ResourceType.FILE, label="지운 파일", target=str(tmp_path / "없음.pdf")),
        Resource(type=ResourceType.URL, label="공고", target="https://example.com"),
    ]
    app_controller = AppController(AppData(projects=[project]))
    app_controller.refresh()
    yield app_controller
    app_controller.refresh_timer.stop()
    app_controller.tray.hide()
    app_controller.overlay.deleteLater()


def test_single_folder_opens_immediately(resource_controller, opened, tmp_path):
    project = resource_controller._data.projects[0]

    resource_controller.open_resources(project.id, "folder", QPoint(1, 2))

    assert opened == [str(tmp_path)]


def test_single_link_opens_in_browser(resource_controller, opened):
    project = resource_controller._data.projects[0]

    resource_controller.open_resources(project.id, "url", QPoint(1, 2))

    assert opened == ["https://example.com"]


def chooser_items(qapp) -> list:
    return [action for action in qapp.activePopupWidget().actions() if not action.isSeparator()]


def test_several_of_same_type_opens_chooser_and_only_picked_one_opens(
    qapp, resource_controller, opened, tmp_path
):
    project = resource_controller._data.projects[0]

    def act() -> None:
        next(item for item in chooser_items(qapp) if item.text() == "자소서").trigger()
        qapp.activePopupWidget().close()

    QTimer.singleShot(0, act)
    resource_controller.open_resources(project.id, "file", QPoint(1, 2))

    assert opened == [str(tmp_path / "자소서.pdf")]


def test_chooser_lists_title_and_marks_missing_path(qapp, resource_controller, opened, tmp_path):
    project = resource_controller._data.projects[0]
    seen = {}

    def act() -> None:
        items = chooser_items(qapp)
        seen["title"] = items[0].text()
        seen["title_enabled"] = items[0].isEnabled()
        seen["items"] = [(item.text(), item.isEnabled(), item.toolTip()) for item in items[1:]]
        qapp.activePopupWidget().close()

    QTimer.singleShot(0, act)
    resource_controller.open_resources(project.id, "file", QPoint(1, 2))

    assert "열 파일 선택" in seen["title"]
    assert "캡스톤" in seen["title"]
    assert seen["title_enabled"] is False
    assert seen["items"] == [
        ("이력서", True, str(tmp_path / "이력서.pdf")),
        ("자소서", True, str(tmp_path / "자소서.pdf")),
        (f"지운 파일\t{theme.TEXT_PATH_MISSING}", False, str(tmp_path / "없음.pdf")),
    ]
    assert opened == []


def test_closing_chooser_opens_nothing(qapp, resource_controller, opened):
    project = resource_controller._data.projects[0]

    QTimer.singleShot(0, lambda: qapp.activePopupWidget().close())
    resource_controller.open_resources(project.id, "file", QPoint(1, 2))

    assert opened == []


def test_missing_single_path_shows_notice_without_opening(qapp, opened, notices, tmp_path):
    project = project_due_in("가", 1)
    missing = str(tmp_path / "없는 폴더")
    project.resources = [Resource(type=ResourceType.FOLDER, label="폴더", target=missing)]
    controller = AppController(AppData(projects=[project]))

    controller.open_resources(project.id, "folder", QPoint(1, 2))

    assert opened == []
    assert notices == [f"{theme.TEXT_PATH_MISSING}\n{missing}"]
    controller.overlay.deleteLater()


def test_open_failure_shows_notice_and_keeps_running(
    resource_controller, notices, monkeypatch, tmp_path
):
    def fail(_path):
        raise OSError("연결된 프로그램 없음")

    monkeypatch.setattr(launcher.os, "startfile", fail)
    project = resource_controller._data.projects[0]

    resource_controller.open_resources(project.id, "folder", QPoint(1, 2))

    assert notices == [f"{theme.TEXT_OPEN_FAILED}\n{tmp_path}"]


def test_unknown_project_or_type_without_resources_does_nothing(qapp, opened, notices):
    project = project_due_in("가", 1)
    controller = AppController(AppData(projects=[project]))

    controller.open_resources("없는 id", "folder", QPoint(1, 2))
    controller.open_resources(project.id, "folder", QPoint(1, 2))

    assert opened == []
    assert notices == []
    controller.overlay.deleteLater()


def test_refresh_does_not_touch_disk_for_resources(resource_controller, monkeypatch):
    def fail(_resource):
        raise AssertionError("주기적 갱신에서 경로를 확인하면 네트워크 드라이브에서 멈춘다")

    monkeypatch.setattr(launcher, "resource_exists", fail)

    resource_controller.refresh()


def test_resources_added_in_dialog_survive_restart(qapp, controller, monkeypatch):
    project_id = controller._data.projects[0].id

    def act() -> None:
        dialog = controller._project_dialog
        dialog.link_edit.setText("example.com")
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    controller.open_edit_project(project_id)

    [saved] = storage.load().data.projects[0].resources
    assert saved.target == "https://example.com"
    assert saved.label == "example.com"


def choose_in_row_menu(qapp, controller, project_id: str, text: str, then=None) -> None:
    """실제 우클릭 메뉴를 띄워 항목을 고른다. then은 항목이 연 모달 창을 처리한다."""

    def act() -> None:
        popup = qapp.activePopupWidget()
        action = next(item for item in popup.actions() if item.text() == text)
        if then is not None:
            QTimer.singleShot(0, then)
        action.trigger()
        popup.close()

    QTimer.singleShot(0, act)
    controller.overlay.row_context_requested.emit(project_id, QPoint(5, 6))


def click_message_box_button(qapp, text: str) -> None:
    box = qapp.activeModalWidget()
    assert isinstance(box, QMessageBox)
    next(button for button in box.buttons() if button.text() == text).click()


@pytest.fixture
def two_project_controller(qapp, monkeypatch):
    monkeypatch.setattr(app_module, "now_local", lambda: NOW)
    data = AppData(
        settings=QUIET, projects=[project_due_in("캡스톤", 2), project_due_in("전기기사", 6)]
    )
    app_controller = AppController(data)
    app_controller.refresh()
    yield app_controller
    app_controller.refresh_timer.stop()
    app_controller.tray.hide()
    app_controller.overlay.deleteLater()


def test_complete_removes_from_widget_and_keeps_data_after_restart(qapp, two_project_controller):
    controller = two_project_controller
    target = controller._data.projects[0]

    choose_in_row_menu(qapp, controller, target.id, theme.TEXT_COMPLETE)

    assert [row.name for row in controller.overlay._rows] == ["전기기사"]
    reloaded = storage.load().data
    saved = find_project(reloaded, target.id)
    assert saved.status is ProjectStatus.DONE
    assert saved.completed_at == NOW
    assert saved.milestones[0].title == "마감"
    assert [row.name for row in overlay_rows(reloaded, NOW)[0]] == ["전기기사"]


def test_delete_confirmed_removes_project_and_survives_restart(qapp, two_project_controller):
    controller = two_project_controller
    target = controller._data.projects[0]

    choose_in_row_menu(
        qapp,
        controller,
        target.id,
        theme.TEXT_DELETE,
        then=lambda: click_message_box_button(qapp, theme.TEXT_DELETE),
    )

    assert [row.name for row in controller.overlay._rows] == ["전기기사"]
    assert find_project(storage.load().data, target.id) is None


def test_delete_cancelled_changes_nothing(qapp, two_project_controller):
    controller = two_project_controller

    choose_in_row_menu(
        qapp,
        controller,
        controller._data.projects[0].id,
        theme.TEXT_DELETE,
        then=lambda: click_message_box_button(qapp, theme.TEXT_CANCEL),
    )

    assert len(controller._data.projects) == 2
    assert not storage.data_path().exists()


def test_delete_confirmation_names_project_and_defaults_to_cancel(qapp, two_project_controller):
    controller = two_project_controller
    seen = {}

    def inspect() -> None:
        box = qapp.activeModalWidget()
        seen["text"] = box.text()
        seen["default"] = box.defaultButton().text()
        click_message_box_button(qapp, theme.TEXT_CANCEL)

    QTimer.singleShot(0, inspect)
    controller.confirm_delete_project(controller._data.projects[0].id)

    assert "캡스톤" in seen["text"]
    assert seen["default"] == theme.TEXT_CANCEL


def test_escape_on_delete_confirmation_cancels(qapp, qtbot, two_project_controller):
    controller = two_project_controller

    QTimer.singleShot(0, lambda: qtbot.keyClick(qapp.activeModalWidget(), Qt.Key.Key_Escape))
    controller.confirm_delete_project(controller._data.projects[0].id)

    assert len(controller._data.projects) == 2


def test_enter_on_delete_confirmation_cancels(qapp, qtbot, two_project_controller):
    controller = two_project_controller

    QTimer.singleShot(0, lambda: qtbot.keyClick(qapp.activeModalWidget(), Qt.Key.Key_Return))
    controller.confirm_delete_project(controller._data.projects[0].id)

    assert len(controller._data.projects) == 2


def test_widget_shows_empty_state_after_last_project_is_gone(qapp, controller):
    controller.refresh()

    controller.mark_project_done(controller._data.projects[0].id)

    assert controller.overlay._rows == []
    assert controller.tray.toolTip().endswith(theme.TEXT_NO_PROJECTS)


def test_more_count_updates_when_visible_project_is_completed(qapp, monkeypatch):
    monkeypatch.setattr(app_module, "now_local", lambda: NOW)
    projects = [project_due_in(f"프로젝트{index}", index + 1) for index in range(4)]
    controller = AppController(AppData(projects=projects))
    controller.refresh()
    assert controller.overlay._more_count == 1

    controller.mark_project_done(projects[0].id)

    assert [row.name for row in controller.overlay._rows] == [
        "프로젝트1",
        "프로젝트2",
        "프로젝트3",
    ]
    assert controller.overlay._more_count == 0
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_complete_and_delete_of_unknown_project_do_nothing(controller):
    controller.mark_project_done("없는 id")
    controller.confirm_delete_project("없는 id")

    assert len(controller._data.projects) == 1
    assert not storage.data_path().exists()


def test_failed_save_after_delete_warns_and_keeps_running(controller, monkeypatch):
    messages = []
    monkeypatch.setattr(controller.tray, "showMessage", lambda _title, text: messages.append(text))

    def fail_save(_data):
        raise PermissionError("저장 거부")

    monkeypatch.setattr(storage, "save", fail_save)
    monkeypatch.setattr(controller, "_ask_delete", lambda _name: True)

    controller.confirm_delete_project(controller._data.projects[0].id)

    assert messages == [theme.TEXT_SAVE_FAILED]
    assert controller._data.projects == []


def test_choosing_edit_in_row_menu_edits_that_project(qapp, controller):
    project_id = controller._data.projects[0].id

    def act() -> None:
        popup = qapp.activePopupWidget()
        fill_and_save_dialog(controller, "메뉴로 수정")
        popup.actions()[0].trigger()
        popup.close()

    QTimer.singleShot(0, act)

    controller.overlay.row_context_requested.emit(project_id, QPoint(5, 6))

    assert storage.load().data.projects[0].name == "메뉴로 수정"
    assert controller.overlay._rows[0].name == "메뉴로 수정"


def test_dragged_position_is_saved_and_restored_after_restart(qapp, controller):
    area = QApplication.primaryScreen().availableGeometry()
    target = QPoint(area.left() + 40, area.top() + 50)

    controller.overlay.set_custom_position(target)
    controller.overlay.moved.emit(target)

    saved = storage.load().data
    assert (saved.settings.position["x"], saved.settings.position["y"]) == (target.x(), target.y())
    restored = AppController(saved)
    assert restored.overlay.pos() == target
    restored.overlay.deleteLater()


def test_reset_position_returns_to_corner_and_clears_setting(qapp):
    area = QApplication.primaryScreen().availableGeometry()
    position = {"screen": "", "x": area.left() + 40, "y": area.top() + 50}
    controller = AppController(AppData(settings=Settings(position=position)))
    assert controller.overlay.pos() == QPoint(position["x"], position["y"])

    controller.reset_position_action.trigger()

    assert controller.overlay.frameGeometry().right() == area.right() - 16
    assert controller._data.settings.position is None
    assert storage.load().data.settings.position is None
    controller.overlay.deleteLater()


@pytest.mark.parametrize(
    "position",
    [None, {}, {"x": 1}, {"x": "1", "y": 2}, {"x": True, "y": 2}],
)
def test_bad_saved_position_means_default_position(position):
    assert position_from_settings(position) is None


def test_valid_saved_position():
    assert position_from_settings({"screen": "A", "x": -5, "y": 7}) == QPoint(-5, 7)


@pytest.fixture
def fullscreen(monkeypatch):
    """숨김 동작만 보는 테스트라 한 번 확인으로 숨긴다. 연속 확인은 따로 테스트한다."""
    state = {"active": False}
    monkeypatch.setattr(winapi, "is_fullscreen_active", lambda: state["active"])
    monkeypatch.setattr(app_module, "FULLSCREEN_CONFIRM_CHECKS", 1)
    return state


def test_single_fullscreen_blip_does_not_hide_widget(controller, monkeypatch):
    controller.start()
    states = iter([True, False, True, False])
    monkeypatch.setattr(winapi, "is_fullscreen_active", lambda: next(states))

    for _ in range(4):
        controller.check_fullscreen()
        assert controller.overlay.isVisible()


def test_fullscreen_confirmed_twice_hides_and_ending_shows_immediately(controller, monkeypatch):
    controller.start()
    states = iter([True, True, False])
    monkeypatch.setattr(winapi, "is_fullscreen_active", lambda: next(states))

    controller.check_fullscreen()
    assert controller.overlay.isVisible()
    controller.check_fullscreen()
    assert not controller.overlay.isVisible()
    controller.check_fullscreen()
    assert controller.overlay.isVisible()


def test_fullscreen_hides_widget_and_ending_it_brings_it_back(controller, fullscreen):
    controller.start()

    fullscreen["active"] = True
    controller.fullscreen_timer.timeout.emit()
    assert not controller.overlay.isVisible()

    fullscreen["active"] = False
    controller.fullscreen_timer.timeout.emit()
    assert controller.overlay.isVisible()


def test_widget_hidden_by_user_stays_hidden_after_fullscreen(controller, fullscreen):
    controller.start()
    controller.hide_widget()

    fullscreen["active"] = True
    controller.check_fullscreen()
    fullscreen["active"] = False
    controller.check_fullscreen()

    assert not controller.overlay.isVisible()
    assert controller.toggle_widget_action.text() == theme.TEXT_SHOW_WIDGET


def test_user_can_call_widget_during_fullscreen_until_it_ends(controller, fullscreen):
    controller.start()
    fullscreen["active"] = True
    controller.check_fullscreen()

    controller.on_second_launch()
    assert controller.overlay.isVisible()

    controller.check_fullscreen()
    assert controller.overlay.isVisible()

    fullscreen["active"] = False
    controller.check_fullscreen()
    fullscreen["active"] = True
    controller.check_fullscreen()
    assert not controller.overlay.isVisible()


def test_app_started_during_fullscreen_stays_hidden(controller, fullscreen):
    fullscreen["active"] = True

    controller.start()

    assert not controller.overlay.isVisible()


def test_fullscreen_timer_is_coarse_and_every_two_seconds(controller):
    controller.start()

    assert controller.fullscreen_timer.isActive()
    assert controller.fullscreen_timer.interval() == 2_000
    assert controller.fullscreen_timer.timerType() is Qt.TimerType.VeryCoarseTimer


def test_no_fullscreen_polling_when_setting_is_off(qapp, fullscreen):
    settings = Settings(hide_on_fullscreen=False, default_notify_offsets_hours=[])
    controller = AppController(AppData(settings=settings))
    fullscreen["active"] = True

    controller.start()

    assert not controller.fullscreen_timer.isActive()
    assert controller.overlay.isVisible()
    assert controller.hide_on_fullscreen_action.isChecked() is False
    controller.refresh_timer.stop()
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_turning_setting_off_during_fullscreen_shows_widget_and_saves(controller, fullscreen):
    controller.start()
    fullscreen["active"] = True
    controller.check_fullscreen()

    controller.hide_on_fullscreen_action.trigger()

    assert not controller.fullscreen_timer.isActive()
    assert controller.overlay.isVisible()
    assert storage.load().data.settings.hide_on_fullscreen is False


def test_turning_setting_on_starts_checking_immediately(qapp, fullscreen):
    settings = Settings(hide_on_fullscreen=False, default_notify_offsets_hours=[])
    controller = AppController(AppData(settings=settings))
    controller.start()
    fullscreen["active"] = True

    controller.hide_on_fullscreen_action.trigger()

    assert controller.fullscreen_timer.isActive()
    assert not controller.overlay.isVisible()
    controller.fullscreen_timer.stop()
    controller.refresh_timer.stop()
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_fullscreen_closes_open_panel(controller, fullscreen):
    controller.start()
    controller.shell.show_list(pinned=True)

    fullscreen["active"] = True
    controller.check_fullscreen()

    assert controller.shell.panel is None
    assert not controller.overlay.isVisible()


@pytest.fixture
def toasts(monkeypatch):
    shown = []
    monkeypatch.setattr(
        QSystemTrayIcon, "showMessage", lambda _tray, title, body: shown.append((title, body))
    )
    return shown


def soon_project(hours: float, name: str = "캡스톤") -> Project:
    due = now_local() + timedelta(hours=hours)
    return Project(name=name, color="#4F7CFF", milestones=[Milestone(title="시연", due=due)])


def test_due_soon_sends_tray_notification_once_and_saves_record(qapp, toasts):
    project = soon_project(2.5)
    controller = AppController(AppData(projects=[project]))

    controller.start()
    controller.refresh()

    [(title, body)] = toasts
    assert title == theme.TEXT_NOTIFY_TITLE
    assert "캡스톤 · 시연" in body
    assert "남음" in body
    saved = storage.load().data.projects[0].milestones[0]
    assert saved.notified_hours == [72, 24, 3]
    controller.refresh_timer.stop()
    controller.fullscreen_timer.stop()
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_notification_is_not_repeated_after_restart(qapp, toasts):
    project = soon_project(2.5)
    first = AppController(AppData(projects=[project]))
    first.refresh()
    assert len(toasts) == 1
    first.overlay.deleteLater()

    second = AppController(storage.load().data)
    second.refresh()

    assert len(toasts) == 1
    second.overlay.deleteLater()


def test_moving_due_date_allows_notification_again(qapp, toasts):
    project = soon_project(2.5)
    controller = AppController(AppData(projects=[project]))
    controller.refresh()
    milestone = project.milestones[0]

    def act() -> None:
        row = controller._project_dialog.milestone_rows[0]
        row.date_edit.setDate(row.date_edit.date().addDays(1))
        controller._project_dialog.save_button.click()

    QTimer.singleShot(0, act)
    controller.open_edit_project(project.id)

    assert len(toasts) == 2
    assert milestone.notified_hours
    controller.overlay.deleteLater()


def test_nothing_due_sends_nothing_and_saves_nothing(qapp, toasts):
    controller = AppController(AppData(projects=[soon_project(24 * 30)]))

    controller.refresh()

    assert toasts == []
    assert not storage.data_path().exists()
    controller.overlay.deleteLater()


def test_clicking_notification_opens_that_project(qapp, toasts):
    project = soon_project(2.5, "알림 프로젝트")
    controller = AppController(AppData(projects=[soon_project(24 * 30, "다른 것"), project]))
    controller.start()
    controller.hide_widget()

    controller.tray.messageClicked.emit()

    assert controller.overlay.isVisible() or controller.shell.panel is not None
    assert controller.shell.detail_id == project.id
    controller.shell.collapse()
    controller.refresh_timer.stop()
    controller.fullscreen_timer.stop()
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_clicking_message_with_no_notification_does_nothing(qapp, controller):
    controller.tray.messageClicked.emit()

    assert controller.shell.panel is None


def test_failed_save_of_record_does_not_resend_while_running(qapp, toasts, monkeypatch):
    controller = AppController(AppData(projects=[soon_project(2.5)]))

    def fail_save(_data):
        raise PermissionError("저장 거부")

    monkeypatch.setattr(storage, "save", fail_save)

    controller.refresh()
    controller.refresh()

    notifications = [item for item in toasts if item[0] == theme.TEXT_NOTIFY_TITLE]
    assert len(notifications) == 1
    controller.overlay.deleteLater()


def test_setting_actions_start_from_saved_values(qapp):
    settings = Settings(always_on_top=False, dday_show_minutes=True)
    controller = AppController(AppData(settings=settings))

    assert controller.always_on_top_action.isChecked() is False
    assert controller.dday_minutes_action.isChecked() is True
    assert not controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    controller.overlay.deleteLater()


def test_toggling_always_on_top_applies_and_persists(controller):
    controller.start()

    controller.always_on_top_action.trigger()

    assert not controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert controller.overlay.isVisible()
    assert storage.load().data.settings.always_on_top is False


def test_toggling_always_on_top_keeps_hidden_widget_hidden(controller):
    controller.start()
    controller.hide_widget()

    controller.always_on_top_action.trigger()

    assert not controller.overlay.isVisible()


def test_toggling_minutes_updates_widget_and_tooltip_and_persists(qapp, monkeypatch):
    monkeypatch.setattr(app_module, "now_local", lambda: NOW)
    due = NOW + timedelta(hours=3, minutes=20)
    project = Project(name="과제", color="#4F7CFF", milestones=[Milestone(title="제출", due=due)])
    controller = AppController(AppData(projects=[project]))
    controller.start()
    assert controller.overlay._rows[0].label == "D-DAY 17:40"

    controller.dday_minutes_action.trigger()

    assert controller.overlay._rows[0].label == "D-DAY 3시간 20분"
    assert controller.tray.toolTip().endswith("과제 D-DAY 3시간 20분")
    assert storage.load().data.settings.dday_show_minutes is True
    controller.refresh_timer.stop()
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_failed_settings_save_warns_and_keeps_running(controller, monkeypatch):
    messages = []
    monkeypatch.setattr(controller.tray, "showMessage", lambda _title, text: messages.append(text))

    def fail_save(_data):
        raise PermissionError("저장 거부")

    monkeypatch.setattr(storage, "save", fail_save)

    controller.dday_minutes_action.trigger()

    assert messages == [theme.TEXT_SAVE_FAILED]
    assert controller.dday_minutes_action.isChecked()


def test_autostart_action_follows_registry(controller):
    assert controller.autostart_action.isChecked() is False

    controller.autostart_action.trigger()
    assert winapi.is_autostart_enabled() is True
    assert controller.autostart_action.isChecked() is True

    controller.autostart_action.trigger()
    assert winapi.is_autostart_enabled() is False
    assert controller.autostart_action.isChecked() is False


def test_autostart_failure_warns_and_shows_real_state(controller, monkeypatch):
    messages = []
    monkeypatch.setattr(controller.tray, "showMessage", lambda _title, text: messages.append(text))

    def fail(_enabled):
        raise PermissionError("레지스트리 거부")

    monkeypatch.setattr(winapi, "set_autostart", fail)

    controller.autostart_action.trigger()

    assert messages == [theme.TEXT_AUTOSTART_FAILED]
    assert controller.autostart_action.isChecked() is False


def test_tray_click_brings_widget_back_but_other_clicks_do_not(controller):
    controller.start()
    controller.hide_widget()

    controller.tray.activated.emit(QSystemTrayIcon.ActivationReason.Context)
    assert not controller.overlay.isVisible()

    controller.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    assert controller.overlay.isVisible()


def test_configure_logging_writes_to_bounded_file_without_console(monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)

    configure_logging()
    [handler] = root.handlers
    try:
        logging.getLogger("dday_alarm").info("로그 확인")
        handler.flush()
        assert isinstance(handler, BoundedFileHandler)
        log_path = storage.data_dir() / LOG_FILE_NAME
        assert "로그 확인" in log_path.read_text(encoding="utf-8")
    finally:
        handler.close()


def write_log_lines(path: Path, count: int) -> None:
    handler = BoundedFileHandler(path, encoding="utf-8")
    line = "가" * 1000
    try:
        for _ in range(count):
            handler.emit(logging.makeLogRecord({"msg": line, "levelno": logging.INFO}))
    finally:
        handler.close()


def test_log_file_stays_bounded_and_keeps_one_previous_file(tmp_path):
    path = tmp_path / "app.log"
    # 한 줄이 약 3KB이므로 제한의 네 배 넘게 쓴다.
    write_log_lines(path, 4 * LOG_MAX_BYTES // 3000)

    assert path.stat().st_size <= LOG_MAX_BYTES + 3100
    previous = tmp_path / "app.log.1"
    assert previous.stat().st_size <= LOG_MAX_BYTES + 3100
    assert {item.name for item in tmp_path.iterdir()} == {"app.log", "app.log.1"}


def test_log_keeps_working_when_previous_file_cannot_be_replaced(tmp_path, monkeypatch):
    path = tmp_path / "app.log"

    def fail_replace(_src, _dst):
        raise PermissionError("다른 프로그램이 파일을 사용 중")

    monkeypatch.setattr(app_module.os, "replace", fail_replace)

    write_log_lines(path, 2 * LOG_MAX_BYTES // 3000)

    assert path.stat().st_size > LOG_MAX_BYTES


def test_uncaught_exception_is_written_to_log(caplog):
    try:
        raise RuntimeError("예상 못 한 오류")
    except RuntimeError as error:
        log_uncaught_exception(RuntimeError, error, error.__traceback__)

    assert "예상 못 한 오류" in caplog.text


def test_start_shows_widget_with_data(controller):
    controller.start()

    assert controller.overlay.isVisible()
    assert [row.name for row in controller.overlay._rows] == ["캡스톤"]


def test_toggle_hides_and_shows_widget_and_updates_menu_text(controller):
    controller.start()

    controller.toggle_widget_action.trigger()
    assert not controller.overlay.isVisible()
    assert controller.toggle_widget_action.text() == theme.TEXT_SHOW_WIDGET

    controller.toggle_widget_action.trigger()
    assert controller.overlay.isVisible()
    assert controller.toggle_widget_action.text() == theme.TEXT_HIDE_WIDGET


def test_second_launch_brings_hidden_widget_back(controller):
    controller.start()
    controller.hide_widget()

    controller.on_second_launch()

    assert controller.overlay.isVisible()
    assert controller.toggle_widget_action.text() == theme.TEXT_HIDE_WIDGET


def test_refresh_timer_is_coarse_so_os_can_batch_wakeups(controller):
    assert controller.refresh_timer.timerType() is Qt.TimerType.VeryCoarseTimer


def test_refresh_touches_tray_only_when_tooltip_changes(controller, monkeypatch):
    monkeypatch.setattr(app_module, "now_local", lambda: NOW)
    controller.refresh()
    calls = []
    monkeypatch.setattr(controller.tray, "setToolTip", calls.append)

    controller.refresh()
    assert calls == []

    monkeypatch.setattr(app_module, "now_local", lambda: NOW + timedelta(days=1))
    controller.refresh()
    assert len(calls) == 1


def test_quit_action_ends_event_loop(qapp, controller):
    QTimer.singleShot(0, controller.quit_action.trigger)
    # 종료되지 않으면 이 값으로 빠져나와 테스트가 멈추지 않게 한다.
    QTimer.singleShot(PROCESS_TIMEOUT_MS, lambda: qapp.exit(99))

    assert qapp.exec() == 0


def test_start_begins_sixty_second_refresh_and_sets_tooltip(controller):
    controller.start()

    assert controller.refresh_timer.isActive()
    assert controller.refresh_timer.interval() == REFRESH_INTERVAL_MS == 60_000
    assert "캡스톤" in controller.tray.toolTip()


def test_timer_tick_recalculates_with_current_time(controller, monkeypatch):
    controller.refresh()
    monkeypatch.setattr(app_module, "now_local", lambda: NOW + timedelta(days=1))

    controller.refresh_timer.timeout.emit()

    assert controller.tray.toolTip().endswith("캡스톤 D-1")


@pytest.fixture
def dialogs(monkeypatch):
    shown = []
    for kind in ("critical", "warning"):
        monkeypatch.setattr(
            QMessageBox,
            kind,
            lambda _parent, _title, text, kind=kind: shown.append((kind, text)),
        )
    return shown


def test_load_with_normal_file_shows_no_dialog(qapp, dialogs):
    storage.save(AppData(projects=[Project(name="가", color="#000000")]))

    data = load_data_or_notify()

    assert data is not None
    assert data.projects[0].name == "가"
    assert dialogs == []


def test_load_without_file_shows_no_dialog(qapp, dialogs):
    assert load_data_or_notify() == AppData()
    assert dialogs == []


def test_corrupt_file_warns_with_backup_path_and_continues_empty(qapp, dialogs):
    path = storage.data_path()
    path.parent.mkdir(parents=True)
    path.write_text("{ 깨짐", encoding="utf-8")

    data = load_data_or_notify()

    assert data == AppData()
    [(kind, text)] = dialogs
    assert kind == "warning"
    assert "data.corrupt-" in text


def test_read_failure_shows_error_and_stops_without_touching_file(qapp, dialogs, monkeypatch):
    storage.save(AppData())

    def fail_load():
        raise PermissionError("읽기 거부")

    monkeypatch.setattr(storage, "load", fail_load)

    assert load_data_or_notify() is None
    [(kind, text)] = dialogs
    assert kind == "critical"
    assert "읽기 거부" in text
    assert storage.data_path().exists()


@pytest.fixture
def launch():
    """실제 프로세스로 앱을 띄운다. 데이터 폴더는 autouse fixture가 임시 폴더로 격리한다."""
    processes: list[subprocess.Popen] = []

    def start() -> subprocess.Popen:
        process = subprocess.Popen(
            [sys.executable, "-m", "dday_alarm"],
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        processes.append(process)
        return process

    yield start
    for process in processes:
        process.kill()
        process.wait()


def wait_until_listening(qtbot) -> None:
    name = instance_server_name(storage.data_dir())

    def is_listening() -> bool:
        socket = QLocalSocket()
        socket.connectToServer(name)
        connected = socket.waitForConnected(100)
        socket.abort()
        return connected

    qtbot.waitUntil(is_listening, timeout=PROCESS_TIMEOUT_MS)


def test_second_process_exits_immediately_and_first_keeps_running(qtbot, launch):
    first = launch()
    wait_until_listening(qtbot)

    second = launch()

    assert second.wait(timeout=PROCESS_TIMEOUT_S) == 0
    assert first.poll() is None


def test_simultaneous_launches_leave_exactly_one_process(qtbot, launch):
    processes = [launch() for _ in range(4)]

    qtbot.waitUntil(
        lambda: sum(process.poll() is not None for process in processes) == 3,
        timeout=PROCESS_TIMEOUT_MS,
    )

    assert sorted(process.poll() for process in processes if process.poll() is not None) == [
        0,
        0,
        0,
    ]
    assert sum(process.poll() is None for process in processes) == 1


def test_app_starts_again_after_previous_process_died(qtbot, launch):
    first = launch()
    wait_until_listening(qtbot)
    first.kill()
    first.wait()

    restarted = launch()
    wait_until_listening(qtbot)

    assert restarted.poll() is None


@pytest.mark.parametrize("separate_data", [True, False])
def test_only_the_real_app_repairs_autostart(monkeypatch, tmp_path, separate_data):
    """측정이나 개발용으로 켠 앱이 사용자의 자동 실행을 바꾸면 안 된다."""
    calls = []
    fake = MagicMock()
    fake.repair_autostart.side_effect = lambda: calls.append("repair")
    if not separate_data:
        monkeypatch.delenv(storage.DATA_DIR_ENV)
        monkeypatch.setenv("APPDATA", str(tmp_path))
    for name in ("QApplication", "SingleInstance", "CommandServer", "apply_theme", "signal"):
        monkeypatch.setattr(app_module, name, MagicMock())
    monkeypatch.setattr(app_module, "configure_logging", lambda: None)
    monkeypatch.setattr(app_module, "load_data_or_notify", AppData)
    monkeypatch.setattr(app_module, "AppController", lambda _data: fake)

    app_module.run()

    assert calls == ([] if separate_data else ["repair"])
