import webbrowser

import pytest

from dday_alarm import launcher
from dday_alarm.models import Resource, ResourceType


def folder(target) -> Resource:
    return Resource(type=ResourceType.FOLDER, target=str(target))


def file(target) -> Resource:
    return Resource(type=ResourceType.FILE, target=str(target))


def url(target: str) -> Resource:
    return Resource(type=ResourceType.URL, target=target)


@pytest.fixture
def opened(monkeypatch):
    """실제 창이 열리지 않도록 호출만 기록한다."""
    calls = []
    monkeypatch.setattr(launcher.os, "startfile", lambda path: calls.append(("start", path)))
    monkeypatch.setattr(webbrowser, "open", lambda link: calls.append(("web", link)) or True)
    return calls


def test_folder_and_file_open_with_startfile(opened, tmp_path):
    target = tmp_path / "문서.pdf"
    target.touch()

    assert launcher.open_resource(folder(tmp_path)) is True
    assert launcher.open_resource(file(target)) is True

    assert opened == [("start", str(tmp_path)), ("start", str(target))]


def test_url_opens_in_browser(opened):
    assert launcher.open_resource(url("https://example.com/a")) is True

    assert opened == [("web", "https://example.com/a")]


def test_url_without_scheme_from_edited_file_gets_https(opened):
    assert launcher.open_resource(url("example.com")) is True

    assert opened == [("web", "https://example.com")]


@pytest.mark.parametrize(
    "target",
    [
        "file:///C:/Windows/System32/calc.exe",
        "javascript:alert(1)",
        "ms-settings:privacy",
        "ftp://example.com",
        "",
        "두 단어",
    ],
)
def test_url_that_is_not_web_address_never_reaches_browser(opened, target):
    assert launcher.open_resource(url(target)) is False
    assert launcher.resource_exists(url(target)) is False
    assert opened == []


def test_missing_path_with_real_startfile_returns_false_without_raising(tmp_path):
    assert launcher.open_resource(file(tmp_path / "없는 파일.pdf")) is False


def test_startfile_failure_returns_false(monkeypatch, tmp_path):
    def fail(_path):
        raise OSError("연결된 프로그램 없음")

    monkeypatch.setattr(launcher.os, "startfile", fail)

    assert launcher.open_resource(folder(tmp_path)) is False


def test_browser_failure_returns_false(monkeypatch):
    def fail(_link):
        raise webbrowser.Error("브라우저 없음")

    monkeypatch.setattr(webbrowser, "open", fail)

    assert launcher.open_resource(url("https://example.com")) is False


def test_browser_reporting_failure_returns_false(monkeypatch):
    monkeypatch.setattr(webbrowser, "open", lambda _link: False)

    assert launcher.open_resource(url("https://example.com")) is False


def test_foreground_is_allowed_before_opening(monkeypatch, tmp_path):
    order = []
    monkeypatch.setattr(launcher.winapi, "allow_foreground", lambda: order.append("allow"))
    monkeypatch.setattr(launcher.os, "startfile", lambda _path: order.append("start"))

    launcher.open_resource(folder(tmp_path))

    assert order == ["allow", "start"]


def test_resource_exists_checks_type_as_well_as_path(tmp_path):
    existing_file = tmp_path / "a.txt"
    existing_file.touch()

    assert launcher.resource_exists(folder(tmp_path)) is True
    assert launcher.resource_exists(file(existing_file)) is True
    assert launcher.resource_exists(folder(existing_file)) is False
    assert launcher.resource_exists(file(tmp_path)) is False
    assert launcher.resource_exists(folder(tmp_path / "없음")) is False
    assert launcher.resource_exists(file(tmp_path / "없음.txt")) is False


def test_web_address_exists_without_network_call():
    assert launcher.resource_exists(url("https://example.invalid")) is True
