"""가장자리 숨김 표시 방식 (SPEC §5.6): 얇은 띠 → 마우스를 대면 빼꼼 → 클릭하면 펼침."""

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)

from dday_alarm.ui import theme
from dday_alarm.ui.dday import dday_width, paint_dday
from dday_alarm.ui.overlay import (
    CORNER_RADIUS,
    DOT_SIZE,
    DRAG_THRESHOLD,
    GAP,
    MORE_HEIGHT,
    PADDING,
    ROW_HEIGHT,
    SCREEN_MARGIN,
    OverlayRow,
    OverlayWidget,
)
from dday_alarm.ui.style import qcolor

ZONE_WIDTH = 14
SLIVER_WIDTH = 4
PEEK_WIDTH = 116
PEEK_DELAY_MS = 120
# 완전히 투명한 픽셀은 마우스 이벤트를 통과시키므로 감지 구역에 최소한의 알파를 둔다.
ZONE_ALPHA = 1


def short_label(label: str) -> str:
    """탭은 폭이 좁으므로 D-day만 남긴다: D-DAY 23:59 → D-DAY, D+3 지남 → D+3."""
    return label.split(" ")[0] if label.startswith("D") else label


class EdgeWidget(OverlayWidget):
    """접힌 위젯의 창 속성과 데이터 표시를 물려받고 모양과 위치만 다르게 한다."""

    expands_on_hover = False
    flush_right = True
    peek_changed = Signal(bool)

    def __init__(
        self, opacity: float = 0.92, always_on_top: bool = True, collapse_delay_ms: int = 500
    ) -> None:
        self._peeking = False
        super().__init__(opacity, always_on_top)
        self.peek_timer = QTimer(self, singleShot=True, interval=PEEK_DELAY_MS)
        self.peek_timer.timeout.connect(lambda: self.set_peeking(True))
        self.hide_timer = QTimer(self, singleShot=True, interval=collapse_delay_ms)
        self.hide_timer.timeout.connect(lambda: self.set_peeking(False))

    def is_peeking(self) -> bool:
        return self._peeking

    def set_peeking(self, peeking: bool) -> None:
        if peeking == self._peeking:
            return
        self._peeking = peeking
        self._apply_size()
        self.update()
        self.peek_changed.emit(peeking)

    def _apply_size(self) -> None:
        self.setFixedSize(PEEK_WIDTH if self._peeking else ZONE_WIDTH, self._content_height())
        self.place()

    def place(self) -> None:
        """항상 주 모니터의 오른쪽 가장자리에 붙는다. 드래그로는 세로 위치만 바뀐다."""
        if self._dragging:
            return
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        y = area.top() + SCREEN_MARGIN
        if self._custom_position is not None:
            y = self._custom_position.y()
        y = max(area.top(), min(y, area.bottom() + 1 - self.height()))
        self.move(area.right() + 1 - self.width(), y)

    def enterEvent(self, _event: QEvent) -> None:
        self.hide_timer.stop()
        self.peek_timer.start()

    def leaveEvent(self, _event: QEvent) -> None:
        self.peek_timer.stop()
        if self._peeking:
            self.hide_timer.start()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        # 띠는 너무 좁아서 놓을 행을 고를 수 없으므로 탭을 연다.
        self.hide_timer.stop()
        self.set_peeking(True)
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        super().dragLeaveEvent(event)
        self.hide_timer.start()

    def showEvent(self, event: QEvent) -> None:
        # 패널을 닫고 돌아오면 다시 띠로 시작한다.
        self.peek_timer.stop()
        self.hide_timer.stop()
        self.set_peeking(False)
        super().showEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start_global is None:
            return
        delta = event.globalPosition().toPoint().y() - self._drag_start_global.y()
        if not self._dragging and abs(delta) < DRAG_THRESHOLD:
            return
        self._dragging = True
        self.move(self.x(), self._drag_start_position.y() + delta)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        self._drag_start_global = None
        self._pressed_row = None
        pressed_empty, self._pressed_empty = self._pressed_empty, False
        if self._dragging:
            self._dragging = False
            self.set_custom_position(QPoint(0, self.y()))
            self.moved.emit(QPoint(0, self.y()))
        elif self.rect().contains(event.position().toPoint()):
            if pressed_empty and not self._rows:
                self.new_project_requested.emit()
            elif self._rows:
                self.expand_requested.emit()

    def _sync_empty_cursor(self) -> None:
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _sliver_color(self) -> QColor:
        if not self._rows:
            return qcolor("u_relaxed")
        return qcolor(theme.URGENCY_TOKENS[self._rows[0].urgency])

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._peeking:
            self._paint_tab(painter)
        else:
            self._paint_sliver(painter)

    def _paint_sliver(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, ZONE_ALPHA))
        painter.drawRect(self.rect())
        painter.setBrush(self._sliver_color())
        strip = QRectF(self.width() - SLIVER_WIDTH, 0, SLIVER_WIDTH + SLIVER_WIDTH, self.height())
        painter.drawRoundedRect(strip, SLIVER_WIDTH, SLIVER_WIDTH)

    def _paint_tab(self, painter: QPainter) -> None:
        painter.setPen(qcolor("frame_border"))
        painter.setBrush(self._background)
        # 오른쪽은 화면 가장자리에 붙으므로 둥글게 하지 않는다.
        card = QRectF(self.rect()).adjusted(0.5, 0.5, CORNER_RADIUS, -0.5)
        painter.drawRoundedRect(card, CORNER_RADIUS, CORNER_RADIUS)
        if not self._rows:
            painter.setFont(self._title_font)
            painter.setPen(qcolor("u_relaxed"))
            painter.drawText(
                QRectF(0, PADDING, self.width(), ROW_HEIGHT),
                Qt.AlignmentFlag.AlignCenter,
                theme.TEXT_NOTHING_TO_DO,
            )
            return
        y = PADDING
        for index, row in self._shown_rows():
            if index == self._drop_row:
                self._paint_drop_highlight(painter, y)
            self._paint_tab_row(painter, row, y)
            y += ROW_HEIGHT
        self._paint_scrollbar(painter)
        if self._more_count:
            painter.setFont(self._more_font)
            painter.setPen(qcolor("faint"))
            painter.drawText(
                QRectF(PADDING + 4 + DOT_SIZE + GAP, y, self.width(), MORE_HEIGHT),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                theme.TEXT_MORE_PROJECTS.format(count=self._more_count),
            )

    def _paint_tab_row(self, painter: QPainter, row: OverlayRow, y: int) -> None:
        center_y = y + ROW_HEIGHT / 2
        left = PADDING + 4
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(row.color))
        painter.drawEllipse(QRectF(left, center_y - DOT_SIZE / 2, DOT_SIZE, DOT_SIZE))
        label = short_label(row.label)
        right = left + DOT_SIZE + GAP + dday_width(label)
        paint_dday(painter, right, center_y, label, row.urgency)
