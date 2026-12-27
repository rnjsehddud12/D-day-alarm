"""펼친 목록 왼쪽의 개요: 요약, 미니 달력, 선택한 날짜, 다가오는 일정.

자식 위젯 없이 한 위젯에 직접 그린다. 달력 칸마다 위젯을 두면 메모리가 늘어난다 (SPEC §10).
"""

import re
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QMouseEvent, QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QWidget

from dday_alarm.logic import Urgency
from dday_alarm.ui import theme
from dday_alarm.ui.dday import baseline, make_font, paint_dday
from dday_alarm.ui.style import qcolor
from dday_alarm.ui.views import (
    WEEKDAYS,
    DayEntryView,
    OverviewView,
    month_grid,
    next_from,
    relative_day,
    selected_entries,
    shift_month,
    upcoming_after,
    weekday_name,
)
from dday_alarm.ui.widgets import ICON_BACK, ICON_NEXT, paint_icon

OVERVIEW_WIDTH = 264
HEADER_HEIGHT = 40
PADDING = 14
CONTENT_WIDTH = OVERVIEW_WIDTH - 2 * PADDING
CORNER_RADIUS = 7  # 창 모서리 8에서 테두리 1px을 뺀 값
MONTH_TOP = HEADER_HEIGHT + 12
WEEKDAY_TOP = MONTH_TOP + 28
GRID_TOP = WEEKDAY_TOP + 24
WEEK_HEIGHT = 31
CALENDAR_PADDING = 10
CELL_WIDTH = (OVERVIEW_WIDTH - 2 * CALENDAR_PADDING) / 7
DAY_BOX_WIDTH, DAY_BOX_HEIGHT = 26, 22
RULE_TOP = GRID_TOP + 6 * WEEK_HEIGHT + 10
PREVIEW_TOP = RULE_TOP + 12
ENTRY_HEIGHT = 44
UPCOMING_HEIGHT = 26
MAX_DOTS = 3
MAX_ENTRIES = 3

_NUMBER_OR_TEXT = re.compile(r"[\d/:]+|[^\d/:]+")


@dataclass(slots=True)
class CalendarState:
    """패널을 다시 만들어도 남길 선택. None이면 오늘을 따라간다."""

    selected: date | None = None
    month: tuple[int, int] | None = None


class OverviewPanel(QWidget):
    date_selected = Signal(date)
    entry_clicked = Signal(str)  # 프로젝트 id

    def __init__(self, view: OverviewView, state: CalendarState) -> None:
        super().__init__()
        self.view = view
        self._state = state
        self._hits: list[tuple[QRectF, tuple[Hashable, ...]]] = []
        self._hover: tuple[Hashable, ...] | None = None
        self._by_day: dict[date, list[DayEntryView]] = {}
        for entry in view.entries:
            self._by_day.setdefault(entry.day, []).append(entry)
        self.setFixedWidth(OVERVIEW_WIDTH)
        self.setMouseTracking(True)
        self.setAccessibleName(theme.TEXT_CALENDAR)

    @property
    def selected(self) -> date:
        return self._state.selected or self.view.today

    @property
    def month(self) -> tuple[int, int]:
        return self._state.month or (self.selected.year, self.selected.month)

    def select(self, day: date, follow_month: bool = True) -> None:
        # 다른 달의 날짜를 달력에서 누르면 보던 달에 머문다. 누른 칸이 사라지면 헷갈린다.
        self._state.month = (day.year, day.month) if follow_month else self.month
        self._state.selected = day
        self.update()
        self.date_selected.emit(day)

    def show_month(self, step: int) -> None:
        self._state.month = shift_month(*self.month, step)
        self.update()

    # 마우스

    def _key_at(self, position: QPointF) -> tuple[Hashable, ...] | None:
        return next((key for area, key in self._hits if area.contains(position)), None)

    def _set_hover(self, key: tuple[Hashable, ...] | None) -> None:
        if key == self._hover:
            return
        self._hover = key
        if key is None:
            self.unsetCursor()
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._set_hover(self._key_at(event.position()))

    def leaveEvent(self, _event: QEvent) -> None:
        self._set_hover(None)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            return
        match self._key_at(event.position()):
            case ("month", step):
                self.show_month(step)
            case ("day", day):
                self.select(day, follow_month=False)
            case ("entry", _, project_id):
                self.entry_clicked.emit(project_id)
            case ("upcoming", _, day):
                self.select(day)

    # 그리기

    def paintEvent(self, _event: QPaintEvent) -> None:
        self._hits.clear()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("side"))
        painter.drawPath(self._background_path())
        painter.fillRect(QRectF(self.width() - 1, 0, 1, self.height()), qcolor("line"))
        self._paint_summary(painter)
        self._paint_month(painter)
        self._paint_calendar(painter)
        self._paint_upcoming(painter, self._paint_selected_day(painter))

    def _background_path(self) -> QPainterPath:
        """창의 왼쪽 모서리만 둥글게 한다. 오른쪽은 목록과 맞닿는다."""
        area = QRectF(self.rect())
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addRoundedRect(area, CORNER_RADIUS, CORNER_RADIUS)
        path.addRect(area.adjusted(CORNER_RADIUS, 0, 0, 0))
        return path

    @staticmethod
    def _text(
        painter: QPainter,
        x: float,
        center_y: float,
        text: str,
        size: int,
        color: QColor,
        bold: bool = False,
        max_width: float | None = None,
    ) -> float:
        """숫자는 Consolas, 나머지는 맑은 고딕으로 이어 그리고 그린 폭을 돌려준다.

        max_width를 주면 이름처럼 길이를 모르는 글자이므로 한 글꼴로 말줄임해서 그린다.
        """
        painter.setPen(color)
        if max_width is not None:
            font = make_font(size, bold)
            metrics = QFontMetricsF(font)
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, max_width))
            parts = [text]
        else:
            parts = _NUMBER_OR_TEXT.findall(text)
        left = x
        for part in parts:
            font = make_font(size, bold, theme.FONT_FAMILY)
            if max_width is None and part[0].isdigit():
                font = make_font(size, bold, theme.FONT_FAMILY_DDAY)
            painter.setFont(font)
            painter.drawText(QPointF(x, baseline(font, center_y)), part)
            x += QFontMetricsF(font).horizontalAdvance(part)
        return x - left

    def _text_right(
        self,
        painter: QPainter,
        right: float,
        center_y: float,
        text: str,
        size: int,
        color: QColor,
        bold: bool = False,
    ) -> None:
        family = theme.FONT_FAMILY_DDAY if text.isdigit() else theme.FONT_FAMILY
        font = make_font(size, bold, family)
        painter.setFont(font)
        painter.setPen(color)
        width = QFontMetricsF(font).horizontalAdvance(text)
        painter.drawText(QPointF(right - width, baseline(font, center_y)), text)

    def _paint_hover(self, painter: QPainter, area: QRectF, token: str) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor(token))
        painter.drawRoundedRect(area, 4, 4)

    def _paint_dot(self, painter: QPainter, x: float, center_y: float, color: str) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(QRectF(x, center_y - 3, 6, 6))

    def _paint_summary(self, painter: QPainter) -> None:
        painter.fillRect(QRectF(0, HEADER_HEIGHT - 1, OVERVIEW_WIDTH - 1, 1), qcolor("line"))
        columns = (
            (theme.TEXT_SUMMARY_OVERDUE, self.view.overdue_count, "u_red"),
            (theme.TEXT_SUMMARY_TODAY, self.view.today_count, "u_red"),
            (theme.TEXT_SUMMARY_WEEK, self.view.week_count, "stat"),
        )
        # 글자 길이가 다르므로 칸을 똑같이 나누지 않고 남는 폭을 사이에 나눈다.
        label_font, number_font = make_font(11), make_font(13, True, theme.FONT_FAMILY_DDAY)
        label_metrics, number_metrics = QFontMetricsF(label_font), QFontMetricsF(number_font)
        gap = 8
        widths = [
            label_metrics.horizontalAdvance(label) + gap + number_metrics.horizontalAdvance(str(n))
            for label, n, _ in columns
        ]
        between = (CONTENT_WIDTH - sum(widths)) / (len(columns) - 1)
        x, center_y = float(PADDING), HEADER_HEIGHT / 2
        for index, ((label, count, token), width) in enumerate(zip(columns, widths, strict=True)):
            if index:
                painter.fillRect(QRectF(x - between / 2, center_y - 8, 1, 16), qcolor("sep"))
            self._text(painter, x, center_y, label, 11, qcolor("faint"))
            color = qcolor(token if count else "faint")
            self._text_right(painter, x + width, center_y, str(count), 13, color, True)
            x += width + between

    def _paint_month(self, painter: QPainter) -> None:
        year, month = self.month
        center_y = MONTH_TOP + 12
        x = PADDING + self._text(painter, PADDING, center_y, f"{month}월", 13, qcolor("text"), True)
        self._text(painter, x + 7, center_y, str(year), 11, qcolor("faint"))
        for index, (step, icon) in enumerate(((1, ICON_NEXT), (-1, ICON_BACK))):
            area = QRectF(OVERVIEW_WIDTH - 34 - index * 24, MONTH_TOP, 24, 24)
            key = ("month", step)
            self._hits.append((area, key))
            hovered = self._hover == key
            if hovered:
                self._paint_hover(painter, area, "hover")
            color = qcolor("text" if hovered else "sub")
            paint_icon(painter, icon, area.left() + 5, area.top() + 5, color, 14)

    def _paint_calendar(self, painter: QPainter) -> None:
        font = make_font(11)
        painter.setFont(font)
        for column, name in enumerate(WEEKDAYS):
            area = QRectF(CALENDAR_PADDING + CELL_WIDTH * column, WEEKDAY_TOP, CELL_WIDTH, 24)
            painter.setPen(qcolor({0: "sun", 6: "sat"}.get(column, "faint")))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, name)
        for index, day in enumerate(month_grid(*self.month)):
            week, column = divmod(index, 7)
            left = CALENDAR_PADDING + CELL_WIDTH * column
            area = QRectF(left, GRID_TOP + WEEK_HEIGHT * week, CELL_WIDTH, WEEK_HEIGHT)
            self._hits.append((area, ("day", day)))
            self._paint_day(painter, day, area)

    def _paint_day(self, painter: QPainter, day: date, area: QRectF) -> None:
        entries = self._by_day.get(day, [])
        in_month = day.month == self.month[1]
        box = QRectF(
            area.center().x() - DAY_BOX_WIDTH / 2, area.top() + 2, DAY_BOX_WIDTH, DAY_BOX_HEIGHT
        )
        token, bold = ("cal_event" if entries else "cal_day"), False
        if day == self.selected:
            self._paint_hover(painter, box, "cal_sel_bg")
            token, bold = "cal_sel_fg", True
        else:
            if self._hover == ("day", day):
                self._paint_hover(painter, box, "cell_hover")
            if day == self.view.today:
                painter.setPen(qcolor("cal_today_ring"))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 3.5, 3.5)
                token, bold = "cal_today_fg", True
            elif any(entry.urgency is Urgency.OVERDUE for entry in entries):
                token, bold = "alert", True
            elif not in_month:
                token = "cal_out"
        painter.setFont(make_font(12, bold, theme.FONT_FAMILY_DDAY))
        painter.setPen(qcolor(token))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(day.day))
        self._paint_day_dots(painter, entries[:MAX_DOTS], box, in_month)

    def _paint_day_dots(
        self, painter: QPainter, entries: list[DayEntryView], box: QRectF, in_month: bool
    ) -> None:
        """그날의 단계마다 프로젝트 색 점. 끝낸 단계는 빈 점이다."""
        x = box.center().x() - (len(entries) * 6 - 3) / 2
        for entry in entries:
            dot = QRectF(x, box.bottom() + 3, 3, 3)
            if entry.done:
                painter.setPen(qcolor("dot_done"))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                dot.adjust(0.4, 0.4, -0.4, -0.4)
            else:
                color = QColor(entry.color)
                color.setAlphaF(1.0 if in_month else 0.35)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
            painter.drawEllipse(dot)
            x += 6

    def _paint_selected_day(self, painter: QPainter) -> float:
        """선택한 날짜와 그날의 단계. 다음 내용이 시작할 y를 돌려준다."""
        day = self.selected
        painter.fillRect(QRectF(PADDING, RULE_TOP, CONTENT_WIDTH, 1), qcolor("line"))
        center_y = PREVIEW_TOP + 10
        title = f"{day.month}월 {day.day}일"
        x = PADDING + self._text(painter, PADDING, center_y, title, 13, qcolor("text"), True)
        self._text(painter, x + 7, center_y, f"{weekday_name(day)}요일", 11, qcolor("faint"))
        color = qcolor("text" if day == self.view.today else "faint")
        relative = relative_day(day, self.view.today)
        self._text_right(painter, PADDING + CONTENT_WIDTH, center_y, relative, 11, color)

        entries = selected_entries(self.view, day)
        y = PREVIEW_TOP + 26
        if not entries:
            self._text(painter, PADDING, y + 14, theme.TEXT_DAY_EMPTY, 12, qcolor("faint"))
            y += 26
            # 오늘은 바로 아래 "다가오는 일정"이 같은 내용을 보여준다.
            following = None if day == self.view.today else next_from(self.view, day)
            if following is not None:
                text = theme.TEXT_NEXT_FROM_DAY
                self._text(painter, PADDING, y + 10, text, 11, qcolor("faint"))
                area = QRectF(PADDING - 6, y + 18, CONTENT_WIDTH + 12, ENTRY_HEIGHT)
                self._paint_entry(painter, following, area, ("entry", 0, following.project_id))
                y += 18 + ENTRY_HEIGHT
            return y
        for index, entry in enumerate(entries[:MAX_ENTRIES]):
            area = QRectF(PADDING - 6, y, CONTENT_WIDTH + 12, ENTRY_HEIGHT)
            self._paint_entry(painter, entry, area, ("entry", index, entry.project_id))
            y += ENTRY_HEIGHT
        hidden = len(entries) - MAX_ENTRIES
        if hidden > 0:
            text = theme.TEXT_MORE_PROJECTS.format(count=hidden)
            self._text(painter, PADDING + 14, y + 8, text, 11, qcolor("faint"))
            y += 16
        return y

    def _paint_entry(
        self, painter: QPainter, entry: DayEntryView, area: QRectF, key: tuple[Hashable, ...]
    ) -> None:
        self._hits.append((area, key))
        if self._hover == key:
            self._paint_hover(painter, area, "item_hover")
        left, right = area.left() + 6, area.right() - 6
        text_left = left + 14
        first, second = area.top() + 14, area.top() + 31
        self._paint_dot(painter, left, first, entry.color)
        label_width = paint_dday(painter, right, first, entry.label, entry.urgency, 12, badge=False)
        name_color = qcolor("sub" if entry.done else "text")
        available = right - label_width - 8 - text_left
        self._text(painter, text_left, first, entry.name, 12, name_color, True, available)

        # 뒤쪽 정보는 짧고 길이가 정해져 있으므로 자리를 먼저 잡고 단계 이름을 말줄임한다.
        tail = "".join(f"  ·  {part}" for part in entry.facts)
        tail_width = QFontMetricsF(make_font(11)).horizontalAdvance(tail)
        available = right - text_left - tail_width
        width = self._text(
            painter, text_left, second, entry.title, 11, qcolor("sub"), max_width=available
        )
        self._text(
            painter, text_left + width, second, tail, 11, qcolor("faint"), max_width=tail_width + 1
        )

    def _paint_upcoming(self, painter: QPainter, y: float) -> None:
        entries = upcoming_after(self.view, self.view.today)
        if not entries:
            return
        y += 12
        width = self._text(painter, PADDING, y + 8, theme.TEXT_UPCOMING, 11, qcolor("faint"))
        rule = QRectF(PADDING + width + 8, y + 8, CONTENT_WIDTH - width - 8, 1)
        painter.fillRect(rule, qcolor("line"))
        y += 20
        for index, entry in enumerate(entries):
            if y + UPCOMING_HEIGHT > self.height() - 4:
                return
            area = QRectF(PADDING - 6, y, CONTENT_WIDTH + 12, UPCOMING_HEIGHT)
            key = ("upcoming", index, entry.day)
            self._hits.append((area, key))
            if self._hover == key:
                self._paint_hover(painter, area, "item_hover")
            self._paint_upcoming_row(painter, entry, area)
            y += UPCOMING_HEIGHT

    def _paint_upcoming_row(self, painter: QPainter, entry: DayEntryView, area: QRectF) -> None:
        left, right, center_y = area.left() + 6, area.right() - 6, area.center().y()
        day = f"{entry.day.month}/{entry.day.day:02d}"
        self._text(painter, left, center_y, day, 11, qcolor("faint"))
        self._paint_dot(painter, left + 40, center_y, entry.color)
        label_width = paint_dday(painter, right, center_y, entry.label, entry.urgency, 11, False)
        x, limit = left + 54, right - label_width - 8
        x += self._text(painter, x, center_y, entry.name, 12, qcolor("sub"), max_width=limit - x)
        if limit - x > 24:
            title = f"  ·  {entry.title}"
            self._text(painter, x, center_y, title, 12, qcolor("faint"), max_width=limit - x)
