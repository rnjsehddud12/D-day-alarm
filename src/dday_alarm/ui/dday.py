"""D-day 글자와 배지. 접힌 위젯, 탭, 목록, 달력이 같은 모양으로 그린다.

숫자는 Consolas, 뒤에 붙는 한글("지남", "2시간")은 맑은 고딕으로 나눠 그린다 (SPEC §10).
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter

from dday_alarm.logic import Urgency
from dday_alarm.ui import theme
from dday_alarm.ui.style import qcolor

BADGE_HEIGHT = 20
BADGE_RADIUS = 4
BADGE_PADDING = 6
PART_GAP = 5
TAIL_OPACITY = 0.85


def make_font(size: int, bold: bool = False, family: str = theme.FONT_FAMILY) -> QFont:
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def baseline(font: QFont, center_y: float) -> float:
    metrics = QFontMetricsF(font)
    return center_y + (metrics.ascent() - metrics.descent()) / 2


def _parts(label: str, size: int) -> list[tuple[str, QFont, float]]:
    """(글자, 글꼴, 폭). "D+2 지남"은 "D+2"와 "지남"으로 나눈다."""
    dated = label.startswith("D")  # "기한 없음", "완료"는 급하지 않으므로 굵게 하지 않는다.
    head, _, tail = label.partition(" ") if dated else (label, "", "")
    parts = [(head, make_font(size, dated, theme.dday_font_family(head)))]
    if tail:
        parts.append((tail, make_font(size - 1, False, theme.dday_font_family(tail))))
    return [(text, font, QFontMetricsF(font).horizontalAdvance(text)) for text, font in parts]


def dday_width(label: str, size: int = 12, badge: bool = True) -> float:
    """badge가 켜져 있으면 배지가 없는 임박도에도 배지 여백을 넣어 행끼리 줄을 맞춘다."""
    parts = _parts(label, size)
    width = sum(part[2] for part in parts) + PART_GAP * (len(parts) - 1)
    return width + 2 * BADGE_PADDING if badge else width


def paint_dday(
    painter: QPainter,
    right: float,
    center_y: float,
    label: str,
    urgency: Urgency,
    size: int = 12,
    badge: bool = True,
) -> float:
    """right에 오른쪽을 맞춰 그리고 차지한 폭을 돌려준다."""
    width = dday_width(label, size, badge)
    left = right - width
    colors = theme.URGENCY_BADGES.get(urgency) if badge else None
    color = theme.URGENCY_TOKENS[urgency]
    if colors is not None:
        background, rule = colors
        color = "b_fg"
        area = QRectF(left, center_y - BADGE_HEIGHT / 2, width, BADGE_HEIGHT)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor(background))
        painter.drawRoundedRect(area, BADGE_RADIUS, BADGE_RADIUS)
        painter.setPen(qcolor(rule))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inner = area.adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(inner, BADGE_RADIUS - 0.5, BADGE_RADIUS - 0.5)
    x = left + (BADGE_PADDING if badge else 0)
    parts = _parts(label, size)
    base = baseline(parts[0][1], center_y)
    for index, (text, font, text_width) in enumerate(parts):
        painter.setFont(font)
        painter.setPen(qcolor(color, TAIL_OPACITY if index else 1.0))
        painter.drawText(QPointF(x, base), text)
        x += text_width + PART_GAP
    return width
