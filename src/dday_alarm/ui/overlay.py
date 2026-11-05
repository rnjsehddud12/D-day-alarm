"""화면 우측 상단의 접힌 위젯.

항상 떠 있는 창이라 자원을 아끼는 쪽으로 만든다.
자식 위젯 없이 창 하나에 직접 그리고, 내용이 바뀔 때만 다시 그린다.
"""

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from dday_alarm.logic import Urgency, dday_info, resources_by_type, sorted_active_projects
from dday_alarm.models import AppData, Project, ResourceType
from dday_alarm.ui import theme

SCREEN_MARGIN = 16
WIDTH = 340
ICON_SIZE = 16
ICON_CELL = 22
ICON_CELL_HEIGHT = 24
ICON_CELL_RADIUS = 5
ICON_COUNT_WIDTH = 10
ICON_STROKE = 1.4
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


def _folder_path() -> QPainterPath:
    path = QPainterPath(QPointF(2, 5.5))
    path.quadTo(2, 4, 3.5, 4)
    path.lineTo(7, 4)
    path.lineTo(8.5, 6)
    path.lineTo(12.5, 6)
    path.quadTo(14, 6, 14, 7.5)
    path.lineTo(14, 12.5)
    path.quadTo(14, 14, 12.5, 14)
    path.lineTo(3.5, 14)
    path.quadTo(2, 14, 2, 12.5)
    path.closeSubpath()
    return path


def _file_path() -> QPainterPath:
    path = QPainterPath(QPointF(4, 2))
    path.lineTo(9, 2)
    path.lineTo(12, 5)
    path.lineTo(12, 14)
    path.lineTo(4, 14)
    path.closeSubpath()
    path.moveTo(9, 2)
    path.lineTo(9, 5)
    path.lineTo(12, 5)
    return path


def _link_path() -> QPainterPath:
    path = QPainterPath(QPointF(6.5, 9.5))
    path.lineTo(9.5, 6.5)
    path.moveTo(7, 4.5)
    path.lineTo(8, 3.5)
    path.cubicTo(9.1, 2.4, 10.9, 2.4, 12, 3.5)
    path.cubicTo(13.1, 4.6, 13.1, 6.4, 12, 7.5)
    path.lineTo(11, 8.5)
    path.moveTo(9, 11.5)
    path.lineTo(8, 12.5)
    path.cubicTo(6.9, 13.6, 5.1, 13.6, 4, 12.5)
    path.cubicTo(2.9, 11.4, 2.9, 9.6, 4, 8.5)
    path.lineTo(5, 7.5)
    return path


ICON_PATHS: dict[ResourceType, QPainterPath] = {
    ResourceType.FOLDER: _folder_path(),
    ResourceType.FILE: _file_path(),
    ResourceType.URL: _link_path(),
}


@dataclass(frozen=True, slots=True)
class OverlayIcon:
    resource_type: ResourceType
    count: int
    tooltip: str


@dataclass(frozen=True, slots=True)
class OverlayRow:
    name: str
    color: str
    title: str
    label: str
    urgency: Urgency
    project_id: str = ""
    icons: tuple[OverlayIcon, ...] = ()


def _overlay_icons(project: Project) -> tuple[OverlayIcon, ...]:
    icons = []
    for resource_type, group in resources_by_type(project).items():
        if len(group) == 1:
            tooltip = group[0].label or group[0].target
        else:
            tooltip = theme.TEXT_RESOURCE_COUNT.format(
                type_name=theme.RESOURCE_TYPE_NAMES[resource_type], count=len(group)
            )
        icons.append(OverlayIcon(resource_type, len(group), tooltip))
    return tuple(icons)


def overlay_rows(data: AppData, now: datetime) -> tuple[list[OverlayRow], int]:
    """표시할 행과 표시하지 못한 프로젝트 수."""
    projects = sorted_active_projects(data.projects)
    visible = projects[: max(1, data.settings.max_visible)]
    rows = []
    for project in visible:
        info = dday_info(project, now, data.settings.dday_show_minutes)
        label = info.label
        if info.urgency is Urgency.OVERDUE:
            label = f"{label} {theme.TEXT_OVERDUE_SUFFIX}"
        title = info.milestone.title if info.milestone else ""
        rows.append(
            OverlayRow(
                project.name,
                project.color,
                title,
                label,
                info.urgency,
                project.id,
                _overlay_icons(project),
            )
        )
    return rows, len(projects) - len(visible)


class OverlayWidget(QWidget):
    row_context_requested = Signal(str, QPoint)  # 프로젝트 id, 화면 좌표
    resource_icon_clicked = Signal(str, str, QPoint)  # 프로젝트 id, 리소스 종류, 화면 좌표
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

        # 추적 이벤트는 위젯 안에서 움직일 때만 온다. 전역 마우스 훅이 아니다.
        self.setMouseTracking(True)

        self._rows: list[OverlayRow] = []
        self._more_count = 0
        self._hover_icon: tuple[int, ResourceType] | None = None
        self._pressed_icon: tuple[int, ResourceType] | None = None
        # alpha가 0이면 마우스 이벤트가 통과하므로 최소 1로 둔다.
        self._background = QColor(*theme.OVERLAY_BACKGROUND_RGB, max(1, round(opacity * 255)))
        self._border = QColor(*theme.OVERLAY_BORDER_RGBA)

        self._name_font = self._make_font(theme.FONT_FAMILY, 13, bold=True)
        self._title_font = self._make_font(theme.FONT_FAMILY, 12)
        self._dday_font = self._make_font(theme.FONT_FAMILY_DDAY, 12, bold=True)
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

    def set_always_on_top(self, enabled: bool) -> None:
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        # 창 플래그를 바꾸면 Qt가 창을 숨기므로 다시 보여준다.
        if was_visible:
            self.show()

    def set_content(self, rows: list[OverlayRow], more_count: int) -> None:
        """내용이 같으면 아무것도 하지 않는다. 60초 갱신 대부분이 여기서 끝난다."""
        if rows == self._rows and more_count == self._more_count:
            return
        self._rows = rows
        self._more_count = more_count
        self._pressed_icon = None
        self._pressed_empty = False
        self._set_hover_icon(None)
        self._sync_empty_cursor()
        self._apply_size()
        self.update()

    def _sync_empty_cursor(self) -> None:
        # 빈 상태는 카드 전체가 "새 프로젝트" 버튼이다.
        if self._rows:
            self.unsetCursor()
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _apply_size(self) -> None:
        height = 2 * PADDING + ROW_HEIGHT * max(1, len(self._rows))
        if self._more_count:
            height += MORE_HEIGHT
        self.setFixedSize(WIDTH, height)
        self.move_to_corner()

    def move_to_corner(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.right() + 1 - self.width() - SCREEN_MARGIN, area.top() + SCREEN_MARGIN)

    def _watch_screens(self) -> None:
        # 항상 켜져 있으므로 모니터를 뽑거나 작업 표시줄을 옮겨도 화면 안에 있어야 한다.
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._on_screens_changed)
        app.screenRemoved.connect(self._on_screens_changed)
        app.primaryScreenChanged.connect(self._on_primary_screen_changed)
        self._on_primary_screen_changed(QGuiApplication.primaryScreen())

    def _on_screens_changed(self, _screen: QScreen) -> None:
        self.move_to_corner()

    def _on_primary_screen_changed(self, screen: QScreen | None) -> None:
        if screen is not None:
            screen.availableGeometryChanged.connect(
                self.move_to_corner, Qt.ConnectionType.UniqueConnection
            )
        self.move_to_corner()

    def _row_index_at(self, y: int) -> int | None:
        index = (y - PADDING) // ROW_HEIGHT
        if y < PADDING or index >= len(self._rows):
            return None
        return index

    def project_id_at(self, y: int) -> str | None:
        index = self._row_index_at(y)
        return None if index is None else self._rows[index].project_id

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        project_id = self.project_id_at(event.pos().y())
        if project_id is not None:
            self.row_context_requested.emit(project_id, event.globalPos())
        else:
            self.background_context_requested.emit(event.globalPos())

    def _dday_rect(self, row: OverlayRow, y: int) -> QRectF:
        right = self.width() - PADDING - ROW_PADDING
        width = QFontMetrics(self._dday_font).horizontalAdvance(row.label) + 2 * BADGE_PADDING
        return QRectF(right - width, y + (ROW_HEIGHT - BADGE_HEIGHT) / 2, width, BADGE_HEIGHT)

    def _icon_rects(self, row: OverlayRow, y: int) -> list[tuple[OverlayIcon, QRectF]]:
        """아이콘은 D-day 바로 왼쪽에 종류 순서대로 놓는다."""
        rects = []
        x = self._dday_rect(row, y).left() - GAP / 2
        for icon in reversed(row.icons):
            width = ICON_CELL + (ICON_COUNT_WIDTH if icon.count > 1 else 0)
            x -= width
            top = y + (ROW_HEIGHT - ICON_CELL_HEIGHT) / 2
            rects.append((icon, QRectF(x, top, width, ICON_CELL_HEIGHT)))
        rects.reverse()
        return rects

    def _icon_at(self, position: QPointF) -> tuple[int, OverlayIcon] | None:
        index = self._row_index_at(int(position.y()))
        if index is None:
            return None
        for icon, rect in self._icon_rects(self._rows[index], PADDING + index * ROW_HEIGHT):
            if rect.contains(position):
                return index, icon
        return None

    def _set_hover_icon(self, hit: tuple[int, OverlayIcon] | None) -> None:
        key = None if hit is None else (hit[0], hit[1].resource_type)
        if key == self._hover_icon:
            return
        self._hover_icon = key
        if hit is None:
            self.unsetCursor()
            self.setToolTip("")
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(hit[1].tooltip)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._set_hover_icon(self._icon_at(event.position()))

    def leaveEvent(self, _event: QEvent) -> None:
        self._set_hover_icon(None)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self._pressed_empty = not self._rows
            hit = self._icon_at(event.position())
            self._pressed_icon = None if hit is None else (hit[0], hit[1].resource_type)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        pressed_empty, self._pressed_empty = self._pressed_empty, False
        if pressed_empty and not self._rows and self.rect().contains(event.position().toPoint()):
            self.new_project_requested.emit()
            return
        hit = self._icon_at(event.position())
        pressed, self._pressed_icon = self._pressed_icon, None
        if hit is not None and pressed == (hit[0], hit[1].resource_type):
            project_id = self._rows[hit[0]].project_id
            position = event.globalPosition().toPoint()
            self.resource_icon_clicked.emit(project_id, hit[1].resource_type.value, position)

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
        for index, row in enumerate(self._rows):
            self._paint_row(painter, row, index, y)
            y += ROW_HEIGHT
        if self._more_count:
            self._paint_more(painter, y)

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

    def _paint_row(self, painter: QPainter, row: OverlayRow, index: int, y: int) -> None:
        left = PADDING + ROW_PADDING
        center_y = y + ROW_HEIGHT / 2

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(row.color))
        painter.drawEllipse(QRectF(left, center_y - DOT_SIZE / 2, DOT_SIZE, DOT_SIZE))

        self._paint_dday(painter, row, y)
        icon_rects = self._icon_rects(row, y)
        for icon, rect in icon_rects:
            self._paint_icon(painter, icon, rect, (index, icon.resource_type) == self._hover_icon)

        text_left = left + DOT_SIZE + GAP
        text_right = icon_rects[0][1].left() if icon_rects else self._dday_rect(row, y).left()
        self._paint_texts(painter, row, text_left, y, text_right - GAP - text_left)

    def _paint_icon(
        self, painter: QPainter, icon: OverlayIcon, rect: QRectF, hovered: bool
    ) -> None:
        if hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(*theme.OVERLAY_ICON_HOVER_RGBA))
            painter.drawRoundedRect(rect, ICON_CELL_RADIUS, ICON_CELL_RADIUS)
        color = QColor(theme.OVERLAY_ICON_COLOR)
        icon_x = rect.left() + (ICON_CELL - ICON_SIZE) / 2
        icon_y = rect.top() + (rect.height() - ICON_SIZE) / 2
        painter.save()
        painter.translate(icon_x, icon_y)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                color,
                ICON_STROKE,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawPath(ICON_PATHS[icon.resource_type])
        painter.restore()
        if icon.count > 1:
            painter.setFont(self._more_font)
            painter.setPen(color)
            count_area = QRectF(
                rect.left() + ICON_CELL - 2, rect.top(), ICON_COUNT_WIDTH, rect.height()
            )
            painter.drawText(count_area, Qt.AlignmentFlag.AlignCenter, str(icon.count))

    def _paint_dday(self, painter: QPainter, row: OverlayRow, y: int) -> None:
        text_color, badge_color = theme.URGENCY_COLORS[row.urgency]
        area = self._dday_rect(row, y)
        if badge_color is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(badge_color))
            painter.drawRoundedRect(area, BADGE_RADIUS, BADGE_RADIUS)
        painter.setFont(self._dday_font)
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
