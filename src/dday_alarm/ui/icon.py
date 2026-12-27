"""앱 아이콘. 창, 트레이, 배포용 exe가 같은 그림을 쓴다.

D-day의 D 안에 목적지 점을 찍은 모양이다. 글꼴에 기대지 않고 도형으로 그려서 작은 크기에서도
또렷하고, 이미지 파일을 읽지 않는다.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap

SIZES = (16, 20, 24, 32, 40, 48, 64)
TOP_COLOR = "#6A92FF"
BOTTOM_COLOR = "#3A62E6"
LETTER_COLOR = "#FFFFFF"
GOAL_COLOR = "#FFB07A"


def _letter(left: float, top: float, right: float, bottom: float) -> QPainterPath:
    """왼쪽은 곧고 오른쪽은 반원인 D."""
    radius = (bottom - top) / 2
    path = QPainterPath(QPointF(left, top))
    path.lineTo(right - radius, top)
    path.arcTo(QRectF(right - 2 * radius, top, 2 * radius, 2 * radius), 90, -180)
    path.lineTo(left, bottom)
    path.closeSubpath()
    return path


def draw_icon(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.scale(size / 64, size / 64)
    gradient = QLinearGradient(0, 0, 0, 64)
    gradient.setColorAt(0, QColor(TOP_COLOR))
    gradient.setColorAt(1, QColor(BOTTOM_COLOR))
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(1, 1, 62, 62), 15, 15)
    painter.setBrush(QColor(LETTER_COLOR))
    painter.drawPath(_letter(16, 12, 52, 52).subtracted(_letter(24, 20, 44, 44)))
    painter.setBrush(QColor(GOAL_COLOR))
    painter.drawEllipse(QPointF(33, 32), 5.5, 5.5)
    painter.end()
    return image


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(QPixmap.fromImage(draw_icon(size)))
    return icon
