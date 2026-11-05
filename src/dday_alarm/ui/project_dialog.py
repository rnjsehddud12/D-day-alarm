"""프로젝트 추가/수정 창. 열 때 만들고 닫으면 없애서 평소에는 자원을 쓰지 않는다."""

from dataclasses import replace

from PySide6.QtCore import QDate, QDir, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.logic import (
    DEFAULT_DUE_TIME,
    DEFAULT_MILESTONE_TITLE,
    ProjectInput,
    default_resource_label,
    due_from_local,
    edit_target_milestone,
    new_resource,
    normalize_url,
)
from dday_alarm.models import Project, Resource, ResourceType
from dday_alarm.ui import theme

DIALOG_WIDTH = 520
RESOURCE_ROW_HEIGHT = 34
MAX_VISIBLE_RESOURCE_ROWS = 5
REMOVE_BUTTON_SIZE = 26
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
        form.addRow(theme.TEXT_RESOURCES, self._build_resource_section(project))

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

    def _build_resource_section(self, project: Project | None) -> QVBoxLayout:
        # 복사본을 고친다. 취소하면 원본 프로젝트는 그대로다.
        self._resources: list[Resource] = [replace(r) for r in project.resources] if project else []

        self._resource_rows = QVBoxLayout()
        self._resource_rows.setContentsMargins(0, 0, 0, 0)
        container = QWidget()
        container.setLayout(self._resource_rows)
        self._resource_scroll = QScrollArea(widgetResizable=True)
        self._resource_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._resource_scroll.setWidget(container)

        self.pick_folder_button = QPushButton(theme.TEXT_PICK_FOLDER, autoDefault=False)
        self.pick_folder_button.clicked.connect(self._on_pick_folder)
        self.pick_file_button = QPushButton(theme.TEXT_PICK_FILE, autoDefault=False)
        self.pick_file_button.clicked.connect(self._on_pick_file)
        self.link_edit = QLineEdit()
        self.link_edit.setPlaceholderText(theme.TEXT_LINK_PLACEHOLDER)
        self.link_edit.textEdited.connect(self._clear_link_error)
        self.add_link_button = QPushButton(theme.TEXT_ADD_LINK, autoDefault=False)
        self.add_link_button.clicked.connect(self._add_link_from_field)
        self.link_error_label = QLabel()
        self.link_error_label.setStyleSheet(f"color: {theme.DIALOG_ERROR_COLOR}")
        self.link_error_label.hide()

        add_row = QHBoxLayout()
        add_row.addWidget(self.pick_folder_button)
        add_row.addWidget(self.pick_file_button)
        add_row.addWidget(self.link_edit, 1)
        add_row.addWidget(self.add_link_button)

        section = QVBoxLayout()
        section.addWidget(self._resource_scroll)
        section.addLayout(add_row)
        section.addWidget(self.link_error_label)
        self._rebuild_resource_rows()
        return section

    def _rebuild_resource_rows(self) -> None:
        while self._resource_rows.count():
            self._resource_rows.takeAt(0).widget().deleteLater()
        for resource in self._resources:
            self._resource_rows.addWidget(self._make_resource_row(resource))
        visible = min(len(self._resources), MAX_VISIBLE_RESOURCE_ROWS)
        self._resource_scroll.setFixedHeight(visible * RESOURCE_ROW_HEIGHT)
        self._resource_scroll.setVisible(bool(self._resources))

    def _make_resource_row(self, resource: Resource) -> QWidget:
        kind = QLabel(theme.RESOURCE_TYPE_NAMES[resource.type])
        label = QLineEdit(resource.label)
        label.setAccessibleName(theme.TEXT_RESOURCE_LABEL)
        label.setToolTip(resource.target)
        label.textEdited.connect(lambda text: self._set_resource_label(resource.id, text))
        remove = QPushButton("×", autoDefault=False)
        remove.setFixedSize(REMOVE_BUTTON_SIZE, REMOVE_BUTTON_SIZE)
        remove.setAccessibleName(theme.TEXT_RESOURCE_REMOVE)
        remove.setToolTip(theme.TEXT_RESOURCE_REMOVE)
        remove.clicked.connect(lambda: self._remove_resource(resource.id))

        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(kind)
        layout.addWidget(label, 1)
        layout.addWidget(remove)
        return row

    def _set_resource_label(self, resource_id: str, text: str) -> None:
        for index, resource in enumerate(self._resources):
            if resource.id == resource_id:
                self._resources[index] = replace(resource, label=text)

    def _remove_resource(self, resource_id: str) -> None:
        self._resources = [item for item in self._resources if item.id != resource_id]
        self._rebuild_resource_rows()

    def _add_resource(self, resource_type: ResourceType, target: str) -> None:
        already_added = any(
            item.type is resource_type and item.target == target for item in self._resources
        )
        if not already_added:
            self._resources.append(new_resource(resource_type, target))
            self._rebuild_resource_rows()

    def _choose_folder(self) -> str:
        return QFileDialog.getExistingDirectory(self, theme.TEXT_PICK_FOLDER)

    def _choose_file(self) -> str:
        return QFileDialog.getOpenFileName(self, theme.TEXT_PICK_FILE)[0]

    def _on_pick_folder(self) -> None:
        path = self._choose_folder()
        if path:
            self._add_resource(ResourceType.FOLDER, QDir.toNativeSeparators(path))

    def _on_pick_file(self) -> None:
        path = self._choose_file()
        if path:
            self._add_resource(ResourceType.FILE, QDir.toNativeSeparators(path))

    def _add_link_from_field(self) -> bool:
        """입력 칸의 링크를 추가한다. 칸이 비어 있으면 할 일이 없으므로 True."""
        text = self.link_edit.text()
        if not text.strip():
            return True
        url = normalize_url(text)
        if url is None:
            self.link_error_label.setText(theme.TEXT_LINK_INVALID)
            self.link_error_label.show()
            self.link_edit.setFocus(Qt.FocusReason.OtherFocusReason)
            return False
        self._add_resource(ResourceType.URL, url)
        self.link_edit.clear()
        self._clear_link_error()
        return True

    def _clear_link_error(self) -> None:
        self.link_error_label.hide()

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
        # 링크를 입력만 하고 추가를 누르지 않았어도 잃어버리지 않게 한다.
        if self._add_link_from_field():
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
            resources=tuple(self._resources_with_labels()),
        )

    def _resources_with_labels(self) -> list[Resource]:
        return [
            resource
            if resource.label.strip()
            else replace(resource, label=default_resource_label(resource.type, resource.target))
            for resource in self._resources
        ]
