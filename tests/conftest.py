import os
import uuid
import winreg

import pytest

from dday_alarm import winapi
from dday_alarm.models import Theme
from dday_alarm.ui import theme

# 테스트 중에 창이나 트레이 아이콘이 실제 화면에 나타나지 않게 한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TEST_REGISTRY_ROOT = r"Software\DdayAlarmTests"


@pytest.fixture(autouse=True)
def not_fullscreen(monkeypatch):
    """테스트를 돌리는 동안 사용자가 영상을 전체화면으로 봐도 결과가 달라지지 않게 한다."""
    monkeypatch.setattr(winapi, "is_fullscreen_active", lambda: False)


@pytest.fixture(autouse=True)
def dark_theme():
    """테마는 프로세스에 하나뿐이라 테스트가 바꾼 것이 다음 테스트에 남지 않게 한다."""
    theme.set_theme(Theme.DARK)
    yield
    theme.set_theme(Theme.DARK)


@pytest.fixture(autouse=True)
def isolated_autostart_key(monkeypatch):
    """모든 테스트가 임시 레지스트리 키만 쓰게 해서 실제 시작 프로그램 목록을 건드리지 않는다."""
    key = rf"{TEST_REGISTRY_ROOT}\{uuid.uuid4().hex}"
    monkeypatch.setattr(winapi, "RUN_KEY", key)
    yield key
    for path in (key, TEST_REGISTRY_ROOT):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass  # 만들어진 적이 없거나 아직 다른 키가 남아 있다.


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """모든 테스트가 임시 폴더만 쓰게 해서 사용자 실제 데이터를 건드리지 않는다."""
    directory = tmp_path / "data"
    monkeypatch.setenv("DDAY_ALARM_DATA_DIR", str(directory))
    return directory
