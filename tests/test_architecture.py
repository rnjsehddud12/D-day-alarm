import subprocess
import sys

import pytest


def modules_loaded_after_import(module: str) -> set[str]:
    # pytest와 pytest-qt가 이미 많은 모듈을 올려 두었으므로 새 프로세스에서 확인한다.
    code = f"import sys, {module}; print('\\n'.join(sys.modules))"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    return set(result.stdout.split())


@pytest.mark.parametrize("module", ["models", "storage", "logic", "commands", "ipc"])
def test_pure_modules_do_not_load_qt(module):
    assert "PySide6" not in modules_loaded_after_import(f"dday_alarm.{module}")


def test_app_stays_light_by_not_loading_heavy_modules_at_startup():
    # 항상 켜져 있는 앱이라 평소 쓰지 않는 모듈은 필요할 때 불러온다 (SPEC §10).
    loaded = modules_loaded_after_import("dday_alarm.app")

    heavy = {"webbrowser", "subprocess", "logging.handlers", "uuid", "hashlib", "urllib.parse"}
    assert loaded & heavy == set()


def test_app_uses_only_essential_qt_modules():
    loaded = modules_loaded_after_import("dday_alarm.app")

    qt_modules = {name for name in loaded if name.startswith("PySide6.Qt")}
    assert qt_modules == {
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtNetwork",
        "PySide6.QtWidgets",
    }
