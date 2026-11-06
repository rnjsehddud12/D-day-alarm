from datetime import datetime, timedelta, timezone

import pytest
from PySide6.QtCore import QDate, Qt, QTime
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtWidgets import QApplication, QDateTimeEdit, QDialog, QLineEdit, QPushButton

from dday_alarm.logic import DEFAULT_MILESTONE_TITLE, MilestoneInput
from dday_alarm.models import Milestone, MilestoneKind, Project, Resource, ResourceType
from dday_alarm.ui import theme
from dday_alarm.ui.project_dialog import (
    MAX_VISIBLE_ROWS,
    ROW_HEIGHT,
    ProjectDialog,
)

KST = timezone(timedelta(hours=9))
DUE = datetime(2026, 11, 20, 17, 30, tzinfo=KST)


def project_with(*milestones: Milestone, color: str = "#2EB8A6") -> Project:
    return Project(name="캡스톤", color=color, milestones=list(milestones))


@pytest.fixture
def make_dialog(qtbot):
    def make(project: Project | None = None) -> ProjectDialog:
        dialog = ProjectDialog(project)
        qtbot.addWidget(dialog)
        return dialog

    return make


def selected_color(dialog: ProjectDialog) -> str:
    return dialog.color_group.checkedButton().property("hex_color")


def click_swatch(qtbot, dialog: ProjectDialog, hex_color: str) -> None:
    for button in dialog.color_group.buttons():
        if button.property("hex_color") == hex_color:
            qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
            return
    raise AssertionError(hex_color)


def test_new_project_defaults(make_dialog):
    dialog = make_dialog()

    assert dialog.windowTitle() == theme.TEXT_NEW_PROJECT
    assert dialog.name_edit.text() == ""
    assert selected_color(dialog) == theme.PROJECT_COLORS[0][0]
    [row] = dialog.milestone_rows
    assert row.title_edit.text() == DEFAULT_MILESTONE_TITLE
    assert row.kind() is MilestoneKind.GOAL
    assert row.date_edit.date() == QDate.currentDate()
    # 시각은 꺼진 채로 시작하고, 켜면 00:00부터 고른다.
    assert not row.time_check.isChecked()
    assert row.time_edit.isHidden()
    assert row.time_edit.time() == QTime(0, 0)
    assert row.value().due.strftime("%H:%M") == "23:59"


def test_values_build_local_due_with_offset(make_dialog):
    dialog = make_dialog()
    dialog.name_edit.setText("  전기기사  ")
    [row] = dialog.milestone_rows
    row.title_edit.setText(" 접수 마감 ")
    row.date_edit.setDate(QDate(2026, 11, 20))
    row.time_check.setChecked(True)
    row.time_edit.setTime(QTime(18, 0))

    values = dialog.values()

    assert values.name == "전기기사"
    [milestone] = values.milestones
    assert milestone.title == "접수 마감"
    assert milestone.due.replace(tzinfo=None) == datetime(2026, 11, 20, 18, 0)
    assert milestone.due.utcoffset() is not None
    assert milestone.id is None


def test_turning_time_on_shows_editor_from_midnight_and_off_hides_it(make_dialog):
    [row] = make_dialog().milestone_rows
    row.date_edit.setDate(QDate(2026, 11, 20))

    row.time_check.setChecked(True)

    assert not row.time_edit.isHidden()
    assert row.value().due.replace(tzinfo=None) == datetime(2026, 11, 20, 0, 0)

    row.time_edit.setTime(QTime(9, 30))
    row.time_check.setChecked(False)

    assert row.time_edit.isHidden()
    assert row.value().due.replace(tzinfo=None) == datetime(2026, 11, 20, 23, 59)


def test_minutes_wrap_from_59_to_00(make_dialog):
    [row] = make_dialog().milestone_rows
    row.time_check.setChecked(True)
    row.time_edit.setTime(QTime(9, 59))
    row.time_edit.setCurrentSection(QDateTimeEdit.Section.MinuteSection)

    row.time_edit.stepBy(1)

    assert row.time_edit.time().minute() == 0
    row.time_edit.stepBy(-1)
    assert row.time_edit.time().minute() == 59


def test_editing_milestone_with_time_turns_time_on(make_dialog):
    dialog = make_dialog(project_with(Milestone(title="발표", due=DUE)))
    [row] = dialog.milestone_rows

    assert row.time_check.isChecked()
    assert row.time_edit.time() == QTime(17, 30)
    assert row.value().due == DUE


def test_editing_date_only_milestone_keeps_time_off(make_dialog):
    date_only = datetime(2026, 11, 20, 23, 59, tzinfo=KST)
    dialog = make_dialog(project_with(Milestone(title="제출", due=date_only)))
    [row] = dialog.milestone_rows

    assert not row.time_check.isChecked()
    assert row.time_edit.time() == QTime(0, 0)
    assert row.value().due.astimezone(KST) == date_only


def test_blank_milestone_title_uses_default(make_dialog):
    dialog = make_dialog()
    dialog.milestone_rows[0].title_edit.setText("   ")

    assert dialog.values().milestones[0].title == DEFAULT_MILESTONE_TITLE


def test_removing_every_row_means_no_due(qtbot, make_dialog):
    dialog = make_dialog()

    qtbot.mouseClick(dialog.milestone_rows[0].remove_button, Qt.MouseButton.LeftButton)

    assert dialog.milestone_rows == []
    assert dialog.values().milestones == ()


def test_adding_rows_sets_start_waypoint_goal_kinds(qtbot, make_dialog):
    dialog = make_dialog()

    qtbot.mouseClick(dialog.add_milestone_button, Qt.MouseButton.LeftButton)
    assert [row.kind() for row in dialog.milestone_rows] == [
        MilestoneKind.START,
        MilestoneKind.GOAL,
    ]

    qtbot.mouseClick(dialog.add_milestone_button, Qt.MouseButton.LeftButton)
    assert [row.kind() for row in dialog.milestone_rows] == [
        MilestoneKind.START,
        MilestoneKind.WAYPOINT,
        MilestoneKind.GOAL,
    ]


def test_new_row_starts_from_previous_date(make_dialog):
    dialog = make_dialog()
    dialog.milestone_rows[0].date_edit.setDate(QDate(2026, 12, 25))

    dialog.add_new_milestone()

    assert dialog.milestone_rows[1].date_edit.date() == QDate(2026, 12, 25)


def test_add_after_removing_all_starts_with_goal(make_dialog):
    dialog = make_dialog()
    dialog.milestone_rows[0].remove_button.click()

    dialog.add_new_milestone()

    assert [row.kind() for row in dialog.milestone_rows] == [MilestoneKind.GOAL]


def test_changing_kind_in_row_is_returned(make_dialog):
    dialog = make_dialog()
    row = dialog.milestone_rows[0]

    row.kind_combo.setCurrentIndex(row.kind_combo.findData(MilestoneKind.WAYPOINT.value))

    assert dialog.values().milestones[0].kind is MilestoneKind.WAYPOINT


def test_kind_combo_shows_korean_names(make_dialog):
    combo = make_dialog().milestone_rows[0].kind_combo

    names = [combo.itemText(index) for index in range(combo.count())]

    assert names == ["출발", "경유", "목적지"]


def test_new_project_has_no_resources(make_dialog):
    assert make_dialog().values().resources == ()


def test_pick_folder_adds_resource_with_native_path_and_default_label(
    qtbot, make_dialog, monkeypatch
):
    dialog = make_dialog()
    monkeypatch.setattr(dialog, "_choose_folder", lambda: "C:/Users/나/자소서")

    qtbot.mouseClick(dialog.pick_folder_button, Qt.MouseButton.LeftButton)

    [resource] = dialog.values().resources
    assert resource.type is ResourceType.FOLDER
    assert resource.target == r"C:\Users\나\자소서"
    assert resource.label == "자소서"


def test_pick_file_adds_resource(qtbot, make_dialog, monkeypatch):
    dialog = make_dialog()
    monkeypatch.setattr(dialog, "_choose_file", lambda: "C:/a/이력서.pdf")

    qtbot.mouseClick(dialog.pick_file_button, Qt.MouseButton.LeftButton)

    [resource] = dialog.values().resources
    assert resource.type is ResourceType.FILE
    assert resource.label == "이력서.pdf"


def test_cancelled_picker_adds_nothing(qtbot, make_dialog, monkeypatch):
    dialog = make_dialog()
    monkeypatch.setattr(dialog, "_choose_folder", lambda: "")
    monkeypatch.setattr(dialog, "_choose_file", lambda: "")

    qtbot.mouseClick(dialog.pick_folder_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(dialog.pick_file_button, Qt.MouseButton.LeftButton)

    assert dialog.values().resources == ()


def test_same_target_is_added_once(qtbot, make_dialog, monkeypatch):
    dialog = make_dialog()
    monkeypatch.setattr(dialog, "_choose_folder", lambda: "C:/a")

    qtbot.mouseClick(dialog.pick_folder_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(dialog.pick_folder_button, Qt.MouseButton.LeftButton)

    assert len(dialog.values().resources) == 1


def test_add_link_normalizes_and_clears_field(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.link_edit.setText("example.com/공고")

    qtbot.mouseClick(dialog.add_link_button, Qt.MouseButton.LeftButton)

    [resource] = dialog.values().resources
    assert resource.type is ResourceType.URL
    assert resource.target == "https://example.com/공고"
    assert resource.label == "example.com"
    assert dialog.link_edit.text() == ""


def test_invalid_link_shows_error_and_adds_nothing(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.link_edit.setText("javascript:alert(1)")

    qtbot.mouseClick(dialog.add_link_button, Qt.MouseButton.LeftButton)

    assert dialog.values().resources == ()
    assert dialog.link_error_label.text() == theme.TEXT_LINK_INVALID
    assert not dialog.link_error_label.isHidden()

    event = QInputMethodEvent()
    event.setCommitString("가")
    QApplication.sendEvent(dialog.link_edit, event)
    assert dialog.link_error_label.isHidden()


def test_saving_with_pending_link_adds_it(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText("가")
    dialog.link_edit.setText("https://example.com")

    qtbot.mouseClick(dialog.save_button, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert [item.target for item in dialog.values().resources] == ["https://example.com"]


def test_saving_with_invalid_pending_link_stays_open(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText("가")
    dialog.link_edit.setText("두 단어")

    qtbot.mouseClick(dialog.save_button, Qt.MouseButton.LeftButton)

    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert not dialog.link_error_label.isHidden()


def editing_with_resources(make_dialog, *resources: Resource) -> tuple[ProjectDialog, Project]:
    project = project_with()
    project.resources = list(resources)
    return make_dialog(project), project


def resource_row_widgets(dialog: ProjectDialog, index: int) -> tuple[QLineEdit, QPushButton]:
    row = dialog._resource_rows.itemAt(index).widget()
    return row.findChild(QLineEdit), row.findChild(QPushButton)


def test_edit_prefills_resources_keeping_id_and_unknown_fields(make_dialog):
    resource = Resource(type=ResourceType.URL, label="공고", target="https://a", extra={"x": 1})

    dialog, _ = editing_with_resources(make_dialog, resource)

    assert dialog.values().resources == (resource,)
    label, _ = resource_row_widgets(dialog, 0)
    assert label.text() == "공고"
    assert label.toolTip() == "https://a"


def test_renaming_resource_label_does_not_touch_original_until_saved(qtbot, make_dialog):
    resource = Resource(type=ResourceType.URL, label="공고", target="https://a")
    dialog, project = editing_with_resources(make_dialog, resource)
    label, _ = resource_row_widgets(dialog, 0)

    label.clear()
    qtbot.keyClicks(label, "new")

    assert dialog.values().resources[0].label == "new"
    assert dialog.values().resources[0].id == resource.id
    assert project.resources[0].label == "공고"


def test_blank_resource_label_falls_back_to_default(make_dialog):
    resource = Resource(type=ResourceType.URL, label="공고", target="https://a.com/b")
    dialog, _ = editing_with_resources(make_dialog, resource)

    dialog._set_resource_label(resource.id, "   ")

    assert dialog.values().resources[0].label == "a.com"


def test_remove_button_removes_only_that_resource(qtbot, make_dialog):
    first = Resource(type=ResourceType.URL, label="가", target="https://a")
    second = Resource(type=ResourceType.URL, label="나", target="https://b")
    dialog, project = editing_with_resources(make_dialog, first, second)
    _, remove = resource_row_widgets(dialog, 0)

    qtbot.mouseClick(remove, Qt.MouseButton.LeftButton)

    assert dialog.values().resources == (second,)
    assert project.resources == [first, second]


def test_remove_button_has_accessible_name(make_dialog):
    resource = Resource(type=ResourceType.URL, label="가", target="https://a")
    dialog, _ = editing_with_resources(make_dialog, resource)
    _, remove = resource_row_widgets(dialog, 0)

    assert remove.accessibleName() == theme.TEXT_RESOURCE_REMOVE


def test_resource_list_is_hidden_when_empty_and_height_is_capped(make_dialog):
    dialog = make_dialog()
    dialog.show()
    assert not dialog._resource_scroll.isVisible()

    for index in range(MAX_VISIBLE_ROWS + 3):
        dialog._add_resource(ResourceType.URL, f"https://a{index}.com")

    assert dialog._resource_scroll.isVisible()
    assert dialog._resource_scroll.height() == MAX_VISIBLE_ROWS * ROW_HEIGHT
    assert len(dialog.values().resources) == MAX_VISIBLE_ROWS + 3


def test_color_swatch_selection_is_exclusive(qtbot, make_dialog):
    dialog = make_dialog()

    click_swatch(qtbot, dialog, "#E86A8A")

    assert selected_color(dialog) == "#E86A8A"
    assert sum(button.isChecked() for button in dialog.color_group.buttons()) == 1


def test_swatches_have_accessible_names(make_dialog):
    dialog = make_dialog()

    names = {button.accessibleName() for button in dialog.color_group.buttons()}

    assert names == {name for _, name in theme.PROJECT_COLORS}


def test_edit_project_prefills_fields(make_dialog):
    dialog = make_dialog(project_with(Milestone(title="시연", due=DUE, kind=MilestoneKind.START)))

    assert dialog.windowTitle() == theme.TEXT_EDIT_PROJECT
    assert dialog.name_edit.text() == "캡스톤"
    assert selected_color(dialog) == "#2EB8A6"
    [row] = dialog.milestone_rows
    assert row.title_edit.text() == "시연"
    assert row.kind() is MilestoneKind.START
    local_due = DUE.astimezone()
    assert row.date_edit.date().toPython() == local_due.date()
    assert row.time_edit.time().toPython().replace(second=0) == local_due.time()


def test_edit_without_changes_returns_same_values_and_ids(make_dialog):
    milestone = Milestone(title="시연", due=DUE)
    dialog = make_dialog(project_with(milestone))

    values = dialog.values()

    assert values.name == "캡스톤"
    assert values.color == "#2EB8A6"
    assert values.milestones == (MilestoneInput("시연", DUE, MilestoneKind.GOAL, milestone.id),)


def test_edit_shows_all_milestones_in_due_order(make_dialog):
    late = Milestone(title="면접", due=DUE + timedelta(days=7))
    early = Milestone(title="서류", due=DUE)

    dialog = make_dialog(project_with(late, early))

    assert [row.title_edit.text() for row in dialog.milestone_rows] == ["서류", "면접"]


def test_edit_project_without_due_starts_with_no_rows(make_dialog):
    dialog = make_dialog(project_with())

    assert dialog.milestone_rows == []
    assert dialog.values().milestones == ()


def test_custom_color_from_file_is_kept(make_dialog):
    dialog = make_dialog(project_with(color="#123456"))

    assert selected_color(dialog) == "#123456"
    assert dialog.values().color == "#123456"


@pytest.mark.parametrize("name", ["", "   "])
def test_save_with_empty_name_shows_error_and_stays_open(qtbot, make_dialog, name):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText(name)

    qtbot.mouseClick(dialog.save_button, Qt.MouseButton.LeftButton)

    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.error_label.text() == theme.TEXT_NAME_REQUIRED
    assert not dialog.error_label.isHidden()


def test_typing_korean_through_ime_clears_error_and_is_kept(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    qtbot.mouseClick(dialog.save_button, Qt.MouseButton.LeftButton)
    assert not dialog.error_label.isHidden()

    # 한글은 IME로 들어온다. qtbot.keyClicks는 ASCII만 받으므로 쓸 수 없다.
    event = QInputMethodEvent()
    event.setCommitString("캡스톤")
    QApplication.sendEvent(dialog.name_edit, event)

    assert dialog.name_edit.text() == "캡스톤"
    assert dialog.error_label.isHidden()
    assert dialog.values().name == "캡스톤"


def test_save_with_name_accepts(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText("가")

    qtbot.mouseClick(dialog.save_button, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Accepted


def test_cancel_rejects(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText("가")

    qtbot.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Rejected


def test_escape_rejects(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()

    qtbot.keyClick(dialog, Qt.Key.Key_Escape)

    assert not dialog.isVisible()
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_enter_in_name_field_saves(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.name_edit.setText("가")

    qtbot.keyClick(dialog.name_edit, Qt.Key.Key_Return)

    assert dialog.result() == QDialog.DialogCode.Accepted
