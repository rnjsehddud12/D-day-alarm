"""D-day Alarm design tokens — generated from the Figma Make design system.

Do not edit by hand: regenerate from src/dday/themes/theme.ts so code and design stay in sync.
  dark  = A · Compact Dark   · 설정 → 테마 → 어둡게
  light = C · Native Minimal · 설정 → 테마 → 밝게
Values are QSS-compatible strings ("#rrggbb", "rgba(r, g, b, a)", "transparent").
Use style.qcolor() to turn them into QColor for QPainter.
WCAG 2.2 contrast fixes are included (all text ≥ 4.5:1, indicators ≥ 3:1 on their surfaces).
"""

from __future__ import annotations

THEME_IDS = ("dark", "light")
DEFAULT_THEME = "dark"  # keeps the current look for existing users
THEME_LABELS = {"dark": "어둡게", "light": "밝게"}

FONT_TEXT = "Malgun Gothic"  # 한글이 들어가는 모든 텍스트
FONT_NUM = "Consolas"  # 숫자 전용. 한글을 섞지 않는다 (SPEC §10, 약 28MB 증가)

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "frame":          "#1a1d21",  # Window fill behind both panels
        "frame_border":   "rgba(255, 255, 255, 0.08)",  # 1px window outline
        "side":           "#16181b",  # Overview panel (one step quieter)
        "list":           "#1a1d21",  # D-day list panel (primary)
        "bar":            "#1f2226",  # Selection action bar, dialog footer
        "text":           "#eceef1",  # Titles, project names, selected values
        "sub":            "#a1a9b3",  # Step names, toolbar icons, secondary text
        "faint":          "#7d8590",  # Dates, counts, labels, resource icons
        "ghost":          "#4a5059",  # Separators “·”, zero values (decorative)
        "stat":           "#dfe3e8",  # Summary numeral for 7일 이내
        "line":           "rgba(255, 255, 255, 0.06)",  # Dividers, header rules, panel split
        "sep":            "rgba(255, 255, 255, 0.07)",  # Summary column separators, bar divider
        "hover":          "rgba(255, 255, 255, 0.06)",  # Hover on buttons and icon buttons
        "row_hover":      "rgba(255, 255, 255, 0.025)",  # Hover on list rows
        "item_hover":     "rgba(255, 255, 255, 0.04)",  # Hover on preview / upcoming entries
        "cell_hover":     "rgba(255, 255, 255, 0.05)",  # Hover on calendar days
        "select":         "rgba(91, 127, 224, 0.12)",  # Selected list row fill
        "accent":         "#5b7fe0",  # Checked checkbox, segmented focus
        "on_accent":      "#ffffff",  # Check mark on accent
        "accent_text":    "#b5c5f2",  # “N개 선택” and link-like text
        "mark":           "rgba(255, 255, 255, 0.25)",  # Row edge marker for calendar-selected date
        "check":          "rgba(255, 255, 255, 0.36)",  # Unchecked checkbox outline
        "check_hover":    "rgba(255, 255, 255, 0.52)",  # Unchecked outline on row hover
        "check_bg":       "transparent",  # Unchecked checkbox fill
        "track":          "rgba(255, 255, 255, 0.07)",  # Progress bar track (fill = project colour)
        "fill_opacity":   "0.8",  # Progress fill opacity
        "cal_day":        "#858e99",  # Day numeral, no steps
        "cal_event":      "#c3c9d0",  # Day numeral with steps
        "cal_out":        "rgba(74, 80, 89, 0.7)",  # Days outside the month
        "cal_sel_bg":     "#e2e5e9",  # Selected day fill
        "cal_sel_fg":     "#14161a",  # Selected day numeral
        "cal_today_fg":   "#eceef1",  # Today numeral
        "cal_today_ring": "rgba(255, 255, 255, 0.38)",  # Today 1px outline
        "sun":            "#ad8682",  # 일 header
        "sat":            "#8495b8",  # 토 header
        "dot_done":       "rgba(255, 255, 255, 0.35)",  # Hollow dot for finished steps
        "u_none":         "#7d8590",  # 기한 없음 / 완료 처리?
        "u_relaxed":      "#88b896",  # D-8 and later
        "u_coming":       "#d1ae6c",  # D-4 … D-7
        "u_near":         "#e2966e",  # D-1 … D-3
        "u_red":          "#f08b81",  # D-DAY / 지남 as text, summary alerts
        "b_fg":           "#ff9f96",  # Badge text (D-DAY, 지남)
        "b_today_bg":     "rgba(238, 108, 96, 0.08)",  # D-DAY badge fill
        "b_today_rule":   "rgba(238, 108, 96, 0.26)",  # D-DAY badge 1px rule
        "b_over_bg":      "rgba(238, 108, 96, 0.16)",  # 지남 badge fill (stronger)
        "b_over_rule":    "rgba(238, 108, 96, 0.34)",  # 지남 badge 1px rule
        "alert":          "#f0877e",  # Overdue calendar day, 삭제
        "danger_hover":   "rgba(240, 135, 126, 0.10)",  # 삭제 hover fill
        "field":          "rgba(255, 255, 255, 0.04)",  # Dropdown / segmented track fill
        "field_border":   "rgba(255, 255, 255, 0.09)",  # Dropdown / segmented outline
        "seg_on":         "#2a2e34",  # Selected segment fill
    },
    "light": {
        "frame":          "#ffffff",  # Window fill behind both panels
        "frame_border":   "rgba(0, 0, 0, 0.14)",  # 1px window outline
        "side":           "#f6f6f7",  # Overview panel (one step quieter)
        "list":           "#ffffff",  # D-day list panel (primary)
        "bar":            "#f6f6f7",  # Selection action bar, dialog footer
        "text":           "#1b1c1f",  # Titles, project names, selected values
        "sub":            "#4f555c",  # Step names, toolbar icons, secondary text
        "faint":          "#686e76",  # Dates, counts, labels, resource icons
        "ghost":          "#b6bbc1",  # Separators “·”, zero values (decorative)
        "stat":           "#1b1c1f",  # Summary numeral for 7일 이내
        "line":           "rgba(0, 0, 0, 0.07)",  # Dividers, header rules, panel split
        "sep":            "rgba(0, 0, 0, 0.09)",  # Summary column separators, bar divider
        "hover":          "rgba(0, 0, 0, 0.045)",  # Hover on buttons and icon buttons
        "row_hover":      "rgba(0, 0, 0, 0.025)",  # Hover on list rows
        "item_hover":     "rgba(0, 0, 0, 0.035)",  # Hover on preview / upcoming entries
        "cell_hover":     "rgba(0, 0, 0, 0.045)",  # Hover on calendar days
        "select":         "rgba(0, 95, 184, 0.07)",  # Selected list row fill
        "accent":         "#005fb8",  # Checked checkbox, segmented focus
        "on_accent":      "#ffffff",  # Check mark on accent
        "accent_text":    "#005fb8",  # “N개 선택” and link-like text
        "mark":           "rgba(0, 0, 0, 0.28)",  # Row edge marker for calendar-selected date
        "check":          "rgba(0, 0, 0, 0.44)",  # Unchecked checkbox outline
        "check_hover":    "rgba(0, 0, 0, 0.62)",  # Unchecked outline on row hover
        "check_bg":       "#ffffff",  # Unchecked checkbox fill
        "track":          "rgba(0, 0, 0, 0.07)",  # Progress bar track (fill = project colour)
        "fill_opacity":   "0.9",  # Progress fill opacity
        "cal_day":        "#676d74",  # Day numeral, no steps
        "cal_event":      "#26292d",  # Day numeral with steps
        "cal_out":        "#c4c8cd",  # Days outside the month
        "cal_sel_bg":     "#1b1c1f",  # Selected day fill
        "cal_sel_fg":     "#ffffff",  # Selected day numeral
        "cal_today_fg":   "#1b1c1f",  # Today numeral
        "cal_today_ring": "rgba(0, 0, 0, 0.48)",  # Today 1px outline
        "sun":            "#a4544d",  # 일 header
        "sat":            "#4f6ea6",  # 토 header
        "dot_done":       "rgba(0, 0, 0, 0.35)",  # Hollow dot for finished steps
        "u_none":         "#686e76",  # 기한 없음 / 완료 처리?
        "u_relaxed":      "#2e7a4c",  # D-8 and later
        "u_coming":       "#946800",  # D-4 … D-7
        "u_near":         "#b4521c",  # D-1 … D-3
        "u_red":          "#c42b1c",  # D-DAY / 지남 as text, summary alerts
        "b_fg":           "#c42b1c",  # Badge text (D-DAY, 지남)
        "b_today_bg":     "rgba(196, 43, 28, 0.05)",  # D-DAY badge fill
        "b_today_rule":   "rgba(196, 43, 28, 0.24)",  # D-DAY badge 1px rule
        "b_over_bg":      "#fde7e9",  # 지남 badge fill (stronger)
        "b_over_rule":    "rgba(196, 43, 28, 0.28)",  # 지남 badge 1px rule
        "alert":          "#c42b1c",  # Overdue calendar day, 삭제
        "danger_hover":   "rgba(196, 43, 28, 0.07)",  # 삭제 hover fill
        "field":          "#ffffff",  # Dropdown / segmented track fill
        "field_border":   "rgba(0, 0, 0, 0.14)",  # Dropdown / segmented outline
        "seg_on":         "#ffffff",  # Selected segment fill
    },
}

# Project colour options (unchanged from ui/theme.py)
PROJECT_COLORS = ("#4F7CFF", "#2EB8A6", "#9B7BE8", "#E86A8A", "#D9A441", "#8A97A6")


def tokens_for(theme_id: str | None) -> dict[str, str]:
    """Return the token dict for a theme id; unknown ids fall back to the default."""
    tid = theme_id if theme_id in THEMES else DEFAULT_THEME
    t = dict(THEMES[tid])
    t["id"] = tid
    return t

