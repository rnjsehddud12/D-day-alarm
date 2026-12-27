"""지금 테마의 색을 Qt 객체로 바꾼다. 색 값은 tokens.py, 고르는 규칙은 theme.py에 있다."""

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QToolTip

from dday_alarm.models import Theme
from dday_alarm.ui import theme

_RGBA = re.compile(r"rgba\((\d+), (\d+), (\d+), ([\d.]+)\)")


def parse_color(value: str) -> QColor:
    """토큰 글자("#rrggbb", "rgba(r, g, b, 0~1)", "transparent")를 색으로 바꾼다."""
    match = _RGBA.fullmatch(value)
    if match is None:
        return QColor(value)
    red, green, blue = (int(part) for part in match.groups()[:3])
    color = QColor(red, green, blue)
    color.setAlphaF(float(match[4]))
    return color


def qcolor(token: str, opacity: float = 1.0) -> QColor:
    """지금 테마의 색. opacity는 토큰이 가진 투명도에 곱한다."""
    color = parse_color(theme.color(token))
    if opacity != 1.0:
        color.setAlphaF(color.alphaF() * opacity)
    return color


def solid(token: str, base: str = "list") -> QColor:
    """반투명한 색을 base 위에 칠했을 때의 불투명한 색. 팔레트는 반투명을 다루지 못한다."""
    top, bottom = qcolor(token), qcolor(base)
    alpha = top.alphaF()
    return QColor(
        *(
            round(over * alpha + under * (1 - alpha))
            for over, under in zip(top.getRgb()[:3], bottom.getRgb()[:3], strict=True)
        )
    )


def _build_palette() -> QPalette:
    role = QPalette.ColorRole
    colors = {
        role.Window: qcolor("list"),
        role.WindowText: qcolor("text"),
        role.Base: solid("field"),
        role.AlternateBase: qcolor("side"),
        role.Text: qcolor("text"),
        role.Button: qcolor("seg_on"),
        role.ButtonText: qcolor("text"),
        role.BrightText: qcolor("alert"),
        role.PlaceholderText: qcolor("faint"),
        role.ToolTipBase: qcolor("bar"),
        role.ToolTipText: qcolor("text"),
        role.Highlight: qcolor("accent"),
        role.HighlightedText: qcolor("on_accent"),
        role.Accent: qcolor("accent"),
        role.Link: qcolor("accent_text"),
        role.Light: solid("field_border"),
        role.Midlight: solid("hover"),
        role.Mid: solid("field_border"),
        role.Dark: solid("check"),
    }
    palette = QPalette()
    for color_role, color in colors.items():
        palette.setColor(color_role, color)
    for color_role in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, color_role, qcolor("ghost"))
    return palette


def apply_theme(app: QApplication, selected: Theme) -> None:
    """앞으로 그릴 색과 창, 메뉴, 도구 설명의 색을 바꾼다. 이미 뜬 창은 호출한 쪽이 다시 그린다."""
    theme.set_theme(selected)
    dark = selected is Theme.DARK
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    palette = _build_palette()
    app.setPalette(palette)
    QToolTip.setPalette(palette)


def dialog_stylesheet() -> str:
    """팔레트로 정할 수 없는 부분만 정한다. tone은 라벨과 버튼의 글자색이다."""
    color = theme.color
    return (
        f'[tone="hint"] {{ color: {color("faint")} }}'
        f'[tone="danger"] {{ color: {color("alert")} }}'
        '[tone="heading"] { font-weight: bold }'
        f'[tone="caption"] {{ color: {color("sub")} }}'
        f"QFrame#rule {{ background: {color('line')}; border: none }}"
        f"QFrame#footer {{ background: {color('bar')}; border-top: 1px solid {color('line')} }}"
        f'QPushButton[tone="plain"] {{ color: {color("text")}; background: {color("field")};'
        f" border: 1px solid {color('field_border')}; border-radius: 6px; padding: 5px 14px }}"
        f'QPushButton[tone="plain"]:hover {{ border-color: {color("check")} }}'
        f'QPushButton[tone="plain"]:pressed {{ background: {color("hover")} }}'
        f'QPushButton[tone="plain"]:focus {{ border-color: {color("accent")} }}'
        f"QFrame#segments {{ background: {color('field')};"
        f" border: 1px solid {color('field_border')}; border-radius: 6px }}"
        f"QFrame#segments QPushButton {{ color: {color('sub')}; background: transparent;"
        " border: 1px solid transparent; border-radius: 4px; padding: 3px 14px }"
        f"QFrame#segments QPushButton:hover {{ color: {color('text')} }}"
        f"QFrame#segments QPushButton:checked {{ color: {color('text')};"
        f" background: {color('seg_on')}; border-color: {color('check')}; font-weight: bold }}"
    )
