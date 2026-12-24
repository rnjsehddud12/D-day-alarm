"""MCP 규약, 켜진 앱과의 통신, 앱이 꺼졌을 때의 파일 수정."""

import gc
import io
import json
import subprocess
import sys
import threading

import pytest
from PySide6.QtCore import QTimer

from dday_alarm import ipc, mcp_server, storage
from dday_alarm.app import AppController, SingleInstance
from dday_alarm.command_server import CommandServer
from dday_alarm.commands import CommandError
from dday_alarm.models import AppData, Project, Settings
from dday_alarm.ui import theme

PROCESS_TIMEOUT_S = 30


@pytest.fixture(autouse=True)
def no_gc_in_worker_threads():
    """앞선 테스트가 남긴 Qt 객체를 작업 스레드의 GC가 지우면 프로세스가 죽는다.

    subprocess도 출력을 읽을 때 스레드를 만든다. 앱은 스레드를 쓰지 않아 해당하지 않는다.
    """
    gc.collect()
    gc.disable()
    yield
    gc.enable()


def quiet_data(*names: str) -> AppData:
    return AppData(
        settings=Settings(default_notify_offsets_hours=[]),
        projects=[Project(name=name, color="#4F7CFF") for name in names],
    )


def request(method: str, params=None, request_id=1) -> dict:
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    return message if params is None else {**message, "params": params}


def exchange(*messages) -> list[dict]:
    lines = [m if isinstance(m, bytes) else ipc.encode(m) for m in messages]
    target = io.BytesIO()
    mcp_server.serve(io.BytesIO(b"".join(lines)), target)
    return [json.loads(line) for line in target.getvalue().splitlines()]


# --- 규약


def test_initialize_and_list_tools():
    first, second = exchange(
        request("initialize", {"protocolVersion": "2025-06-18"}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request("tools/list", request_id="b"),
    )

    assert first["result"]["protocolVersion"] == "2025-06-18"
    assert second["id"] == "b"
    tools = {tool["name"]: tool for tool in second["result"]["tools"]}
    assert tools["list_projects"]["annotations"]["readOnlyHint"] is True
    assert tools["delete_project"]["annotations"]["destructiveHint"] is True
    assert tools["add_project"]["inputSchema"]["required"] == ["name"]


def test_unknown_version_gets_latest_supported():
    (response,) = exchange(request("initialize", {"protocolVersion": "1999-01-01"}))

    assert response["result"]["protocolVersion"] == mcp_server.PROTOCOL_VERSIONS[0]


def test_bad_messages_get_errors_and_do_not_stop_server():
    responses = exchange(b"{\n", b"[]\n", b"\n", request("없음"), request("ping"))

    assert [r["error"]["code"] for r in responses[:3]] == [-32700, -32600, -32601]
    assert responses[3]["result"] == {}


def test_tool_failure_is_reported_as_tool_error():
    (response,) = exchange(request("tools/call", {"name": "없음"}))

    assert response["result"]["isError"] is True


def test_real_process_speaks_utf8_over_pipes():
    messages = [
        request("initialize", {"protocolVersion": "2025-06-18"}),
        request("tools/call", {"name": "add_project", "arguments": {"name": "한글 일정"}}),
    ]
    result = subprocess.run(
        [sys.executable, "-m", "dday_alarm.mcp_server"],
        input=b"".join(ipc.encode(m) for m in messages),
        capture_output=True,
        timeout=PROCESS_TIMEOUT_S,
        check=True,
    )

    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert responses[1]["result"]["isError"] is False
    assert [p.name for p in storage.load().data.projects] == ["한글 일정"]


def test_mcp_server_does_not_load_qt():
    code = "import sys, dday_alarm.mcp_server; print('PySide6' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    assert result.stdout.strip() == "False"


# --- 연결할 경로


def test_resource_type_is_detected(tmp_path):
    file = tmp_path / "a.txt"
    file.write_text("x", encoding="utf-8")

    def kind(target: str) -> str:
        return mcp_server.resolve_resource({"target": target})["type"]

    assert kind(str(tmp_path)) == "folder"
    assert kind(f'"{file}"') == "file"
    assert kind("https://example.com/a") == "url"
    assert kind("example.com") == "url"


def test_missing_relative_or_mismatched_path_is_rejected(tmp_path):
    for raw in (
        {"target": str(tmp_path / "없음")},
        {"target": "문서\\과제"},
        {"target": str(tmp_path), "type": "file"},
    ):
        with pytest.raises(CommandError):
            mcp_server.resolve_resource(raw)


# --- 앱이 꺼져 있을 때


def test_file_is_edited_when_app_is_off():
    storage.save(quiet_data("가"))
    project_id = storage.load().data.projects[0].id

    mcp_server.call_tool("delete_project", {"project_id": project_id, "name": "가"})

    assert storage.load().data.projects == []
    (backup,) = storage.backup_dir().glob("before-claude-*.json")
    assert [p.name for p in storage.read_export(backup).projects] == ["가"]


def test_reading_does_not_write_file():
    mcp_server.call_tool("list_projects", {})

    assert not storage.data_path().exists()


def test_corrupt_file_is_left_for_the_app():
    storage.data_dir().mkdir(parents=True)
    storage.data_path().write_text("{", encoding="utf-8")

    (response,) = exchange(
        request("tools/call", {"name": "add_project", "arguments": {"name": "가"}})
    )

    assert response["result"]["isError"] is True
    assert storage.data_path().read_text(encoding="utf-8") == "{"


def test_old_running_app_is_not_overwritten(qapp):
    instance = SingleInstance(ipc.instance_server_name(storage.data_dir()))
    assert instance.acquire()

    with pytest.raises(ipc.IpcError):
        mcp_server.call_tool("add_project", {"name": "가"})

    assert not storage.data_path().exists()
    instance._server.close()


# --- 앱이 켜져 있을 때


@pytest.fixture
def controller(qapp):
    controller = AppController(quiet_data("지금"))
    controller.start()
    yield controller
    controller.refresh_timer.stop()
    controller.fullscreen_timer.stop()
    controller.tray.hide()
    controller.shell.collapse()
    controller.overlay.deleteLater()


@pytest.fixture
def server(controller):
    server = CommandServer(ipc.command_server_name(storage.data_dir()), controller.run_command)
    assert server.start()
    yield server
    server.close()


def call_from_thread(qtbot, name: str, arguments: dict):
    """앱의 이벤트 루프를 돌리면서 다른 스레드에서 부른다. 실제로는 다른 프로세스다."""
    outcome = []

    def call() -> None:
        try:
            outcome.append(mcp_server.call_tool(name, arguments))
        except (CommandError, ipc.IpcError) as error:
            outcome.append(error)

    thread = threading.Thread(target=call)
    thread.start()
    qtbot.waitUntil(lambda: bool(outcome), timeout=PROCESS_TIMEOUT_S * 1000)
    thread.join()
    return outcome[0]


def test_running_app_applies_saves_and_redraws(qtbot, controller, server):
    big_memo = "긴 메모 " * 20_000  # 파이프 버퍼보다 커서 나뉘어 도착한다.

    result = call_from_thread(qtbot, "add_project", {"name": "새 일정", "memo": big_memo})

    assert result["project"]["memo"] == big_memo
    assert [p.name for p in controller._data.projects] == ["지금", "새 일정"]
    assert [p.name for p in storage.load().data.projects] == ["지금", "새 일정"]


def test_two_requests_in_a_row(qtbot, controller, server):
    for name in ("하나", "둘"):
        call_from_thread(qtbot, "add_project", {"name": name})

    assert len(controller._data.projects) == 3


def test_deleting_open_and_selected_project_is_safe(qtbot, controller, server):
    project = controller._data.projects[0]
    controller.set_selected(project.id, True)
    controller.open_detail(project.id)

    call_from_thread(qtbot, "delete_project", {"project_id": project.id, "name": "지금"})

    assert controller._data.projects == []
    assert controller._selected == set()
    assert controller.shell.panel is None
    assert len(list(storage.backup_dir().glob("before-claude-*.json"))) == 1


def test_error_reaches_claude(qtbot, controller, server):
    result = call_from_thread(qtbot, "delete_project", {"project_id": "없음", "name": "가"})

    assert isinstance(result, CommandError)


def test_save_failure_is_reported(controller, monkeypatch):
    monkeypatch.setattr(controller.tray, "showMessage", lambda *_args: None)

    def fail(_data):
        raise PermissionError("거부")

    monkeypatch.setattr(storage, "save", fail)
    response = controller.run_command({"command": "add_project", "arguments": {"name": "가"}})

    assert response == {"error": theme.TEXT_SAVE_FAILED}


def test_changes_wait_while_project_dialog_is_open(controller):
    responses = []

    def step() -> None:
        for command, arguments in (("add_project", {"name": "가"}), ("list_projects", {})):
            responses.append(controller.run_command({"command": command, "arguments": arguments}))
        controller._project_dialog.reject()

    QTimer.singleShot(0, step)
    controller.open_new_project()

    assert responses[0] == {"error": theme.TEXT_CLAUDE_BUSY}
    assert "result" in responses[1]
    assert len(controller._data.projects) == 1


def test_bad_request_and_crash_get_a_response(qapp):
    def crash(_request):
        raise RuntimeError("오류")

    server = CommandServer("dday-alarm-test-unused", crash)

    assert "error" in server._respond(b"{\n")
    assert "error" in server._respond(b"[]\n")
    assert "error" in server._respond(b"{}\n")
