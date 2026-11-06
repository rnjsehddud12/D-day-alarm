"""펼친 목록. 패널이 열릴 때 만들고 닫으면 없앤다."""

from collections.abc import Collection

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QPalette
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from dday_alarm.ui import theme
from dday_alarm.ui.drop import dropped_items
from dday_alarm.ui.overlay import SCROLL_ROWS
from dday_alarm.ui.views import ProjectRowView
from dday_alarm.ui.widgets import (
    ICON_PLUS,
    ICON_SETTINGS,
    RESOURCE_ICONS,
    ClickableFrame,
    FitScrollArea,
    FlatButton,
    IconButton,
    ProgressBar,
    SelectBox,
    TextLabel,
    make_dday_badge,
)

DOT_SIZE = 8
PROGRESS_TEXT_WIDTH = 34


def make_dot(color: str, size: int = DOT_SIZE) -> QWidget:
    dot = QFrame()
    dot.setFixedSize(size, size)
    dot.setStyleSheet(f"background: {color}; border-radius: {size // 2}px")
    dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return dot


class ProjectRow(ClickableFrame):
    selection_toggled = Signal(bool)
    resource_clicked = Signal(str, QPoint)
    items_dropped = Signal(list, QPoint)

    def __init__(self, view: ProjectRowView, selected: bool) -> None:
        super().__init__(selected)
        self.view = view
        # 자식 위젯은 놓기를 받지 않으므로 행 어디에 놓아도 행이 받는다.
        self.setAcceptDrops(True)
        self.select_box = SelectBox(selected, theme.TEXT_SELECT_PROJECT.format(name=view.name))
        self.select_box.toggled.connect(self.selection_toggled)

        title_row = QHBoxLayout()
        title_row.setSpacing(7)
        title_row.addWidget(make_dot(view.color))
        title_row.addWidget(TextLabel(view.name, bold=True, elide=True), 1)
        title_row.addWidget(make_dday_badge(view.label, view.urgency))

        body = QVBoxLayout()
        body.setSpacing(4)
        body.addLayout(title_row)
        if view.progress is not None:
            bar_row = QHBoxLayout()
            bar_row.setSpacing(8)
            bar_row.addWidget(ProgressBar(view.progress.fraction, view.color), 1)
            text = TextLabel(
                view.progress.text,
                11,
                theme.OVERLAY_MUTED_COLOR,
                family=theme.dday_font_family(view.progress.text),
            )
            text.setMinimumWidth(PROGRESS_TEXT_WIDTH)
            text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            bar_row.addWidget(text)
            body.addLayout(bar_row)

        line_row = QHBoxLayout()
        line_row.setSpacing(2)
        line_row.addWidget(TextLabel(view.line, 12, theme.OVERLAY_MUTED_COLOR, elide=True), 1)
        for group in view.groups:
            button = IconButton(RESOURCE_ICONS[group.resource_type], group.tooltip, group.count)
            button.setProperty("resource_type", group.resource_type.value)
            button.clicked.connect(lambda _=False, b=button: self._on_icon_clicked(b))
            line_row.addWidget(button)
        body.addLayout(line_row)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 6, 8, 6)
        layout.setSpacing(4)
        layout.addWidget(self.select_box, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(body, 1)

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


class ExpandedList(QWidget):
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

    def __init__(self, rows: tuple[ProjectRowView, ...], selected: Collection[str]) -> None:
        super().__init__()
        self.rows = rows
        self.selected = selected
        self.setBackgroundRole(QPalette.ColorRole.NoRole)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._build_header())

        container = QWidget()
        self.row_widgets: list[ProjectRow] = []
        row_layout = QVBoxLayout(container)
        row_layout.setContentsMargins(6, 0, 6, 6)
        row_layout.setSpacing(2)
        for view in rows:
            row_layout.addWidget(self._build_row(view))
        row_layout.addStretch(1)
        self.scroll = FitScrollArea(container, max_items=SCROLL_ROWS)
        layout.addWidget(self.scroll, 1)

        if selected:
            layout.addWidget(self._build_action_bar())

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setContentsMargins(14, 8, 8, 4)
        if self.selected:
            header.addWidget(
                TextLabel(
                    theme.TEXT_SELECTED_COUNT.format(count=len(self.selected)),
                    12,
                    theme.OVERLAY_ADD_COLOR,
                    bold=True,
                )
            )
            header.addStretch(1)
            if len(self.selected) < len(self.rows):
                self.select_all_button = FlatButton(theme.TEXT_SELECT_ALL)
                self.select_all_button.clicked.connect(self.select_all_clicked)
                header.addWidget(self.select_all_button)
            self.clear_selection_button = FlatButton(theme.TEXT_CLEAR_SELECTION)
            self.clear_selection_button.clicked.connect(self.clear_selection_clicked)
            header.addWidget(self.clear_selection_button)
            return header
        header.addWidget(
            TextLabel(
                theme.TEXT_ACTIVE_COUNT.format(count=len(self.rows)),
                12,
                theme.OVERLAY_MUTED_COLOR,
            )
        )
        header.addStretch(1)
        self.new_project_button = IconButton(ICON_PLUS, theme.TEXT_NEW_PROJECT)
        self.new_project_button.clicked.connect(self.new_project_clicked)
        header.addWidget(self.new_project_button)
        self.settings_button = IconButton(ICON_SETTINGS, theme.TEXT_SETTINGS)
        self.settings_button.clicked.connect(self.settings_clicked)
        header.addWidget(self.settings_button)
        return header

    def _build_row(self, view: ProjectRowView) -> ProjectRow:
        project_id = view.project_id
        row = ProjectRow(view, project_id in self.selected)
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
        self.row_widgets.append(row)
        return row

    def _build_action_bar(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(
            f"QFrame {{ background: {theme.PANEL_BAR_COLOR}; border-bottom-left-radius: 14px;"
            " border-bottom-right-radius: 14px }"
        )
        self.complete_steps_button = FlatButton(
            theme.TEXT_COMPLETE_STEP, border=theme.PANEL_BUTTON_BORDER
        )
        self.complete_steps_button.setToolTip(theme.TEXT_COMPLETE_STEP_HINT)
        selected_rows = [row for row in self.rows if row.project_id in self.selected]
        self.complete_steps_button.setEnabled(any(row.has_current_step for row in selected_rows))
        self.complete_steps_button.clicked.connect(self.complete_steps_clicked)
        self.complete_projects_button = FlatButton(
            theme.TEXT_COMPLETE_PROJECT, border=theme.PANEL_BUTTON_BORDER
        )
        self.complete_projects_button.setToolTip(theme.TEXT_COMPLETE_PROJECT_HINT)
        self.complete_projects_button.clicked.connect(self.complete_projects_clicked)
        self.delete_button = FlatButton(
            theme.TEXT_DELETE, theme.DIALOG_ERROR_COLOR, theme.DIALOG_ERROR_COLOR
        )
        self.delete_button.clicked.connect(self.delete_clicked)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(self.complete_steps_button, 1)
        layout.addWidget(self.complete_projects_button, 1)
        layout.addWidget(self.delete_button, 1)
        return bar
