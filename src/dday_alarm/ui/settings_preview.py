"""설정 창의 미리보기. 작은 바탕화면 위에 접힌 위젯을 실제와 같은 코드로 그린다."""

from dataclasses import replace
from datetime import datetime, timedelta

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from dday_alarm.logic import effective_opacity
from dday_alarm.models import (
    AppData,
    DisplayMode,
    Milestone,
    MilestoneKind,
    Project,
    Settings,
    now_local,
)
from dday_alarm.ui import theme
from dday_alarm.ui.edge_widget import EdgeWidget
from dday_alarm.ui.overlay import SCREEN_MARGIN, WIDTH, OverlayWidget, overlay_rows

PREVIEW_WIDTH = WIDTH + 2 * SCREEN_MARGIN
MIN_HEIGHT = 300
PAGE_RADIUS = 6
PAGE_HEIGHT = 330  # 가장 긴 접힌 위젯보다 조금 길다.
LINE_HEIGHT = 8
LINE_SPACING = 22


def sample_data(settings: Settings, now: datetime) -> AppData:
    """개수를 끝까지 올려도 "외 N개"가 보이도록 최대 개수보다 많은 예시 일정."""
    projects = []
    for name, step, color, days in theme.PREVIEW_PROJECTS:
        due = now.replace(hour=18, minute=0) + timedelta(days=days)
        goal = Milestone(kind=MilestoneKind.GOAL, title=step, due=due)
        projects.append(Project(name=name, color=color, milestones=[goal]))
    return AppData(settings=settings, projects=projects)


class SettingsPreview(QWidget):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = replace(settings)
        # 남은 시간 표시가 여는 시각에 따라 달라지지 않게 오전으로 고정한다.
        self._now = now_local().replace(hour=10, minute=30, second=0, microsecond=0)
        # 화면에 띄우지 않고 그리는 데만 쓴다.
        self._widgets: dict[DisplayMode, OverlayWidget] = {
            DisplayMode.FLOATING: OverlayWidget(),
            DisplayMode.EDGE: EdgeWidget(),
        }
        for widget in self._widgets.values():
            # 설정 창과 함께 없어지게 한다. 창 플래그를 넘겨야 최상위 창으로 남아 숨어 있는다.
            widget.setParent(self, widget.windowFlags())
        self._widgets[DisplayMode.EDGE].set_peeking(True)
        self.setAccessibleName(theme.TEXT_PREVIEW)
        self.setMinimumSize(PREVIEW_WIDTH, MIN_HEIGHT)
        self.apply()

    def sizeHint(self) -> QSize:
        return QSize(PREVIEW_WIDTH, MIN_HEIGHT)

    @property
    def widget(self) -> OverlayWidget:
        """지금 표시 방식의 접힌 위젯."""
        return self._widgets[self._settings.display_mode]

    def apply(self, **changes) -> None:
        """바뀐 설정만 받아서 다시 그린다. 앱의 설정과 데이터는 건드리지 않는다."""
        self._settings = replace(self._settings, **changes)
        self.widget.set_opacity(effective_opacity(self._settings))
        self.widget.set_content(*overlay_rows(sample_data(self._settings, self._now), self._now))
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_desktop(painter)
        margin = 0 if self.widget.flush_right else SCREEN_MARGIN
        painter.translate(self.width() - self.widget.width() - margin, SCREEN_MARGIN)
        self.widget.paint(painter)

    def _paint_desktop(self, painter: QPainter) -> None:
        """비치는 정도를 알아볼 수 있게 위젯 뒤에 글이 있는 흰 창을 둔다."""
        painter.fillRect(self.rect(), QColor(theme.PREVIEW_DESKTOP))
        page = QRectF(28, 44, self.width() - 56, min(PAGE_HEIGHT, self.height() - 100))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.PREVIEW_PAGE))
        painter.drawRoundedRect(page, PAGE_RADIUS, PAGE_RADIUS)
        painter.setBrush(QColor(theme.PREVIEW_PAGE_TEXT))
        y, index = page.top() + 20, 0
        while y + LINE_HEIGHT < page.bottom() - 12:
            width = (page.width() - 40) * (1.0, 0.92, 0.97, 0.6)[index % 4]
            painter.drawRoundedRect(QRectF(page.left() + 20, y, width, LINE_HEIGHT), 3, 3)
            y += LINE_SPACING
            index += 1
        painter.setPen(QColor(theme.PREVIEW_CAPTION))
        painter.drawText(
            QRectF(0, self.height() - 44, self.width(), 32),
            Qt.AlignmentFlag.AlignCenter,
            theme.TEXT_PREVIEW,
        )
