"""Windows 전용 호출. 레지스트리와 ctypes 코드는 이 모듈에만 둔다."""

import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE = "DdayAlarm"


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    # python.exe로 등록하면 부팅할 때마다 콘솔 창이 뜬다.
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{interpreter}" -m dday_alarm'


def is_autostart_enabled() -> bool:
    """등록된 명령이 지금 실행 파일과 같을 때만 켜진 것으로 본다. 폴더를 옮기면 다시 켜야 한다."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE)
    except FileNotFoundError:
        return False
    return value == autostart_command()


def set_autostart(enabled: bool) -> None:
    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, AUTOSTART_VALUE, 0, winreg.REG_SZ, autostart_command())
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, AUTOSTART_VALUE)
    except FileNotFoundError:
        pass  # 이미 꺼져 있다.
