"""펼침 목록과 상세 패널이 함께 쓰는 작은 부품들."""

from math import cos, pi, sin

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from dday_alarm.logic import Urgency
from dday_alarm.models import ResourceType
from dday_alarm.ui import theme

ICON_SIZE = 16
ICON_STROKE = 1.5
ICON_BUTTON_SIZE = 26
ICON_COUNT_WIDTH = 10
SELECT_BOX_SIZE = 18
SELECT_HIT_SIZE = 26


def make_font(size: int, bold: bool = False, family: str = theme.FONT_FAMILY) -> QFont:
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    return font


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


def _gear_path(teeth: int = 6) -> QPainterPath:
    """톱니 끝과 뿌리를 번갈아 잇는 다각형에 가운데 구멍."""
    points = []
    for index in range(teeth):
        center = 2 * pi * index / teeth
        for offset, radius in ((-0.3, 4.9), (-0.17, 6.5), (0.17, 6.5), (0.3, 4.9)):
            angle = center + offset
            points.append(QPointF(8 + radius * cos(angle), 8 + radius * sin(angle)))
    path = QPainterPath(points[0])
    for point in points[1:]:
        path.lineTo(point)
    path.closeSubpath()
    path.addEllipse(QPointF(8, 8), 2, 2)
    return path


def _lines_path(*segments: tuple[tuple[float, float], ...]) -> QPainterPath:
    path = QPainterPath()
    for points in segments:
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
    return path


RESOURCE_ICONS: dict[ResourceType, QPainterPath] = {
    ResourceType.FOLDER: _folder_path(),
    ResourceType.FILE: _file_path(),
    ResourceType.URL: _link_path(),
}
ICON_PLUS = _lines_path(((8, 3), (8, 13)), ((3, 8), (13, 8)))
ICON_CLOSE = _lines_path(((4, 4), (12, 12)), ((12, 4), (4, 12)))
ICON_BACK = _lines_path(((10, 3), (5, 8), (10, 13)))
ICON_PIN = _lines_path(
    ((6, 2), (10, 2), (9.5, 6.5), (12, 9), (4, 9), (6.5, 6.5), (6, 2)), ((8, 9), (8, 14))
)
ICON_CHECK = _lines_path(((3, 8.5), (6.2, 11.7), (13, 5)))
ICON_SETTINGS = _gear_path()


def paint_icon(painter: QPainter, path: QPainterPath, x: float, y: float, color: QColor) -> None:
    """16×16 좌표의 아이콘을 (x, y)에 그린다."""
    painter.save()
    painter.translate(x, y)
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
    painter.drawPath(path)
    painter.restore()


class TextLabel(QLabel):
    """글자 라벨. 마우스 이벤트는 행으로 넘긴다. elide면 폭이 모자랄 때 말줄임한다."""

    def __init__(
        self,
        text: str = "",
        size: int = 13,
        color: str = theme.OVERLAY_TEXT_COLOR,
        bold: bool = False,
        elide: bool = False,
        family: str = theme.FONT_FAMILY,
    ) -> None:
        super().__init__(text)
        self._elide = elide
        self.setFont(make_font(size, bold, family))
        self.setStyleSheet(f"color: {color}; background: transparent")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if elide:
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._elide:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        elided = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width()
        )
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, elided)


def make_dday_badge(label: str, urgency: Urgency, size: int = 12) -> QLabel:
    text_color, badge_color = theme.URGENCY_COLORS[urgency]
    badge = QLabel(label)
    badge.setFont(make_font(size, True, theme.dday_font_family(label)))
    background = badge_color or "transparent"
    badge.setStyleSheet(
        f"color: {text_color}; background: {background}; border-radius: 5px; padding: 1px 6px"
    )
    badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return badge


class ProgressBar(QWidget):
    def __init__(self, fraction: float, color: str, height: int = 4) -> None:
        super().__init__()
        self._fraction = fraction
        self._color = QColor(color)
        self.setFixedHeight(height)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = self.height() / 2
        painter.setBrush(QColor(*theme.PANEL_TRACK_RGBA))
        painter.drawRoundedRect(self.rect(), radius, radius)
        if self._fraction > 0:
            painter.setBrush(self._color)
            fill = QRectF(0, 0, self.width() * self._fraction, self.height())
            painter.drawRoundedRect(fill, radius, radius)


class IconButton(QAbstractButton):
    """선 아이콘 버튼. count가 2 이상이면 옆에 개수를 표시한다."""

    def __init__(
        self,
        path: QPainterPath,
        tooltip: str,
        count: int = 1,
        color: str = theme.OVERLAY_ICON_COLOR,
    ) -> None:
        super().__init__()
        self._path = path
        self._count = count
        self._color = QColor(color)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        extra = ICON_COUNT_WIDTH if self._count > 1 else 0
        return QSize(ICON_BUTTON_SIZE + extra, ICON_BUTTON_SIZE)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(*theme.OVERLAY_ICON_HOVER_RGBA))
            painter.drawRoundedRect(self.rect(), 6, 6)
        offset = (ICON_BUTTON_SIZE - ICON_SIZE) / 2
        paint_icon(painter, self._path, offset, offset, self._color)
        if self._count > 1:
            painter.setFont(make_font(11, family=theme.FONT_FAMILY_DDAY))
            painter.setPen(self._color)
            area = QRectF(ICON_BUTTON_SIZE - 3, 0, ICON_COUNT_WIDTH, self.height())
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, str(self._count))


class SelectBox(QAbstractButton):
    """행 선택 체크박스."""

    def __init__(self, checked: bool, accessible_name: str) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(accessible_name)
        self.setToolTip(accessible_name)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(SELECT_HIT_SIZE, SELECT_HIT_SIZE)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        offset = (SELECT_HIT_SIZE - SELECT_BOX_SIZE) / 2
        box = QRectF(offset, offset, SELECT_BOX_SIZE, SELECT_BOX_SIZE).adjusted(
            0.75, 0.75, -0.75, -0.75
        )
        if self.isChecked():
            painter.setPen(QPen(QColor(theme.ACCENT_COLOR), 1.5))
            painter.setBrush(QColor(theme.ACCENT_COLOR))
        else:
            painter.setPen(QPen(QColor(*theme.PANEL_BOX_BORDER_RGBA), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(box, 5, 5)
        if self.isChecked():
            icon_offset = (SELECT_HIT_SIZE - ICON_SIZE) / 2
            paint_icon(painter, ICON_CHECK, icon_offset, icon_offset, QColor("#FFFFFF"))


class FlatButton(QPushButton):
    """배경 없는 글자 버튼."""

    def __init__(
        self,
        text: str,
        color: str = theme.OVERLAY_TEXT_COLOR,
        border: str | None = None,
        font_size: int = 12,
    ) -> None:
        super().__init__(text)
        outline = f"1px solid {border}" if border else "none"
        self.setFont(make_font(font_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            f"QPushButton {{ color: {color}; background: transparent; border: {outline};"
            " border-radius: 7px; padding: 5px 10px }"
            "QPushButton:hover { background: rgba(255, 255, 255, 26) }"
            f"QPushButton:disabled {{ color: {theme.PANEL_DISABLED_COLOR} }}"
        )


class ClickableFrame(QFrame):
    """행처럼 클릭할 수 있는 영역. 마우스를 올리면 배경이 밝아진다."""

    clicked = Signal()
    context_requested = Signal(QPoint)

    def __init__(self, selected: bool = False) -> None:
        super().__init__()
        self._selected = selected
        self._pressed = False
        self._drop_target = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_drop_target(self, active: bool) -> None:
        """끌어온 항목을 놓을 곳임을 보여준다."""
        if active != self._drop_target:
            self._drop_target = active
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not self._selected and not self._drop_target and not self.underMouse():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        highlighted = self._selected or self._drop_target
        rgba = theme.PANEL_ROW_SELECTED_RGBA if highlighted else theme.PANEL_ROW_HOVER_RGBA
        painter.setBrush(QColor(*rgba))
        painter.drawRoundedRect(self.rect(), 9, 9)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._pressed = event.button() is Qt.MouseButton.LeftButton

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed, self._pressed = self._pressed, False
        if (
            pressed
            and event.button() is Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_requested.emit(event.globalPos())


class FitScrollArea(QScrollArea):
    """내용 높이만큼 커지다가 창이 모자라면 스크롤한다.

    max_items를 주면 내용 레이아웃의 위젯이 그보다 많을 때 그만큼의 높이에서 멈추고 스크롤한다.
    """

    def __init__(self, content: QWidget, max_items: int | None = None) -> None:
        super().__init__()
        self._max_items = max_items
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent }"
        )
        self.setWidget(content)

    def sizeHint(self) -> QSize:
        hint = self.widget().sizeHint()
        limited = self._limited_height()
        return hint if limited is None else QSize(hint.width(), min(hint.height(), limited))

    def _limited_height(self) -> int | None:
        layout = self.widget().layout()
        if self._max_items is None or layout is None:
            return None
        items = [layout.itemAt(i).widget() for i in range(layout.count())]
        widgets = [widget for widget in items if widget is not None]
        if len(widgets) <= self._max_items:
            return None
        shown = widgets[: self._max_items]
        # 아래 여백을 더하면 다음 행 윗부분이 잘려 보이므로 마지막 보이는 행에서 끊는다.
        spacing = max(0, layout.spacing()) * (len(shown) - 1)
        rows = sum(widget.sizeHint().height() for widget in shown)
        return layout.contentsMargins().top() + rows + spacing

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)
