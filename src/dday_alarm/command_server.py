"""켜져 있는 앱이 Claude의 명령을 받는 창구 (SPEC §8). 타이머나 스레드를 쓰지 않는다."""

import json
import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from dday_alarm.ipc import MAX_MESSAGE_BYTES, encode

logger = logging.getLogger(__name__)


class CommandServer(QObject):
    def __init__(
        self,
        name: str,
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._name = name
        self._handler = handler
        self._server = QLocalServer(self)
        # 같은 PC의 다른 사용자 계정은 연결할 수 없다.
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_new_connection)

    def start(self) -> bool:
        if self._server.listen(self._name):
            return True
        logger.warning("명령 서버 시작 실패: %s", self._server.errorString())
        return False

    def close(self) -> None:
        self._server.close()

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.disconnected.connect(socket.deleteLater)
            # 소켓을 붙잡는 람다를 연결하면 Qt가 소켓을 지우는 도중에 그 참조가 풀리면서
            # 프로세스가 죽는다(pure virtual call). 그래서 sender()로 찾는다.
            socket.readyRead.connect(self._on_ready_read)
            if socket.canReadLine():
                self._answer(socket)

    def _on_ready_read(self) -> None:
        self._answer(self.sender())

    def _answer(self, socket: QLocalSocket) -> None:
        if not socket.canReadLine():
            if socket.bytesAvailable() > MAX_MESSAGE_BYTES:
                socket.abort()
            return
        line = bytes(socket.readLine().data())
        # 연결은 받는 쪽이 응답을 다 읽고 끊는다. 여기서 끊으면 읽지 않은 응답이 사라진다.
        socket.write(encode(self._respond(line)))
        socket.flush()

    def _respond(self, line: bytes) -> dict[str, Any]:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("요청이 객체가 아님")
        except ValueError as error:
            return {"error": f"잘못된 요청입니다: {error}"}
        try:
            return self._handler(request)
        except Exception:
            # 명령 하나 때문에 앱이 멈추거나 상대가 응답을 끝없이 기다리면 안 된다.
            logger.exception("명령을 처리하지 못했습니다")
            return {"error": "앱에서 명령을 처리하다 오류가 났습니다. 로그를 확인해 주세요."}
