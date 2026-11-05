import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QMessageBox

from dday_alarm import app as app_module
from dday_alarm import storage
from dday_alarm.app import (
    REFRESH_INTERVAL_MS,
    SingleInstance,
    TrayController,
    instance_lock_path,
    instance_server_name,
    load_data_or_notify,
    tray_tooltip,
)
from dday_alarm.models import AppData, Milestone, Project
from dday_alarm.ui import theme

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)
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
    tray_controller = TrayController(
        AppData(projects=[project_due_in("캡스톤", 2)]),
    )
    yield tray_controller
    tray_controller.refresh_timer.stop()
    tray_controller.tray.hide()


def test_menu_has_new_project_hide_and_quit(controller):
    texts = [action.text() for action in controller.menu.actions() if not action.isSeparator()]

    assert texts == [theme.TEXT_NEW_PROJECT, theme.TEXT_HIDE_WIDGET, theme.TEXT_QUIT]
    assert controller.tray.contextMenu() is controller.menu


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
