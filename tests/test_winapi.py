import sys
import winreg
from pathlib import Path

from dday_alarm import winapi


def read_registered_value() -> str:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, winapi.RUN_KEY) as key:
        value, value_type = winreg.QueryValueEx(key, winapi.AUTOSTART_VALUE)
    assert value_type == winreg.REG_SZ
    return value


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
