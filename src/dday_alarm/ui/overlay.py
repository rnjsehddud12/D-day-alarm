"""화면 우측 상단의 접힌 위젯.

항상 떠 있는 창이라 자원을 아끼는 쪽으로 만든다.
자식 위젯 없이 창 하나에 직접 그리고, 내용이 바뀔 때만 다시 그린다.
"""

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QScreen,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from dday_alarm.logic import DEFAULT_MILESTONE_TITLE, Urgency, dday_info, sorted_active_projects
from dday_alarm.models import AppData
from dday_alarm.ui import theme
from dday_alarm.ui.drop import dropped_items
from dday_alarm.ui.views import dday_text

SCREEN_MARGIN = 16
DRAG_THRESHOLD = 5
WIDTH = 300
PADDING = 6
ROW_HEIGHT = 30
ROW_PADDING = 8
MORE_HEIGHT = 20
CORNER_RADIUS = 14
DOT_SIZE = 8
GAP = 8
BADGE_PADDING = 6
BADGE_HEIGHT = 20
BADGE_RADIUS = 5
MIN_TITLE_WIDTH = 24
SCROLL_ROWS = 7  # 행이 이보다 많으면 이만큼만 보이고 나머지는 휠로 스크롤한다.
WHEEL_STEP = 120  # 마우스 휠 한 칸
SCROLLBAR_WIDTH = 3


@dataclass(frozen=True, slots=True)
class OverlayRow:
    name: str
    color: str
    title: str
    label: str
    urgency: Urgency
    project_id: str = ""


def overlay_rows(data: AppData, now: datetime) -> tuple[list[OverlayRow], int]:
    """표시할 행과 표시하지 못한 프로젝트 수."""
    projects = sorted_active_projects(data.projects)
    if data.settings.show_all_projects:
        visible = projects
    else:
        visible = projects[: max(1, data.settings.max_visible)]
    rows = []
    for project in visible:
        info = dday_info(project, now, data.settings.dday_show_minutes)
        title = info.milestone.title if info.milestone else ""
        # 기본 이름은 정보가 없고 마감이 아닌 단계도 마감처럼 읽히므로 직접 붙인 이름만 보인다.
        if title == DEFAULT_MILESTONE_TITLE:
            title = ""
        rows.append(
            OverlayRow(
                project.name, project.color, title, dday_text(info), info.urgency, project.id
            )
        )
    return rows, len(projects) - len(visible)


class OverlayWidget(QWidget):
    expands_on_hover = True  # 가장자리 숨김은 클릭으로만 펼친다.
    flush_right = False  # 패널을 화면 가장자리에 붙일지
    row_context_requested = Signal(str, QPoint)  # 프로젝트 id, 화면 좌표
    row_clicked = Signal(str)  # 프로젝트 id
    hover_entered = Signal()
    hover_left = Signal()
    pressed = Signal()  # 누르는 동안 호버로 펼쳐지면 드래그와 클릭을 방해한다.
    moved = Signal(QPoint)  # 드래그가 끝난 위치
    expand_requested = Signal()  # 클릭으로 펼치는 표시 방식에서 쓴다.
    items_dropped = Signal(str, list, QPoint)  # 프로젝트 id(행이 아니면 ""), 항목, 화면 좌표
    new_project_requested = Signal()  # 빈 상태를 클릭했을 때
    background_context_requested = Signal(QPoint)  # 행이 아닌 곳을 우클릭했을 때, 화면 좌표

    def __init__(self, opacity: float = 0.92, always_on_top: bool = True) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, always_on_top)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # 위젯이 뜨거나 갱신될 때 사용자가 쓰던 창의 포커스를 뺏지 않는다.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._rows: list[OverlayRow] = []
        self._more_count = 0
        self._scroll = 0  # 맨 위에 보이는 행 번호
        self._wheel_rest = 0  # 터치패드처럼 한 칸보다 작게 오는 휠 값을 모은다.
        self._pressed_row: int | None = None
        self._drop_row: int | None = None
        self.setAcceptDrops(True)
        self._custom_position: QPoint | None = None
        self._dragging = False
        self._drag_start_global: QPoint | None = None
        self._drag_start_position = QPoint()
        # alpha가 0이면 마우스 이벤트가 통과하므로 최소 1로 둔다.
        self._background = QColor(*theme.OVERLAY_BACKGROUND_RGB, max(1, round(opacity * 255)))
        self._border = QColor(*theme.OVERLAY_BORDER_RGBA)

        self._name_font = self._make_font(theme.FONT_FAMILY, 13, bold=True)
        self._title_font = self._make_font(theme.FONT_FAMILY, 12)
        self._dday_font = self._make_font(theme.FONT_FAMILY_DDAY, 12, bold=True)
        self._dday_hangul_font = self._make_font(theme.FONT_FAMILY, 12, bold=True)
        self._more_font = self._make_font(theme.FONT_FAMILY, 11)

        self._pressed_empty = False
        self._sync_empty_cursor()
        self._apply_size()
        self._watch_screens()

    @staticmethod
    def _make_font(family: str, pixel_size: int, bold: bool = False) -> QFont:
        font = QFont(family)
        font.setPixelSize(pixel_size)
        font.setBold(bold)
        return font

    def set_opacity(self, opacity: float) -> None:
        # alpha가 0이면 마우스 이벤트가 통과하므로 최소 1로 둔다.
        self._background.setAlpha(max(1, round(opacity * 255)))
        self.update()

    def set_always_on_top(self, enabled: bool) -> None:
        handle = self.windowHandle()
        if handle is None:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
            return
        # setWindowFlag는 네이티브 창을 숨겼다 다시 만들어서 깜빡이므로 창에 직접 적용한다.
        top = Qt.WindowType.WindowStaysOnTopHint
        flags = self.windowFlags()
        self.overrideWindowFlags(flags | top if enabled else flags & ~top)
        handle.setFlag(top, enabled)

    def set_content(self, rows: list[OverlayRow], more_count: int) -> None:
        """내용이 같으면 아무것도 하지 않는다. 60초 갱신 대부분이 여기서 끝난다."""
        if rows == self._rows and more_count == self._more_count:
            return
        self._rows = rows
        self._more_count = more_count
        self._scroll = min(self._scroll, self._max_scroll())
        self._pressed_row = None
        self._pressed_empty = False
        self._sync_empty_cursor()
        self._apply_size()
        self.update()

    def _shown_count(self) -> int:
        return min(len(self._rows), SCROLL_ROWS)

    def _max_scroll(self) -> int:
        return len(self._rows) - self._shown_count()

    def _shown_rows(self) -> list[tuple[int, OverlayRow]]:
        """보이는 행과 그 행의 전체 번호."""
        end = self._scroll + self._shown_count()
        return list(enumerate(self._rows))[self._scroll : end]

    def _content_height(self) -> int:
        height = 2 * PADDING + ROW_HEIGHT * max(1, self._shown_count())
        if self._more_count:
            height += MORE_HEIGHT
        return height

    def scroll_offset(self) -> int:
        return self._scroll

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self._max_scroll():
            event.ignore()
            return
        event.accept()
        self._wheel_rest += event.angleDelta().y()
        steps = int(self._wheel_rest / WHEEL_STEP)
        if not steps:
            return
        self._wheel_rest -= steps * WHEEL_STEP
        scroll = min(max(self._scroll - steps, 0), self._max_scroll())
        if scroll != self._scroll:
            self._scroll = scroll
            self._pressed_row = None
            self.update()

    def _sync_empty_cursor(self) -> None:
        # 빈 상태는 카드 전체가 "새 프로젝트" 버튼이다.
        if self._rows:
            self.unsetCursor()
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _apply_size(self) -> None:
        self.setFixedSize(WIDTH, self._content_height())
        self.place()

    def set_custom_position(self, position: QPoint | None) -> None:
        self._custom_position = position
        self.place()

    def has_custom_position(self) -> bool:
        return self._custom_position is not None

    def place(self) -> None:
        """사용자가 옮긴 자리에 둔다. 그 모니터가 없으면 기본 위치로 간다.

        옮긴 자리는 지우지 않으므로 모니터를 다시 연결하면 돌아온다.
        """
        if self._dragging:
            return
        custom = self._custom_position
        screen = QGuiApplication.screenAt(custom) if custom is not None else None
        if screen is not None:
            self.move(self._clamped(custom, screen.availableGeometry()))
            return
        primary = QGuiApplication.primaryScreen()
        if primary is None:
            return
        area = primary.availableGeometry()
        self.move(area.right() + 1 - self.width() - SCREEN_MARGIN, area.top() + SCREEN_MARGIN)

    def _clamped(self, position: QPoint, area: QRect) -> QPoint:
        x = max(area.left(), min(position.x(), area.right() + 1 - self.width()))
        y = max(area.top(), min(position.y(), area.bottom() + 1 - self.height()))
        return QPoint(x, y)

    def _watch_screens(self) -> None:
        # 항상 켜져 있으므로 모니터를 뽑거나 작업 표시줄을 옮겨도 화면 안에 있어야 한다.
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._on_screens_changed)
        app.screenRemoved.connect(self._on_screens_changed)
        app.primaryScreenChanged.connect(self._on_primary_screen_changed)
        self._on_primary_screen_changed(QGuiApplication.primaryScreen())

    def _on_screens_changed(self, _screen: QScreen) -> None:
        self.place()

    def _on_primary_screen_changed(self, screen: QScreen | None) -> None:
        if screen is not None:
            screen.availableGeometryChanged.connect(self.place, Qt.ConnectionType.UniqueConnection)
        self.place()

    def _row_index_at(self, y: int) -> int | None:
        index = (y - PADDING) // ROW_HEIGHT
        if y < PADDING or index >= self._shown_count():
            return None
        return index + self._scroll

    def project_id_at(self, y: int) -> str | None:
        index = self._row_index_at(y)
        return None if index is None else self._rows[index].project_id

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        project_id = self.project_id_at(event.pos().y())
        if project_id is not None:
            self.row_context_requested.emit(project_id, event.globalPos())
        else:
            self.background_context_requested.emit(event.globalPos())

    def _dday_font_for(self, label: str) -> QFont:
        if theme.dday_font_family(label) == theme.FONT_FAMILY_DDAY:
            return self._dday_font
        return self._dday_hangul_font

    def _dday_rect(self, row: OverlayRow, y: int) -> QRectF:
        right = self.width() - PADDING - ROW_PADDING
        metrics = QFontMetrics(self._dday_font_for(row.label))
        width = metrics.horizontalAdvance(row.label) + 2 * BADGE_PADDING
        return QRectF(right - width, y + (ROW_HEIGHT - BADGE_HEIGHT) / 2, width, BADGE_HEIGHT)

    def enterEvent(self, _event: QEvent) -> None:
        self.hover_entered.emit()

    def leaveEvent(self, _event: QEvent) -> None:
        self.hover_left.emit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._pressed_empty = not self._rows
            self._pressed_row = self._row_index_at(int(event.position().y()))
            self._drag_start_global = event.globalPosition().toPoint()
            self._drag_start_position = self.pos()
            self.pressed.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        # 마우스 추적을 켜지 않았으므로 버튼을 누른 동안에만 온다.
        if self._drag_start_global is None:
            return
        delta = event.globalPosition().toPoint() - self._drag_start_global
        if not self._dragging and delta.manhattanLength() < DRAG_THRESHOLD:
            return
        self._dragging = True
        self.move(self._drag_start_position + delta)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        self._drag_start_global = None
        if self._dragging:
            self._dragging = False
            self._pressed_row = None
            self._pressed_empty = False
            self.set_custom_position(self.pos())
            self.moved.emit(self.pos())
            return
        pressed_empty, self._pressed_empty = self._pressed_empty, False
        pressed_row, self._pressed_row = self._pressed_row, None
        if not self.rect().contains(event.position().toPoint()):
            return
        if pressed_empty and not self._rows:
            self.new_project_requested.emit()
        elif pressed_row is not None and pressed_row == self._row_index_at(
            int(event.position().y())
        ):
            self.row_clicked.emit(self._rows[pressed_row].project_id)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if dropped_items(event.mimeData()):
            event.acceptProposedAction()
            self._set_drop_row(self._row_index_at(int(event.position().y())))
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        event.acceptProposedAction()
        self._set_drop_row(self._row_index_at(int(event.position().y())))

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:
        self._set_drop_row(None)

    def dropEvent(self, event: QDropEvent) -> None:
        index = self._row_index_at(int(event.position().y()))
        self._set_drop_row(None)
        items = dropped_items(event.mimeData())
        if not items:
            return
        event.acceptProposedAction()
        project_id = self._rows[index].project_id if index is not None else ""
        self.items_dropped.emit(project_id, items, event.position().toPoint() + self.pos())

    def _set_drop_row(self, index: int | None) -> None:
        if index != self._drop_row:
            self._drop_row = index
            self.update()

    def _paint_drop_highlight(self, painter: QPainter, y: int) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*theme.PANEL_ROW_SELECTED_RGBA))
        area = QRectF(PADDING, y, self.width() - 2 * PADDING, ROW_HEIGHT)
        painter.drawRoundedRect(area, 8, 8)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(self._border)
        painter.setBrush(self._background)
        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(card, CORNER_RADIUS, CORNER_RADIUS)

        if not self._rows:
            self._paint_empty(painter)
            return
        y = PADDING
        for index, row in self._shown_rows():
            if index == self._drop_row:
                self._paint_drop_highlight(painter, y)
            self._paint_row(painter, row, y)
            y += ROW_HEIGHT
        self._paint_scrollbar(painter)
        if self._more_count:
            self._paint_more(painter, y)

    def _paint_scrollbar(self, painter: QPainter) -> None:
        """숨은 행이 있을 때만 오른쪽 안쪽에 얇은 위치 표시를 그린다."""
        if not self._max_scroll():
            return
        track = ROW_HEIGHT * self._shown_count()
        length = track * self._shown_count() / len(self._rows)
        top = PADDING + track * self._scroll / len(self._rows)
        left = self.width() - PADDING / 2 - SCROLLBAR_WIDTH / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*theme.OVERLAY_SCROLLBAR_RGBA))
        bar = QRectF(left, top, SCROLLBAR_WIDTH, length)
        painter.drawRoundedRect(bar, SCROLLBAR_WIDTH / 2, SCROLLBAR_WIDTH / 2)

    def _paint_empty(self, painter: QPainter) -> None:
        left = PADDING + ROW_PADDING
        painter.setFont(self._name_font)
        painter.setPen(QColor(theme.OVERLAY_EMPTY_COLOR))
        area = QRectF(left, PADDING, self.width() - 2 * left, ROW_HEIGHT)
        painter.drawText(
            area,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            theme.TEXT_NOTHING_TO_DO,
        )
        painter.setFont(self._title_font)
        painter.setPen(QColor(theme.OVERLAY_ADD_COLOR))
        painter.drawText(
            area,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            theme.TEXT_ADD_PROJECT_HINT,
        )

    def _paint_row(self, painter: QPainter, row: OverlayRow, y: int) -> None:
        left = PADDING + ROW_PADDING
        center_y = y + ROW_HEIGHT / 2

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(row.color))
        painter.drawEllipse(QRectF(left, center_y - DOT_SIZE / 2, DOT_SIZE, DOT_SIZE))

        self._paint_dday(painter, row, y)
        text_left = left + DOT_SIZE + GAP
        text_right = self._dday_rect(row, y).left()
        self._paint_texts(painter, row, text_left, y, text_right - GAP - text_left)

    def _paint_dday(self, painter: QPainter, row: OverlayRow, y: int) -> None:
        text_color, badge_color = theme.URGENCY_COLORS[row.urgency]
        area = self._dday_rect(row, y)
        if badge_color is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(badge_color))
            painter.drawRoundedRect(area, BADGE_RADIUS, BADGE_RADIUS)
        painter.setFont(self._dday_font_for(row.label))
        painter.setPen(QColor(text_color))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, row.label)

    def _paint_texts(
        self, painter: QPainter, row: OverlayRow, left: float, y: int, available: float
    ) -> None:
        # 이름을 먼저 배치하고 마일스톤 제목은 남는 폭에만 그린다.
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        metrics = QFontMetrics(self._name_font)
        name = metrics.elidedText(row.name, Qt.TextElideMode.ElideRight, int(available))
        name_width = metrics.horizontalAdvance(name)
        painter.setFont(self._name_font)
        painter.setPen(QColor(theme.OVERLAY_TEXT_COLOR))
        painter.drawText(QRectF(left, y, available, ROW_HEIGHT), align, name)

        title_width = available - name_width - GAP
        if row.title and title_width >= MIN_TITLE_WIDTH:
            title_metrics = QFontMetrics(self._title_font)
            title = title_metrics.elidedText(
                row.title, Qt.TextElideMode.ElideRight, int(title_width)
            )
            painter.setFont(self._title_font)
            painter.setPen(QColor(theme.OVERLAY_MUTED_COLOR))
            title_left = left + name_width + GAP
            painter.drawText(QRectF(title_left, y, title_width, ROW_HEIGHT), align, title)

    def _paint_more(self, painter: QPainter, y: int) -> None:
        left = PADDING + ROW_PADDING + DOT_SIZE + GAP
        painter.setFont(self._more_font)
        painter.setPen(QColor(theme.OVERLAY_MUTED_COLOR))
        area = QRectF(left, y, self.width() - left - PADDING, MORE_HEIGHT)
        painter.drawText(
            area,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            theme.TEXT_MORE_PROJECTS.format(count=self._more_count),
        )
