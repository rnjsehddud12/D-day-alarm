import sys
import winreg
from pathlib import Path

import pytest

from dday_alarm import winapi


def read_registered_value() -> str:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, winapi.RUN_KEY) as key:
        value, value_type = winreg.QueryValueEx(key, winapi.AUTOSTART_VALUE)
    assert value_type == winreg.REG_SZ
    return value


REAL_IS_FULLSCREEN_ACTIVE = winapi.is_fullscreen_active


def test_real_fullscreen_query_returns_a_bool_without_raising():
    assert REAL_IS_FULLSCREEN_ACTIVE() in (True, False)


@pytest.mark.parametrize(
    ("result", "state", "expected"),
    [
        pytest.param(0, 1, False, id="not-present"),
        pytest.param(0, 2, True, id="busy-fullscreen-app"),
        pytest.param(0, 3, True, id="direct3d-fullscreen"),
        pytest.param(0, 4, True, id="presentation-mode"),
        pytest.param(0, 5, False, id="accepts-notifications"),
        pytest.param(0, 6, False, id="quiet-time"),
        pytest.param(0, 7, False, id="app-store-app"),
        pytest.param(-2147024809, 2, False, id="call-failed"),
    ],
)
def test_fullscreen_states(monkeypatch, result, state, expected):
    class FakeShell32:
        @staticmethod
        def SHQueryUserNotificationState(pointer):
            pointer._obj.value = state
            return result

    monkeypatch.setattr(winapi, "_shell32", lambda: FakeShell32)

    assert REAL_IS_FULLSCREEN_ACTIVE() is expected


def test_tests_never_use_the_real_run_key():
    assert "CurrentVersion" not in winapi.RUN_KEY


def test_disabled_by_default():
    assert winapi.is_autostart_enabled() is False


def test_enable_registers_command():
    winapi.set_autostart(True)

    assert winapi.is_autostart_enabled() is True
    assert read_registered_value() == winapi.autostart_command()


def test_enable_twice_keeps_single_value():
    winapi.set_autostart(True)
    winapi.set_autostart(True)

    assert winapi.is_autostart_enabled() is True


def test_disable_removes_value():
    winapi.set_autostart(True)

    winapi.set_autostart(False)

    assert winapi.is_autostart_enabled() is False


def test_disable_when_never_enabled_does_nothing():
    winapi.set_autostart(False)

    assert winapi.is_autostart_enabled() is False


def test_stale_command_from_moved_folder_counts_as_disabled():
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, winapi.RUN_KEY) as key:
        winreg.SetValueEx(key, winapi.AUTOSTART_VALUE, 0, winreg.REG_SZ, r'"C:\old\pythonw.exe"')

    assert winapi.is_autostart_enabled() is False


def test_command_uses_pythonw_so_no_console_window_appears():
    command = winapi.autostart_command()

    expected = Path(sys.executable).with_name("pythonw.exe")
    assert command == f'"{expected}" -m dday_alarm'


def test_command_quotes_path_with_spaces(monkeypatch, tmp_path):
    folder = tmp_path / "with space"
    folder.mkdir()
    (folder / "pythonw.exe").touch()
    monkeypatch.setattr(sys, "executable", str(folder / "python.exe"))

    assert winapi.autostart_command() == f'"{folder / "pythonw.exe"}" -m dday_alarm'


def test_command_falls_back_when_pythonw_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))

    assert winapi.autostart_command() == f'"{tmp_path / "python.exe"}" -m dday_alarm'


def test_packaged_app_registers_its_own_exe(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\DdayAlarm\DdayAlarm.exe")

    assert winapi.autostart_command() == r'"C:\Apps\DdayAlarm\DdayAlarm.exe"'


def register(command: str) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, winapi.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, winapi.AUTOSTART_VALUE, 0, winreg.REG_SZ, command)


def test_autostart_is_repaired_when_registered_program_is_gone(tmp_path):
    register(f'"{tmp_path / "옮기기 전" / "pythonw.exe"}" -m dday_alarm')

    assert winapi.repair_autostart() is True
    assert winapi.is_autostart_enabled()
    assert winapi.repair_autostart() is False


def test_autostart_repair_never_turns_it_on():
    assert winapi.repair_autostart() is False
    assert not winapi.is_autostart_enabled()


@pytest.mark.parametrize("quoted", [True, False])
def test_autostart_of_another_existing_or_unknown_command_is_left_alone(tmp_path, quoted):
    other = tmp_path / "DdayAlarm.exe"
    other.touch()
    command = f'"{other}"' if quoted else r"C:\gone\DdayAlarm.exe"
    register(command)

    assert winapi.repair_autostart() is False
    assert read_registered_value() == command
