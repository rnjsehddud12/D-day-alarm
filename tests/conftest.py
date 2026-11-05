import os

import pytest

# 테스트 중에 창이나 트레이 아이콘이 실제 화면에 나타나지 않게 한다.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """모든 테스트가 임시 폴더만 쓰게 해서 사용자 실제 데이터를 건드리지 않는다."""
    directory = tmp_path / "data"
    monkeypatch.setenv("DDAY_ALARM_DATA_DIR", str(directory))
    return directory
