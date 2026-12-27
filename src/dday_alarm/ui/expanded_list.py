"""펼친 목록. 패널이 열릴 때 만들고 닫으면 없앤다."""

from collections.abc import Collection
from datetime import date

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QEnterEvent,
    QPainter,
    QPaintEvent,
    QPalette,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from dday_alarm.ui import theme
from dday_alarm.ui.dday import BADGE_PADDING, baseline, make_font
from dday_alarm.ui.drop import dropped_items
from dday_alarm.ui.overlay import SCROLL_ROWS
from dday_alarm.ui.overview_panel import HEADER_HEIGHT, CalendarState, OverviewPanel
from dday_alarm.ui.step_preview import StepPreview
from dday_alarm.ui.style import qcolor
from dday_alarm.ui.views import ListView, ProjectRowView, entries_on
from dday_alarm.ui.widgets import (
    ICON_PLUS,
    ICON_SETTINGS,
    RESOURCE_ICONS,
    ClickableFrame,
    DdayBadge,
    FitScrollArea,
    FlatButton,
    IconButton,
    ProgressBar,
    SelectBox,
    TextLabel,
)

DOT_SIZE = 8
MIN_HEIGHT = 562  # 달력과 다가오는 일정이 들어가는 높이. 프로젝트가 적어도 줄어들지 않는다.
WINDOW_BORDER = 1
ROW_PADDING_X = 14
ROW_PADDING_Y = 11
LINE_HEIGHT = 20
PROGRESS_HEIGHT = 12
TEXT_INDENT = DOT_SIZE + 10  # 색 점 다음에 이름이 시작하는 위치
STATUS_WIDTH = 76
ACTION_BAR_HEIGHT = 44
RESOURCE_BUTTON_SIZE = QSize(22, 20)
RESOURCE_ICON_SIZE = 14
PREVIEW_DELAY_MS = 120  # 지나가기만 할 때는 뜨지 않게 한다.


def make_dot(color: str, size: int = DOT_SIZE) -> QWidget:
    dot = QFrame()
    dot.setFixedSize(size, size)
    dot.setStyleSheet(f"background: {color}; border-radius: {size // 2}px")
    dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return dot


class StepLine(QWidget):
    """현재 단계와 마감 한 줄. 이름과 날짜의 색이 달라서 직접 그린다.

    누르기는 처리하지 않으므로 행이 받는다.
    """

    hover_changed = Signal(bool)

    def __init__(self, view: ProjectRowView) -> None:
        super().__init__()
        self._view = view
        self.setFixedHeight(LINE_HEIGHT)
        self.setAccessibleName(view.line)
        self.setAccessibleDescription(
            ", ".join(f"{step.day} {step.title} {step.label}" for step in view.upcoming)
        )

    def enterEvent(self, _event: QEnterEvent) -> None:
        self.update()
        self.hover_changed.emit(True)

    def leaveEvent(self, _event: QEvent) -> None:
        self.update()
        self.hover_changed.emit(False)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        font = make_font(12)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        base = baseline(font, self.height() / 2)
        if not self._view.step:
            parts = [(self._view.line, "faint")]
        else:
            # 더 볼 것이 있을 때만 밝아져서 미리보기가 있다는 것을 알린다.
            active = self.underMouse() and self._view.upcoming
            parts = [
                (self._view.step, "text" if active else "sub"),
                ("  ·  ", "ghost"),
                (self._view.due, "sub" if active else "faint"),
            ]
        x = 0
        for text, token in parts:
            shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, self.width() - x)
            painter.setPen(qcolor(token))
            painter.drawText(QPointF(x, base), shown)
            x += metrics.horizontalAdvance(shown)
            if shown != text:
                return


class ProjectRow(ClickableFrame):
    selection_toggled = Signal(bool)
    resource_clicked = Signal(str, QPoint)
    items_dropped = Signal(list, QPoint)

    def __init__(self, view: ProjectRowView, selected: bool, first: bool) -> None:
        super().__init__(selected)
        self.view = view
        self._first = first
        self._marked = False
        # 자식 위젯은 놓기를 받지 않으므로 행 어디에 놓아도 행이 받는다.
        self.setAcceptDrops(True)
        self.select_box = SelectBox(selected, theme.TEXT_SELECT_PROJECT.format(name=view.name))
        self.select_box.toggled.connect(self.selection_toggled)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(make_dot(view.color))
        name = TextLabel(view.name, bold=True, elide=True)
        name.setFixedHeight(LINE_HEIGHT)
        title_row.addWidget(name, 1)
        title_row.addWidget(DdayBadge(view.label, view.urgency))

        body = QVBoxLayout()
        body.setSpacing(0)
        body.addLayout(title_row)
        if view.progress is None:
            body.addSpacing(2)
        else:
            body.addSpacing(8)
            body.addLayout(self._build_progress())
            body.addSpacing(3)

        line_row = QHBoxLayout()
        line_row.setContentsMargins(TEXT_INDENT, 0, 2, 0)
        line_row.setSpacing(1)
        self.step_line = StepLine(view)
        line_row.addWidget(self.step_line, 1)
        for group in view.groups:
            button = IconButton(
                RESOURCE_ICONS[group.resource_type],
                group.tooltip,
                group.count,
                "faint",
                RESOURCE_BUTTON_SIZE,
                RESOURCE_ICON_SIZE,
            )
            button.setProperty("resource_type", group.resource_type.value)
            button.clicked.connect(lambda _=False, b=button: self._on_icon_clicked(b))
            line_row.addWidget(button)
        body.addLayout(line_row)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(ROW_PADDING_X - 4, 0, ROW_PADDING_X, 0)
        layout.setSpacing(6)
        box = QVBoxLayout()
        box.setContentsMargins(0, 7, 0, 0)
        box.addWidget(self.select_box)
        box.addStretch(1)
        body.setContentsMargins(0, ROW_PADDING_Y, 0, ROW_PADDING_Y)
        layout.addLayout(box)
        layout.addLayout(body, 1)

    def _build_progress(self) -> QHBoxLayout:
        view = self.view
        text = TextLabel(
            view.progress.text, 11, "faint", family=theme.dday_font_family(view.progress.text)
        )
        text.setFixedSize(STATUS_WIDTH - BADGE_PADDING, PROGRESS_HEIGHT)
        text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row = QHBoxLayout()
        row.setContentsMargins(TEXT_INDENT, 0, BADGE_PADDING, 0)
        row.setSpacing(10)
        row.addWidget(ProgressBar(view.progress.fraction, view.color), 1)
        row.addWidget(text)
        return row

    def is_marked(self) -> bool:
        return self._marked

    def set_marked(self, marked: bool) -> None:
        """달력에서 고른 날에 마감이 있는 프로젝트를 왼쪽 띠로 알린다."""
        if marked != self._marked:
            self._marked = marked
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._selected or self._drop_target:
            painter.fillRect(self.rect(), qcolor("select"))
        elif self.underMouse():
            painter.fillRect(self.rect(), qcolor("row_hover"))
        if not self._first:
            left = ROW_PADDING_X + 30 + TEXT_INDENT
            painter.fillRect(QRectF(left, 0, self.width() - left, 1), qcolor("line"))
        if self._marked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor("mark"))
            painter.drawRoundedRect(QRectF(0, 12, 2, self.height() - 24), 1, 1)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if dropped_items(event.mimeData()):
            event.acceptProposedAction()
            self.set_drop_target(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:
        self.set_drop_target(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self.set_drop_target(False)
        items = dropped_items(event.mimeData())
        if items:
            event.acceptProposedAction()
            self.items_dropped.emit(items, self.mapToGlobal(event.position().toPoint()))

    def _on_icon_clicked(self, button: IconButton) -> None:
        center = button.rect().center()
        self.resource_clicked.emit(button.property("resource_type"), button.mapToGlobal(center))


def make_line() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.color('line')}")
    return line


class ExpandedList(QWidget):
    """왼쪽 개요와 오른쪽 프로젝트 목록."""

    project_clicked = Signal(str)
    project_context_requested = Signal(str, QPoint)
    resource_clicked = Signal(str, str, QPoint)
    resources_dropped = Signal(str, list, QPoint)
    new_project_clicked = Signal()
    settings_clicked = Signal()
    selection_toggled = Signal(str, bool)
    select_all_clicked = Signal()
    clear_selection_clicked = Signal()
    complete_steps_clicked = Signal()
    complete_projects_clicked = Signal()
    delete_clicked = Signal()

    def __init__(self, view: ListView, selected: Collection[str], calendar: CalendarState) -> None:
        super().__init__()
        self.rows = view.rows
        self.selected = selected
        self.setBackgroundRole(QPalette.ColorRole.NoRole)

        self.overview = OverviewPanel(view.overview, calendar)
        self.overview.date_selected.connect(self._mark_rows)
        self.overview.entry_clicked.connect(self.project_clicked)
        columns = QHBoxLayout(self)
        columns.setContentsMargins(WINDOW_BORDER, WINDOW_BORDER, WINDOW_BORDER, WINDOW_BORDER)
        columns.setSpacing(0)
        columns.addWidget(self.overview)
        layout = QVBoxLayout()
        layout.setSpacing(0)
        columns.addLayout(layout, 1)
        layout.addWidget(self._build_header())
        layout.addWidget(make_line())

        self.preview = StepPreview(self)
        self._preview_row: ProjectRow | None = None
        self.preview_timer = QTimer(self, singleShot=True, interval=PREVIEW_DELAY_MS)
        self.preview_timer.timeout.connect(self._show_preview)

        container = QWidget()
        self.row_widgets: list[ProjectRow] = []
        row_layout = QVBoxLayout(container)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(0)
        for row in view.rows:
            row_layout.addWidget(self._build_row(row))
        row_layout.addStretch(1)
        self.scroll = FitScrollArea(container, max_items=SCROLL_ROWS)
        layout.addWidget(self.scroll, 1)
        # 스크롤하면 줄은 움직이는데 미리보기는 제자리에 남는다.
        self.scroll.verticalScrollBar().valueChanged.connect(self._hide_preview)

        if selected:
            layout.addWidget(self._build_action_bar())
        self._mark_rows(self.overview.selected)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(hint.width(), max(hint.height(), MIN_HEIGHT))

    def _on_step_hovered(self, row: ProjectRow, hovered: bool) -> None:
        if hovered and row.view.upcoming:
            self._preview_row = row
            self.preview_timer.start()
        else:
            self._hide_preview()

    def _show_preview(self) -> None:
        self.preview.show_for(self._preview_row.view, self._preview_row.step_line)

    def _hide_preview(self) -> None:
        self.preview_timer.stop()
        self.preview.fade_out()

    def _mark_rows(self, day: date) -> None:
        due_ids = {entry.project_id for entry in entries_on(self.overview.view, day)}
        for row in self.row_widgets:
            row.set_marked(row.view.project_id in due_ids)

    def _build_header(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(HEADER_HEIGHT - 1)
        header = QHBoxLayout(bar)
        header.setContentsMargins(ROW_PADDING_X, 0, 7, 0)
        header.setSpacing(2)
        if self.selected:
            count = theme.TEXT_SELECTED_COUNT.format(count=len(self.selected))
            header.addWidget(TextLabel(count, 12, "accent_text", bold=True))
            header.addSpacing(6)
            if len(self.selected) < len(self.rows):
                self.select_all_button = FlatButton(theme.TEXT_SELECT_ALL, "sub")
                self.select_all_button.clicked.connect(self.select_all_clicked)
                header.addWidget(self.select_all_button)
            self.clear_selection_button = FlatButton(theme.TEXT_CLEAR_SELECTION, "sub")
            self.clear_selection_button.clicked.connect(self.clear_selection_clicked)
            header.addWidget(self.clear_selection_button)
        else:
            header.addWidget(TextLabel(theme.TEXT_ACTIVE, 13, bold=True))
            header.addSpacing(5)
            count = str(len(self.rows))
            header.addWidget(TextLabel(count, 12, "faint", family=theme.FONT_FAMILY_DDAY))
        header.addStretch(1)
        self.new_project_button = IconButton(ICON_PLUS, theme.TEXT_NEW_PROJECT)
        self.new_project_button.clicked.connect(self.new_project_clicked)
        header.addWidget(self.new_project_button)
        self.settings_button = IconButton(ICON_SETTINGS, theme.TEXT_SETTINGS)
        self.settings_button.clicked.connect(self.settings_clicked)
        header.addWidget(self.settings_button)
        return bar

    def _build_row(self, view: ProjectRowView) -> ProjectRow:
        project_id = view.project_id
        row = ProjectRow(view, project_id in self.selected, first=not self.row_widgets)
        row.clicked.connect(lambda: self.project_clicked.emit(project_id))
        row.context_requested.connect(
            lambda position: self.project_context_requested.emit(project_id, position)
        )
        row.selection_toggled.connect(
            lambda checked: self.selection_toggled.emit(project_id, checked)
        )
        row.resource_clicked.connect(
            lambda kind, position: self.resource_clicked.emit(project_id, kind, position)
        )
        row.items_dropped.connect(
            lambda items, position: self.resources_dropped.emit(project_id, items, position)
        )
        row.step_line.hover_changed.connect(lambda hovered: self._on_step_hovered(row, hovered))
        self.row_widgets.append(row)
        return row

    def _build_action_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("actions")
        bar.setFixedHeight(ACTION_BAR_HEIGHT)
        bar.setStyleSheet(
            f"QFrame#actions {{ background: {theme.color('bar')};"
            f" border-top: 1px solid {theme.color('line')}; border-bottom-right-radius: 7px }}"
        )
        self.complete_steps_button = FlatButton(theme.TEXT_COMPLETE_STEP)
        self.complete_steps_button.setToolTip(theme.TEXT_COMPLETE_STEP_HINT)
        selected_rows = [row for row in self.rows if row.project_id in self.selected]
        self.complete_steps_button.setEnabled(any(row.has_current_step for row in selected_rows))
        self.complete_steps_button.clicked.connect(self.complete_steps_clicked)
        self.complete_projects_button = FlatButton(theme.TEXT_COMPLETE_PROJECT)
        self.complete_projects_button.setToolTip(theme.TEXT_COMPLETE_PROJECT_HINT)
        self.complete_projects_button.clicked.connect(self.complete_projects_clicked)
        self.delete_button = FlatButton(theme.TEXT_DELETE, "alert")
        self.delete_button.clicked.connect(self.delete_clicked)
        divider = QFrame()
        divider.setFixedSize(1, 16)
        divider.setStyleSheet(f"background: {theme.color('sep')}")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(4)
        layout.addStretch(1)
        layout.addWidget(self.complete_steps_button)
        layout.addWidget(self.complete_projects_button)
        layout.addWidget(divider)
        layout.addWidget(self.delete_button)
        return bar
