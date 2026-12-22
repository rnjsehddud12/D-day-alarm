"""Windows 전용 호출. 레지스트리와 ctypes 코드는 이 모듈에만 둔다."""

import ctypes
import os
import sys
import winreg
from ctypes import wintypes
from functools import cache
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE = "DdayAlarm"
ASFW_ANY = 0xFFFFFFFF
PIPE_ROOT = "\\\\.\\pipe\\"
# SHQueryUserNotificationState 결과: 전체화면 앱, Direct3D 전체화면, 프레젠테이션 모드
QUNS_FULLSCREEN_STATES = (2, 3, 4)


@cache
def _shell32() -> ctypes.WinDLL:
    # 2초마다 호출하므로 매번 만들지 않는다.
    return ctypes.WinDLL("shell32")


def is_fullscreen_active() -> bool:
    """화면을 읽지 않고 OS가 알려주는 상태값으로만 판단한다."""
    state = ctypes.c_int()
    result = _shell32().SHQueryUserNotificationState(ctypes.byref(state))
    return result == 0 and state.value in QUNS_FULLSCREEN_STATES


def pipe_names() -> set[str]:
    """열려 있는 파이프 이름. 연결하지 않고 앱이 켜져 있는지 알 수 있다."""
    return set(os.listdir(PIPE_ROOT))


def allow_foreground() -> None:
    """위젯은 포커스를 받지 않으므로, 이걸 부르지 않으면 연 창이 다른 창 뒤에 뜰 수 있다."""
    user32 = ctypes.WinDLL("user32")
    user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    user32.AllowSetForegroundWindow(ASFW_ANY)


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
