"""앱 골격: QApplication, 단일 인스턴스, 위젯과 트레이 아이콘, 갱신 타이머."""

import hashlib
import logging
import signal
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from dday_alarm import __version__, storage
from dday_alarm.logic import dday_info, sorted_active_projects
from dday_alarm.models import AppData, now_local
from dday_alarm.ui import theme
from dday_alarm.ui.overlay import OverlayWidget, overlay_rows

logger = logging.getLogger("dday_alarm")

REFRESH_INTERVAL_MS = 60_000
INSTANCE_LOCK_TIMEOUT_MS = 5_000
INSTANCE_CONNECT_TIMEOUT_MS = 1_000
TRAY_ICON_SIZE = 64


def instance_server_name(directory: Path) -> str:
    """데이터 폴더마다 인스턴스를 하나씩 둔다. 개발용 폴더로 띄운 앱은 실제 앱과 함께 돌 수 있다."""
    digest = hashlib.sha256(str(directory.resolve()).encode("utf-8")).hexdigest()[:16]
    return f"dday-alarm-{digest}"


def instance_lock_path(name: str) -> str:
    return str(Path(QDir.tempPath()) / f"{name}.lock")


class SingleInstance(QObject):
    activated = Signal()  # 두 번째 실행이 기존 인스턴스를 불렀을 때

    def __init__(self, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def acquire(self) -> bool:
        """이 프로세스가 첫 인스턴스가 되면 True. 이미 실행 중이면 그쪽을 부르고 False."""
        # Windows의 QLocalServer.listen은 같은 이름이어도 성공하므로 실패로 중복을 알 수 없다.
        # 확인과 listen 사이를 잠가서 동시에 실행해도 하나만 살아남게 한다.
        lock = QLockFile(instance_lock_path(self._name))
        locked = lock.tryLock(INSTANCE_LOCK_TIMEOUT_MS)
        if not locked:
            logger.warning("단일 인스턴스 잠금을 얻지 못했습니다: %s", lock.error())
        try:
            if self._call_running_instance():
                return False
            if not self._server.listen(self._name):
                logger.warning("단일 인스턴스 서버 시작 실패: %s", self._server.errorString())
            return True
        finally:
            if locked:
                lock.unlock()

    def _call_running_instance(self) -> bool:
        socket = QLocalSocket(self)
        socket.connectToServer(self._name)
        connected = socket.waitForConnected(INSTANCE_CONNECT_TIMEOUT_MS)
        if connected:
            socket.disconnectFromServer()
        socket.deleteLater()
        return connected

    def _on_new_connection(self) -> None:
        # 연결 자체가 신호다. 주고받을 내용은 없다.
        while self._server.hasPendingConnections():
            self._server.nextPendingConnection().deleteLater()
        self.activated.emit()


def tray_tooltip(data: AppData, now: datetime) -> str:
    projects = sorted_active_projects(data.projects)
    if not projects:
        return f"{theme.APP_NAME}\n{theme.TEXT_NO_PROJECTS}"
    top = projects[0]
    return f"{theme.APP_NAME}\n{top.name} {dday_info(top, now).label}"


def create_tray_icon() -> QIcon:
    pixmap = QPixmap(TRAY_ICON_SIZE, TRAY_ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.TRAY_ICON_COLOR))
    painter.drawRoundedRect(pixmap.rect(), 14, 14)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(44)
    painter.setFont(font)
    painter.setPen(QColor(theme.TRAY_ICON_TEXT_COLOR))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "D")
    painter.end()
    return QIcon(pixmap)


class AppController(QObject):
    """위젯과 트레이 아이콘, 주기적 갱신을 묶는다."""

    def __init__(self, data: AppData, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self.overlay = OverlayWidget(data.settings.opacity)

        # 연결할 화면이 생기기 전까지 비활성으로 둔다 (ROADMAP v0.1 6번).
        self.new_project_action = QAction(theme.TEXT_NEW_PROJECT, self, enabled=False)
        self.toggle_widget_action = QAction(theme.TEXT_HIDE_WIDGET, self)
        self.toggle_widget_action.triggered.connect(self.toggle_widget)
        self.quit_action = QAction(theme.TEXT_QUIT, self)
        self.quit_action.triggered.connect(QApplication.quit)

        # setContextMenu는 소유권을 가져가지 않으므로 참조를 유지한다.
        self.menu = QMenu()
        self.menu.addAction(self.new_project_action)
        self.menu.addAction(self.toggle_widget_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)

        self.tray = QSystemTrayIcon(create_tray_icon(), self)
        self.tray.setContextMenu(self.menu)
        # 종료 뒤 작업 표시줄에 유령 아이콘이 남지 않게 한다.
        QApplication.instance().aboutToQuit.connect(self.tray.hide)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(REFRESH_INTERVAL_MS)
        # 분 단위 표시에 정밀한 타이머는 필요 없다. OS가 다른 작업과 묶어서 깨우게 둔다.
        self.refresh_timer.setTimerType(Qt.TimerType.VeryCoarseTimer)
        self.refresh_timer.timeout.connect(self.refresh)

    def start(self) -> None:
        self.refresh()
        self.tray.show()
        self.show_widget()
        self.refresh_timer.start()

    def refresh(self) -> None:
        now = now_local()
        self.overlay.set_content(*overlay_rows(self._data, now))
        tooltip = tray_tooltip(self._data, now)
        if tooltip != self.tray.toolTip():
            self.tray.setToolTip(tooltip)

    def show_widget(self) -> None:
        self.overlay.show()
        self.overlay.raise_()
        self.toggle_widget_action.setText(theme.TEXT_HIDE_WIDGET)

    def hide_widget(self) -> None:
        self.overlay.hide()
        self.toggle_widget_action.setText(theme.TEXT_SHOW_WIDGET)

    def toggle_widget(self) -> None:
        if self.overlay.isVisible():
            self.hide_widget()
        else:
            self.show_widget()

    def on_second_launch(self) -> None:
        self.show_widget()


def load_data_or_notify() -> AppData | None:
    """데이터를 읽고 문제가 있으면 사용자에게 알린다. 계속 실행할 수 없으면 None."""
    try:
        result = storage.load()
    except OSError as error:
        logger.exception("data.json을 읽지 못했습니다")
        QMessageBox.critical(
            None,
            theme.APP_NAME,
            theme.TEXT_UNREADABLE_DATA.format(path=storage.data_path(), error=error),
        )
        return None
    if result.corrupt_backup is not None:
        QMessageBox.warning(
            None, theme.APP_NAME, theme.TEXT_CORRUPT_DATA.format(path=result.corrupt_backup)
        )
    return result.data


def run() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # Qt 이벤트 루프 안에서는 파이썬 시그널 처리기가 돌지 않아 Ctrl+C가 먹지 않는다.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = QApplication(sys.argv)
    app.setApplicationName(theme.APP_NAME)
    # 트레이 앱이므로 안내창을 닫아도 종료되면 안 된다.
    app.setQuitOnLastWindowClosed(False)

    instance = SingleInstance(instance_server_name(storage.data_dir()))
    if not instance.acquire():
        logger.info("이미 실행 중이므로 종료합니다")
        return 0

    data = load_data_or_notify()
    if data is None:
        return 1

    logger.info("D-day Alarm %s 시작 (데이터: %s)", __version__, storage.data_dir())
    controller = AppController(data)
    instance.activated.connect(controller.on_second_launch)
    controller.start()
    return app.exec()
