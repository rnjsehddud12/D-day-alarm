"""펼침 목록과 상세 패널이 함께 쓰는 작은 부품들."""

from collections.abc import Callable
from math import ceil, cos, pi, sin

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QFrame,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QWidget,
)

from dday_alarm.logic import Urgency
from dday_alarm.models import ResourceType
from dday_alarm.ui import theme
from dday_alarm.ui.dday import BADGE_HEIGHT, dday_width, make_font, paint_dday
from dday_alarm.ui.style import qcolor

ICON_SIZE = 16
ICON_STROKE = 1.5
ICON_BUTTON_SIZE = 26
ICON_COUNT_WIDTH = 10
SELECT_BOX_SIZE = 15
SELECT_BOX_RADIUS = 4
SELECT_HIT_SIZE = 28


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
ICON_NEXT = _lines_path(((6, 3), (11, 8), (6, 13)))
ICON_PIN = _lines_path(
    ((6, 2), (10, 2), (9.5, 6.5), (12, 9), (4, 9), (6.5, 6.5), (6, 2)), ((8, 9), (8, 14))
)
ICON_CHECK = _lines_path(((3, 8.5), (6.2, 11.7), (13, 5)))
ICON_SETTINGS = _gear_path()


def paint_icon(
    painter: QPainter,
    path: QPainterPath,
    x: float,
    y: float,
    color: QColor,
    size: float = ICON_SIZE,
) -> None:
    """16×16 좌표의 아이콘을 (x, y)에 size 크기로 그린다. 선 굵기는 크기와 상관없이 같다."""
    scale = size / ICON_SIZE
    painter.save()
    painter.translate(x, y)
    painter.scale(scale, scale)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            color,
            ICON_STROKE / scale,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(path)
    painter.restore()


class TextLabel(QLabel):
    """글자 라벨. color는 색 토큰이다. 마우스 이벤트는 행으로 넘긴다.

    elide면 폭이 모자랄 때 말줄임한다.
    """

    def __init__(
        self,
        text: str = "",
        size: int = 13,
        color: str = "text",
        bold: bool = False,
        elide: bool = False,
        family: str = theme.FONT_FAMILY,
    ) -> None:
        super().__init__(text)
        self._elide = elide
        self.setFont(make_font(size, bold, family))
        self.setStyleSheet(f"color: {theme.color(color)}; background: transparent")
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


class DdayBadge(QWidget):
    def __init__(self, label: str, urgency: Urgency, size: int = 12) -> None:
        super().__init__()
        self._label = label
        self._urgency = urgency
        self._size = size
        self.setFixedSize(ceil(dday_width(label, size)), BADGE_HEIGHT)
        self.setAccessibleName(label)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_dday(painter, self.width(), self.height() / 2, self._label, self._urgency, self._size)


class ProgressBar(QWidget):
    def __init__(self, fraction: float, color: str, height: int = 3) -> None:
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
        painter.setBrush(qcolor("track"))
        painter.drawRoundedRect(self.rect(), radius, radius)
        if self._fraction > 0:
            color = QColor(self._color)
            color.setAlphaF(float(theme.color("fill_opacity")))
            painter.setBrush(color)
            fill = QRectF(0, 0, self.width() * self._fraction, self.height())
            painter.drawRoundedRect(fill, radius, radius)


class IconButton(QAbstractButton):
    """선 아이콘 버튼. count가 2 이상이면 옆에 개수를 표시한다."""

    def __init__(
        self,
        path: QPainterPath,
        tooltip: str,
        count: int = 1,
        color: str = "sub",
        size: QSize | None = None,
        icon_size: int = ICON_SIZE,
    ) -> None:
        super().__init__()
        self._path = path
        self._count = count
        self._color = color
        self._size = size or QSize(ICON_BUTTON_SIZE, ICON_BUTTON_SIZE)
        self._icon_size = icon_size
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        extra = ICON_COUNT_WIDTH if self._count > 1 else 0
        return QSize(self._size.width() + extra, self._size.height())

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = qcolor(self._color)
        if self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor("hover"))
            painter.drawRoundedRect(self.rect(), 5, 5)
            color = qcolor("text") if self._color in ("sub", "faint") else color
        x = (self._size.width() - self._icon_size) / 2
        y = (self._size.height() - self._icon_size) / 2
        paint_icon(painter, self._path, x, y, color, self._icon_size)
        if self._count > 1:
            painter.setFont(make_font(11, family=theme.FONT_FAMILY_DDAY))
            painter.setPen(color)
            area = QRectF(self._size.width() - 3, 0, ICON_COUNT_WIDTH, self.height())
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
        hovered = self.parentWidget() is not None and self.parentWidget().underMouse()
        paint_check_box(painter, QRectF(self.rect()).center(), self.isChecked(), hovered)


def paint_check_box(painter: QPainter, center: QPointF, checked: bool, hovered: bool) -> None:
    half = SELECT_BOX_SIZE / 2 - 0.625
    box = QRectF(center.x() - half, center.y() - half, half * 2, half * 2)
    if checked:
        painter.setPen(QPen(qcolor("accent"), 1.25))
        painter.setBrush(qcolor("accent"))
    else:
        painter.setPen(QPen(qcolor("check_hover" if hovered else "check"), 1.25))
        painter.setBrush(qcolor("check_bg"))
    painter.drawRoundedRect(box, SELECT_BOX_RADIUS, SELECT_BOX_RADIUS)
    if checked:
        size = 11
        x, y = center.x() - size / 2, center.y() - size / 2
        paint_icon(painter, ICON_CHECK, x, y, qcolor("on_accent"), size)


def paint_radio(painter: QPainter, center: QPointF, checked: bool, hovered: bool) -> None:
    radius = SELECT_BOX_SIZE / 2 - 0.625
    if checked:
        painter.setPen(QPen(qcolor("accent"), 1.25))
        painter.setBrush(qcolor("accent"))
    else:
        painter.setPen(QPen(qcolor("check_hover" if hovered else "check"), 1.25))
        painter.setBrush(qcolor("check_bg"))
    painter.drawEllipse(center, radius, radius)
    if checked:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("on_accent"))
        painter.drawEllipse(center, 2.5, 2.5)


def _paint_choice(
    button: QAbstractButton, option: QStyleOptionButton, paint_mark: Callable
) -> None:
    """체크박스와 라디오 버튼. 기본 스타일은 어두운 배경에서 테두리가 거의 보이지 않는다."""
    painter = QPainter(button)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    center = QPointF(SELECT_BOX_SIZE / 2 + 1, button.height() / 2)
    paint_mark(painter, center, button.isChecked(), button.underMouse())
    area = button.rect().adjusted(SELECT_BOX_SIZE + 8, 0, 0, 0)
    painter.setPen(qcolor("text"))
    painter.drawText(area, Qt.AlignmentFlag.AlignVCenter, button.text())
    keyboard = QStyle.StateFlag.State_KeyboardFocusChange
    if button.hasFocus() and option.state & keyboard:
        painter.setPen(qcolor("accent"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(area.adjusted(-3, 1, -1, -2), 3, 3)


class CheckBox(QCheckBox):
    def paintEvent(self, _event: QPaintEvent) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        _paint_choice(self, option, paint_check_box)


class RadioButton(QRadioButton):
    def paintEvent(self, _event: QPaintEvent) -> None:
        option = QStyleOptionButton()
        self.initStyleOption(option)
        _paint_choice(self, option, paint_radio)


class FlatButton(QPushButton):
    """배경 없는 글자 버튼. color와 border는 색 토큰이다."""

    def __init__(
        self,
        text: str,
        color: str = "text",
        border: str | None = None,
        font_size: int = 12,
        padding: str = "5px 10px",
    ) -> None:
        super().__init__(text)
        outline = f"1px solid {theme.color(border)}" if border else "none"
        hover = "danger_hover" if color == "alert" else "hover"
        self.setFont(make_font(font_size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            f"QPushButton {{ color: {theme.color(color)}; background: transparent;"
            f" border: {outline}; border-radius: 6px; padding: {padding} }}"
            f"QPushButton:hover {{ background: {theme.color(hover)} }}"
            f"QPushButton:disabled {{ color: {theme.color('ghost')} }}"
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
        painter.setBrush(qcolor("select" if highlighted else "item_hover"))
        painter.drawRoundedRect(self.rect(), 6, 6)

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
            "QScrollBar:vertical { width: 6px; background: transparent; margin: 2px 1px }"
            f"QScrollBar::handle:vertical {{ background: {theme.color('ghost')};"
            " border-radius: 2px; min-height: 24px }"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0 }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: none }"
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
