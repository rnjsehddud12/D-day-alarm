"""프로젝트 추가/수정 창. 열 때 만들고 닫으면 없애서 평소에는 자원을 쓰지 않는다."""

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.logic import (
    DEFAULT_DUE_TIME,
    DEFAULT_MILESTONE_TITLE,
    ProjectInput,
    due_from_local,
    edit_target_milestone,
)
from dday_alarm.models import Project
from dday_alarm.ui import theme

DIALOG_WIDTH = 420
SWATCH_SIZE = 24
DATE_FORMAT = "yyyy-MM-dd"
TIME_FORMAT = "HH:mm"


class ProjectDialog(QDialog):
    def __init__(self, project: Project | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_EDIT_PROJECT if project else theme.TEXT_NEW_PROJECT)
        self.setMinimumWidth(DIALOG_WIDTH)
        target = edit_target_milestone(project) if project else None

        self.name_edit = QLineEdit(project.name if project else "")
        self.name_edit.setPlaceholderText(theme.TEXT_FIELD_NAME_PLACEHOLDER)
        self.name_edit.textEdited.connect(self._clear_error)
        self.error_label = QLabel()
        self.error_label.setStyleSheet(f"color: {theme.DIALOG_ERROR_COLOR}")
        self.error_label.hide()

        self.color_group = QButtonGroup(self)
        color_row = self._build_color_row(project.color if project else None)

        self.title_edit = QLineEdit(target.title if target else DEFAULT_MILESTONE_TITLE)

        # 새 프로젝트는 마감일이 있는 쪽을 기본으로 한다.
        self.has_due_check = QCheckBox(theme.TEXT_HAS_DUE)
        self.has_due_check.setStyleSheet(theme.CHECKBOX_STYLE)
        self.has_due_check.setChecked(project is None or target is not None)
        # 마일스톤이 여러 개면 하나만 지워도 D-day가 다른 단계로 넘어가므로 v0.2 편집 UI에 맡긴다.
        self.has_due_check.setEnabled(project is None or len(project.milestones) <= 1)

        self.date_edit = QDateEdit(calendarPopup=True, displayFormat=DATE_FORMAT)
        self.time_edit = QTimeEdit(displayFormat=TIME_FORMAT)
        if target is not None:
            local_due = target.due.astimezone()
            self.date_edit.setDate(local_due.date())
            self.time_edit.setTime(local_due.time())
        else:
            self.date_edit.setDate(QDate.currentDate())
            self.time_edit.setTime(DEFAULT_DUE_TIME)
        self.has_due_check.toggled.connect(self._sync_due_enabled)
        self._sync_due_enabled(self.has_due_check.isChecked())

        due_row = QHBoxLayout()
        due_row.addWidget(self.has_due_check)
        due_row.addWidget(self.date_edit, 1)
        due_row.addWidget(self.time_edit)

        form = QFormLayout()
        form.addRow(theme.TEXT_FIELD_NAME, self.name_edit)
        form.addRow("", self.error_label)
        form.addRow(theme.TEXT_FIELD_COLOR, color_row)
        form.addRow(theme.TEXT_FIELD_MILESTONE, self.title_edit)
        form.addRow(theme.TEXT_FIELD_DUE, due_row)

        self.cancel_button = QPushButton(theme.TEXT_CANCEL)
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton(theme.TEXT_SAVE, default=True)
        self.save_button.clicked.connect(self._on_save)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)

    def _build_color_row(self, current: str | None) -> QHBoxLayout:
        colors = list(theme.PROJECT_COLORS)
        # 직접 고친 파일의 색도 저장할 때 바뀌지 않도록 선택지에 넣는다.
        if current is not None and all(hex_color != current for hex_color, _ in colors):
            colors.append((current, theme.TEXT_COLOR_CUSTOM))
        row = QHBoxLayout()
        for hex_color, name in colors:
            button = QPushButton(checkable=True)
            button.setFixedSize(SWATCH_SIZE, SWATCH_SIZE)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setProperty("hex_color", hex_color)
            shape = f"border-radius: {SWATCH_SIZE // 2}px"
            button.setStyleSheet(
                f"QPushButton {{ background: {hex_color}; border: none; {shape} }}"
                f"QPushButton:checked {{ border: 2px solid {theme.SWATCH_RING_COLOR} }}"
            )
            self.color_group.addButton(button)
            row.addWidget(button)
            button.setChecked(hex_color == (current or colors[0][0]))
        row.addStretch(1)
        return row

    def _sync_due_enabled(self, enabled: bool) -> None:
        self.date_edit.setEnabled(enabled)
        self.time_edit.setEnabled(enabled)

    def _clear_error(self) -> None:
        self.error_label.hide()

    def _on_save(self) -> None:
        if not self.name_edit.text().strip():
            self.error_label.setText(theme.TEXT_NAME_REQUIRED)
            self.error_label.show()
            self.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self.accept()

    def values(self) -> ProjectInput:
        due = None
        if self.has_due_check.isChecked():
            due = due_from_local(self.date_edit.date().toPython(), self.time_edit.time().toPython())
        return ProjectInput(
            name=self.name_edit.text().strip(),
            color=self.color_group.checkedButton().property("hex_color"),
            milestone_title=self.title_edit.text().strip() or DEFAULT_MILESTONE_TITLE,
            due=due,
        )
