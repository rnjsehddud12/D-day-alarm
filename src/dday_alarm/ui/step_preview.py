"""펼친 목록에서 현재 단계에 마우스를 올리면 뜨는 차후 단계 미리보기.

행을 늘리면 아래 행이 움직여 엉뚱한 곳을 누르기 쉬우므로 목록 위에 겹쳐 그린다.
"""

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from dday_alarm.ui import theme
from dday_alarm.ui.dday import baseline, make_font, paint_dday
from dday_alarm.ui.style import qcolor
from dday_alarm.ui.views import ProjectRowView

FADE_MS = 150
SLIDE = 6  # 나타나면서 움직이는 거리
ROW_HEIGHT = 24
MORE_HEIGHT = 18
PADDING_X = 12
PADDING_Y = 6
GAP = 2
MARGIN = 6  # 목록 가장자리와의 간격
OVERHANG = 7
DAY_LEFT = 16
TITLE_LEFT = 56


class StepPreview(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._view: ProjectRowView | None = None
        self._above = False
        # 겹친 자리의 행을 그대로 누를 수 있고, 이 창 때문에 마우스가 떠난 것으로 처리되지 않는다.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(FADE_MS)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.valueChanged.connect(self.update)
        self.animation.finished.connect(self._on_finished)

    def show_for(self, view: ProjectRowView, line: QWidget) -> None:
        """line 바로 아래에, 자리가 없으면 위에 띄운다."""
        parent = self.parentWidget()
        self._view = view
        height = len(view.upcoming) * ROW_HEIGHT + 2 * PADDING_Y
        if view.upcoming_more:
            height += MORE_HEIGHT
        corner = line.mapTo(parent, QPoint(0, 0))
        left = corner.x() - OVERHANG  # 아래 행의 색 점을 가리지 않는 만큼만 나온다.
        top = corner.y() + line.height() + GAP
        self._above = top + height > parent.height() - MARGIN
        if self._above:
            top = max(MARGIN, corner.y() - GAP - height)
        self.setGeometry(left, top, parent.width() - left - MARGIN - 4, height)
        self.animation.stop()
        self.animation.setDirection(QVariantAnimation.Direction.Forward)
        self.show()
        self.raise_()
        self.animation.start()

    def fade_out(self) -> None:
        if self.isHidden():
            return
        # 나타나는 중이었으면 그 자리에서 되돌아간다.
        self.animation.setDirection(QVariantAnimation.Direction.Backward)
        if self.animation.state() is not QVariantAnimation.State.Running:
            self.animation.start()

    def _on_finished(self) -> None:
        if self.animation.direction() is QVariantAnimation.Direction.Backward:
            self.hide()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if self._view is None:
            return
        shown = float(self.animation.currentValue() or 0.0)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(shown)
        painter.translate(0, (1 - shown) * (SLIDE if self._above else -SLIDE))
        painter.setPen(qcolor("field_border"))
        painter.setBrush(qcolor("seg_on"))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        for index in range(len(self._view.upcoming)):
            self._paint_step(painter, index)
        if self._view.upcoming_more:
            text = theme.TEXT_MORE_PROJECTS.format(count=self._view.upcoming_more)
            top = PADDING_Y + len(self._view.upcoming) * ROW_HEIGHT
            self._text(
                painter, PADDING_X + TITLE_LEFT, top + MORE_HEIGHT / 2 - 2, text, 11, "faint"
            )

    def _paint_step(self, painter: QPainter, index: int) -> None:
        step = self._view.upcoming[index]
        top = PADDING_Y + index * ROW_HEIGHT
        center_y = top + ROW_HEIGHT / 2
        node_x = PADDING_X + 4
        last = index == len(self._view.upcoming) - 1 and not self._view.upcoming_more
        # 위 단계에서 이어지는 여정이므로 선은 첫 줄 위에서 시작한다.
        painter.setPen(QPen(qcolor("cal_today_ring"), 1))
        painter.drawLine(QPointF(node_x, top), QPointF(node_x, center_y if last else top + 24))
        painter.setPen(QPen(QColor(self._view.color), 1.5))
        painter.setBrush(qcolor("seg_on"))
        painter.drawEllipse(QPointF(node_x, center_y), 3, 3)

        self._text(
            painter,
            PADDING_X + DAY_LEFT,
            center_y,
            step.day,
            11,
            "faint",
            family=theme.FONT_FAMILY_DDAY,
        )
        right = self.width() - PADDING_X
        width = paint_dday(painter, right, center_y, step.label, step.urgency, 11, badge=False)
        available = right - width - 8 - TITLE_LEFT - PADDING_X
        self._text(painter, PADDING_X + TITLE_LEFT, center_y, step.title, 12, "text", available)

    @staticmethod
    def _text(
        painter: QPainter,
        x: float,
        center_y: float,
        text: str,
        size: int,
        token: str,
        max_width: float | None = None,
        family: str = theme.FONT_FAMILY,
    ) -> None:
        font = make_font(size, family=family)
        painter.setFont(font)
        painter.setPen(qcolor(token))
        if max_width is not None:
            metrics = painter.fontMetrics()
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(max_width))
        painter.drawText(QPointF(x, baseline(font, center_y)), text)
