"""프로젝트 추가/수정 창. 열 때 만들고 닫으면 없애서 평소에는 자원을 쓰지 않는다."""

from dataclasses import replace
from datetime import date, time

from PySide6.QtCore import QDate, QDir, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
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
    MilestoneInput,
    ProjectInput,
    default_resource_label,
    due_from_local,
    has_due_time,
    new_resource,
    normalize_url,
    sorted_milestones,
)
from dday_alarm.models import Category, Milestone, MilestoneKind, Project, Resource, ResourceType
from dday_alarm.templates import Template, template_milestones
from dday_alarm.ui import theme
from dday_alarm.ui.dday import make_font
from dday_alarm.ui.style import dialog_stylesheet
from dday_alarm.ui.widgets import CheckBox

DIALOG_WIDTH = 760
FONT_SIZE = 13
ROW_HEIGHT = 34
MAX_VISIBLE_ROWS = 5
REMOVE_BUTTON_SIZE = 26
SWATCH_SIZE = 24
DATE_FORMAT = "yyyy-MM-dd"
TIME_FORMAT = "HH:mm"
START_TIME = time(0, 0)  # 시각을 켰을 때 처음 보이는 값


class MilestoneRow(QWidget):
    """단계 한 줄: 종류, 이름, 날짜, 시각, 자동 완료, 삭제 버튼."""

    def __init__(
        self,
        milestone: Milestone | None = None,
        parent: QWidget | None = None,
        is_new: bool = False,
    ) -> None:
        super().__init__(parent)
        # 템플릿에서 만든 줄은 아직 저장된 마일스톤이 아니므로 id가 없다.
        self.milestone_id = milestone.id if milestone and not is_new else None

        self.kind_combo = QComboBox()
        for kind, name in theme.MILESTONE_KIND_NAMES.items():
            self.kind_combo.addItem(name, kind.value)
        self.kind_combo.setAccessibleName(theme.TEXT_MILESTONE_KIND)
        self.title_edit = QLineEdit(milestone.title if milestone else DEFAULT_MILESTONE_TITLE)
        self.title_edit.setAccessibleName(theme.TEXT_FIELD_MILESTONE)
        self.date_edit = QDateEdit(calendarPopup=True, displayFormat=DATE_FORMAT)
        self.time_check = CheckBox(theme.TEXT_MILESTONE_HAS_TIME)
        self.time_check.setToolTip(theme.TEXT_MILESTONE_HAS_TIME_HINT)
        self.time_edit = QTimeEdit(displayFormat=TIME_FORMAT)
        # 59분에서 올리면 00분, 23시에서 올리면 00시로 돈다.
        self.time_edit.setWrapping(True)
        # 꺼도 자리를 비워 두어 줄마다 날짜 칸이 어긋나지 않게 한다.
        policy = self.time_edit.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.time_edit.setSizePolicy(policy)
        self.auto_check = CheckBox(theme.TEXT_MILESTONE_AUTO)
        self.auto_check.setToolTip(theme.TEXT_MILESTONE_AUTO_HINT)
        self.auto_check.setChecked(milestone is not None and milestone.auto_done)
        self.remove_button = QPushButton("×", autoDefault=False)
        self.remove_button.setFixedSize(REMOVE_BUTTON_SIZE, REMOVE_BUTTON_SIZE)
        self.remove_button.setAccessibleName(theme.TEXT_MILESTONE_REMOVE)
        self.remove_button.setToolTip(theme.TEXT_MILESTONE_REMOVE)

        has_time = False
        self.time_edit.setTime(START_TIME)
        if milestone is not None:
            self.set_kind(milestone.kind)
            local_due = milestone.due.astimezone()
            self.date_edit.setDate(local_due.date())
            has_time = has_due_time(milestone.due)
            if has_time:
                self.time_edit.setTime(local_due.time())
        else:
            self.set_kind(MilestoneKind.GOAL)
            self.date_edit.setDate(QDate.currentDate())
        self.time_check.setChecked(has_time)
        self.time_edit.setVisible(has_time)
        self.time_check.toggled.connect(self.time_edit.setVisible)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.kind_combo)
        layout.addWidget(self.title_edit, 1)
        layout.addWidget(self.date_edit)
        layout.addWidget(self.time_check)
        layout.addWidget(self.time_edit)
        layout.addWidget(self.auto_check)
        layout.addWidget(self.remove_button)

    def kind(self) -> MilestoneKind:
        return MilestoneKind(self.kind_combo.currentData())

    def set_kind(self, kind: MilestoneKind) -> None:
        self.kind_combo.setCurrentIndex(self.kind_combo.findData(kind.value))

    def due_time(self) -> time:
        """시각을 끄면 날짜만 정한 것이므로 그날 끝을 마감으로 본다."""
        if not self.time_check.isChecked():
            return DEFAULT_DUE_TIME
        return self.time_edit.time().toPython()

    def value(self) -> MilestoneInput:
        return MilestoneInput(
            title=self.title_edit.text().strip() or DEFAULT_MILESTONE_TITLE,
            due=due_from_local(self.date_edit.date().toPython(), self.due_time()),
            kind=self.kind(),
            id=self.milestone_id,
            auto_done=self.auto_check.isChecked(),
        )


def _make_scroll_list() -> tuple[QScrollArea, QVBoxLayout]:
    rows = QVBoxLayout()
    rows.setContentsMargins(0, 0, 0, 0)
    container = QWidget()
    container.setLayout(rows)
    scroll = QScrollArea(widgetResizable=True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(container)
    return scroll, rows


def _fit_scroll(scroll: QScrollArea, count: int) -> None:
    scroll.setFixedHeight(min(count, MAX_VISIBLE_ROWS) * ROW_HEIGHT)
    scroll.setVisible(count > 0)


class ProjectDialog(QDialog):
    def __init__(
        self,
        project: Project | None = None,
        parent: QWidget | None = None,
        templates: list[Template] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_EDIT_PROJECT if project else theme.TEXT_NEW_PROJECT)
        self.setMinimumWidth(DIALOG_WIDTH)
        self.setFont(make_font(FONT_SIZE))
        self.setStyleSheet(dialog_stylesheet())
        self._templates = templates or []
        self.category_combo = QComboBox()
        for category, name in theme.CATEGORY_NAMES.items():
            self.category_combo.addItem(name, category.value)
        self.category_combo.setAccessibleName(theme.TEXT_FIELD_CATEGORY)
        self._set_category(project.category if project else Category.GENERAL)

        self.name_edit = QLineEdit(project.name if project else "")
        self.name_edit.setPlaceholderText(theme.TEXT_FIELD_NAME_PLACEHOLDER)
        self.name_edit.textEdited.connect(self._clear_error)
        self.error_label = QLabel()
        self.error_label.setProperty("tone", "danger")
        self.error_label.hide()

        self.color_group = QButtonGroup(self)
        color_row = self._build_color_row(project.color if project else None)

        form = QFormLayout()
        # 템플릿은 새 프로젝트를 만들 때만 고른다. 수정 중에 고르면 기존 단계를 덮어쓴다.
        if project is None and self._templates:
            self.template_combo = QComboBox()
            self.template_combo.addItem(theme.TEXT_NO_TEMPLATE, "")
            for template in self._templates:
                self.template_combo.addItem(template.name, template.id)
            self.template_combo.setAccessibleName(theme.TEXT_TEMPLATE)
            self.template_combo.currentIndexChanged.connect(self._on_template_chosen)
            form.addRow(theme.TEXT_TEMPLATE, self.template_combo)
        form.addRow(theme.TEXT_FIELD_NAME, self.name_edit)
        form.addRow("", self.error_label)
        form.addRow(theme.TEXT_FIELD_COLOR, color_row)
        form.addRow(theme.TEXT_FIELD_CATEGORY, self.category_combo)
        form.addRow(theme.TEXT_MILESTONES, self._build_milestone_section(project))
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
                "QPushButton:checked { border: 2px solid palette(window-text) }"
            )
            self.color_group.addButton(button)
            row.addWidget(button)
            button.setChecked(hex_color == (current or colors[0][0]))
        row.addStretch(1)
        return row

    def _build_milestone_section(self, project: Project | None) -> QVBoxLayout:
        self._milestone_scroll, self._milestone_rows = _make_scroll_list()
        self.milestone_rows: list[MilestoneRow] = []
        if project is None:
            # 새 프로젝트는 마감일이 있는 쪽을 기본으로 한다.
            self._add_milestone_row(None)
        else:
            for milestone in sorted_milestones(project):
                self._add_milestone_row(milestone)
        self.add_milestone_button = QPushButton(theme.TEXT_ADD_MILESTONE, autoDefault=False)
        self.add_milestone_button.clicked.connect(self.add_new_milestone)
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_milestone_button)
        add_row.addStretch(1)

        section = QVBoxLayout()
        section.addWidget(self._milestone_scroll)
        section.addLayout(add_row)
        return section

    def _on_template_chosen(self, index: int) -> None:
        """고른 템플릿의 단계로 바꾼다. "선택 안 함"을 고르면 기본 한 줄로 돌아간다."""
        for row in list(self.milestone_rows):
            self._remove_milestone_row(row)
        template_id = self.template_combo.itemData(index)
        template = next((item for item in self._templates if item.id == template_id), None)
        self._set_category(template.category if template else Category.GENERAL)
        if template is None:
            self._add_milestone_row(None)
            return
        for values in template_milestones(template, date.today()):
            milestone = Milestone(title=values.title, due=values.due, kind=values.kind)
            self._add_milestone_row(milestone, is_new=True)

    def _set_category(self, category: Category) -> None:
        self.category_combo.setCurrentIndex(self.category_combo.findData(category.value))

    def _add_milestone_row(self, milestone: Milestone | None, is_new: bool = False) -> MilestoneRow:
        row = MilestoneRow(milestone, is_new=is_new)
        row.remove_button.clicked.connect(lambda: self._remove_milestone_row(row))
        self.milestone_rows.append(row)
        self._milestone_rows.addWidget(row)
        _fit_scroll(self._milestone_scroll, len(self.milestone_rows))
        return row

    def _remove_milestone_row(self, row: MilestoneRow) -> None:
        self.milestone_rows.remove(row)
        self._milestone_rows.removeWidget(row)
        row.deleteLater()
        _fit_scroll(self._milestone_scroll, len(self.milestone_rows))

    def add_new_milestone(self) -> None:
        """새 줄을 목적지로 두고, 목적지였던 앞 줄은 출발이나 경유로 바꾼다 (SPEC §3)."""
        previous = self.milestone_rows[-1] if self.milestone_rows else None
        if previous is not None and previous.kind() is MilestoneKind.GOAL:
            first = len(self.milestone_rows) == 1
            previous.set_kind(MilestoneKind.START if first else MilestoneKind.WAYPOINT)
        row = self._add_milestone_row(None)
        if previous is not None:
            row.date_edit.setDate(previous.date_edit.date())
        row.title_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _build_resource_section(self, project: Project | None) -> QVBoxLayout:
        # 복사본을 고친다. 취소하면 원본 프로젝트는 그대로다.
        self._resources: list[Resource] = [replace(r) for r in project.resources] if project else []
        self._resource_scroll, self._resource_rows = _make_scroll_list()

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
        self.link_error_label.setProperty("tone", "danger")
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
        _fit_scroll(self._resource_scroll, len(self._resources))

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
        return ProjectInput(
            name=self.name_edit.text().strip(),
            color=self.color_group.checkedButton().property("hex_color"),
            milestones=tuple(row.value() for row in self.milestone_rows),
            resources=tuple(self._resources_with_labels()),
            category=Category(self.category_combo.currentData()),
        )

    def _resources_with_labels(self) -> list[Resource]:
        return [
            resource
            if resource.label.strip()
            else replace(resource, label=default_resource_label(resource.type, resource.target))
            for resource in self._resources
        ]
