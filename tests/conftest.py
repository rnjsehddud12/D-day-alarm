import pytest


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """모든 테스트가 임시 폴더만 쓰게 해서 사용자 실제 데이터를 건드리지 않는다."""
    directory = tmp_path / "data"
    monkeypatch.setenv("DDAY_ALARM_DATA_DIR", str(directory))
    return directory
