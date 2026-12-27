import gc
import os
import uuid
import winreg

import pytest

from dday_alarm import winapi
from dday_alarm.models import Theme
from dday_alarm.ui import theme

# 테스트 중에 창이나 트레이 아이콘이 실제 화면에 나타나지 않게 한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# 자동 GC는 아무 스레드에서나 돈다. 작업 스레드에서 돌면 앞 테스트가 남긴 Qt 객체를 그 스레드에서
# 지우다가 프로세스가 죽는다(access violation). subprocess.run도 출력을 읽을 때 스레드를 만든다.
# 그래서 끄고 메인 스레드에서만 치운다. 앱은 스레드를 쓰지 않아 해당하지 않는다.
gc.disable()

TEST_REGISTRY_ROOT = r"Software\DdayAlarmTests"


@pytest.fixture(scope="module", autouse=True)
def collect_garbage_on_main_thread():
    yield
    gc.collect()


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
