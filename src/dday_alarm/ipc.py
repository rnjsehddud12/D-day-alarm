"""켜져 있는 앱을 찾고 명령을 보낸다 (SPEC §8). Qt를 import하지 않는다.

같은 PC의 이름 있는 파이프만 쓴다.
요청과 응답은 줄바꿈으로 끝나는 JSON 한 줄이다.
"""

import json
import threading
import time
import zlib
from pathlib import Path
from typing import Any

from dday_alarm import winapi

MAX_MESSAGE_BYTES = 1024 * 1024
RESPONSE_TIMEOUT_S = 20.0
CONNECT_ATTEMPTS = 20
CONNECT_RETRY_S = 0.1


class IpcError(Exception):
    """앱과 통신하지 못했다. 메시지는 사용자에게 그대로 보인다."""


def instance_server_name(directory: Path) -> str:
    """데이터 폴더마다 인스턴스를 하나씩 둔다. 개발용 폴더로 띄운 앱은 실제 앱과 함께 돌 수 있다."""
    checksum = zlib.crc32(str(directory.resolve()).encode("utf-8"))
    return f"dday-alarm-{checksum:08x}"


def command_server_name(directory: Path) -> str:
    return f"{instance_server_name(directory)}-commands"


def encode(message: dict[str, Any]) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"


def is_app_running(directory: Path) -> bool:
    return instance_server_name(directory) in winapi.pipe_names()


def send_to_app(directory: Path, request: dict[str, Any]) -> dict[str, Any] | None:
    """앱에 요청을 보내고 응답을 받는다. 앱이 꺼져 있으면 None."""
    pipes = winapi.pipe_names()
    if command_server_name(directory) not in pipes:
        if instance_server_name(directory) in pipes:
            # 예전 버전이 켜져 있는데 파일을 직접 고치면 그 앱이 다시 덮어쓴다.
            raise IpcError(
                "켜져 있는 D-day Alarm이 Claude 연결을 지원하지 않는 버전입니다. "
                "트레이 메뉴에서 종료하고 다시 실행해 주세요."
            )
        return None
    message = encode(request)
    if len(message) > MAX_MESSAGE_BYTES:
        raise IpcError("요청이 너무 큽니다")

    outcome: dict[str, Any] = {}

    def exchange() -> None:
        try:
            outcome["line"] = _exchange(command_server_name(directory), message)
        except OSError as error:
            outcome["error"] = error

    # 파이프 읽기에는 시간 제한이 없으므로 따로 기다린다.
    thread = threading.Thread(target=exchange, daemon=True)
    thread.start()
    thread.join(RESPONSE_TIMEOUT_S)
    if thread.is_alive():
        raise IpcError("앱이 응답하지 않습니다. 반영됐을 수 있으니 list_projects로 확인해 주세요.")
    if "error" in outcome:
        raise IpcError(f"앱과 통신하지 못했습니다: {outcome['error']}")
    try:
        response = json.loads(outcome["line"])
    except ValueError:
        raise IpcError(
            "앱의 응답이 끊겼습니다. 반영됐을 수 있으니 list_projects로 확인해 주세요."
        ) from None
    return response


def _exchange(name: str, message: bytes) -> bytes:
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            pipe = open(winapi.PIPE_ROOT + name, "r+b", buffering=0)  # noqa: SIM115
            break
        except OSError:
            # 다른 요청을 받는 중이면 잠깐 연결할 수 없다. 아직 보내지 않았으므로 다시 해도 된다.
            if attempt == CONNECT_ATTEMPTS - 1:
                raise
            time.sleep(CONNECT_RETRY_S)
    with pipe:
        view = memoryview(message)
        while view:
            view = view[pipe.write(view) :]
        received = bytearray()
        while not received.endswith(b"\n"):
            chunk = pipe.read(65536)
            if not chunk:
                break
            received += chunk
        return bytes(received)
