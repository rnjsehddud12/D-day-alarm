import json
from datetime import date, datetime

import pytest
from PySide6.QtCore import QDate, QTimer

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.models import AppData, Category, MilestoneKind, Settings
from dday_alarm.templates import (
    USER_FILE_NAME,
    Template,
    TemplateStep,
    load_templates,
    template_milestones,
)
from dday_alarm.ui import theme
from dday_alarm.ui.project_dialog import ProjectDialog


def test_builtin_templates_match_spec():
    templates = {template.id: template for template in load_templates()}

    assert [template.name for template in templates.values()] == [
        "채용 전형",
        "반도체/전자 직무",
        "전공 시험",
        "교양 시험",
        "자격증 시험",
        "과제",
        "팀 프로젝트",
    ]
    job = templates["job"]
    assert job.category is Category.JOB
    assert [step.title for step in job.steps] == [
        "서류 마감",
        "인적성/코딩테스트",
        "1차 면접",
        "2차 면접",
        "최종 발표",
    ]
    assert templates["exam"].category is Category.EXAM
    assert templates["exam_major"].category is Category.EXAM
    assert templates["exam_general"].category is Category.EXAM
    assert templates["exam_major"].steps[-1].title == "시험일"
    assert templates["assignment"].category is Category.STUDY
    assert [step.title for step in templates["assignment"].steps] == [
        "과제 확인",
        "초안 완성",
        "제출",
    ]


@pytest.mark.parametrize("template", load_templates(), ids=lambda t: t.id)
def test_every_builtin_template_starts_and_ends_properly(template):
    kinds = [step.kind for step in template.steps]
    offsets = [step.offset_days for step in template.steps]

    assert kinds[0] is MilestoneKind.START
    assert kinds[-1] is MilestoneKind.GOAL
    assert offsets == sorted(offsets)
    assert offsets[0] == 0


def write_user_templates(directory, content) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    (directory / USER_FILE_NAME).write_text(text, encoding="utf-8")


def test_user_templates_are_added_and_can_replace_builtin(tmp_path):
    write_user_templates(
        tmp_path,
        [
            {"id": "mine", "name": "내 템플릿", "steps": [{"title": "하나"}]},
            {"id": "team", "name": "팀플 (내 버전)", "steps": [{"title": "끝", "kind": "goal"}]},
        ],
    )

    templates = {template.id: template for template in load_templates(tmp_path)}

    assert templates["mine"].category is Category.GENERAL
    assert templates["mine"].steps == (TemplateStep("하나", MilestoneKind.GOAL, 0),)
    assert templates["team"].name == "팀플 (내 버전)"
    assert len(templates) == len(load_templates()) + 1


@pytest.mark.parametrize(
    "content",
    [
        "{ 깨짐",
        {"id": "x"},
        [{"name": "id 없음", "steps": [{"title": "a"}]}],
        [{"id": "a", "name": "단계 없음", "steps": []}],
        [{"id": "a", "name": "이상한 종류", "steps": [{"title": "a", "kind": "middle"}]}],
        [{"id": "a", "name": "음수", "steps": [{"title": "a", "offset_days": -1}]}],
        [{"id": "a", "name": "제목 없음", "steps": [{"title": "  "}]}],
    ],
    ids=str,
)
def test_broken_user_file_is_ignored_and_builtins_remain(tmp_path, content):
    write_user_templates(tmp_path, content)

    assert load_templates(tmp_path) == load_templates()


def test_user_file_with_bom_from_notepad_works(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    data = [{"id": "mine", "name": "메모장", "steps": [{"title": "하나"}]}]
    (tmp_path / USER_FILE_NAME).write_bytes(json.dumps(data).encode("utf-8-sig"))

    assert "mine" in {template.id for template in load_templates(tmp_path)}


def test_template_milestones_are_spaced_from_start_at_end_of_day():
    template = Template(
        "t",
        "t",
        Category.GENERAL,
        (
            TemplateStep("시작", MilestoneKind.START, 0),
            TemplateStep("끝", MilestoneKind.GOAL, 10),
        ),
    )

    first, last = template_milestones(template, date(2026, 11, 6))

    assert first.due.replace(tzinfo=None) == datetime(2026, 11, 6, 23, 59)
    assert last.due.replace(tzinfo=None) == datetime(2026, 11, 16, 23, 59)
    assert (first.kind, last.kind) == (MilestoneKind.START, MilestoneKind.GOAL)
    assert first.id is None


@pytest.fixture
def dialog(qtbot):
    widget = ProjectDialog(templates=load_templates())
    qtbot.addWidget(widget)
    return widget


def choose(dialog, template_id: str) -> None:
    dialog.template_combo.setCurrentIndex(dialog.template_combo.findData(template_id))


def test_new_project_dialog_offers_templates_with_none_first(dialog):
    combo = dialog.template_combo
    names = [combo.itemText(index) for index in range(combo.count())]

    assert names[0] == theme.TEXT_NO_TEMPLATE
    assert names[1:] == [template.name for template in load_templates()]
    assert len(dialog.milestone_rows) == 1


def test_choosing_template_fills_steps_and_dates_from_today(dialog):
    choose(dialog, "exam")

    rows = dialog.milestone_rows
    assert [row.title_edit.text() for row in rows] == [
        "접수 시작",
        "접수 마감",
        "시험일",
        "결과 발표",
    ]
    assert [row.kind() for row in rows] == [
        MilestoneKind.START,
        MilestoneKind.WAYPOINT,
        MilestoneKind.WAYPOINT,
        MilestoneKind.GOAL,
    ]
    assert rows[0].date_edit.date() == QDate.currentDate()
    assert rows[1].date_edit.date() == QDate.currentDate().addDays(7)
    assert all(row.milestone_id is None for row in rows)


def test_switching_template_replaces_steps_and_none_restores_one_row(dialog):
    choose(dialog, "job")
    choose(dialog, "team")
    assert [row.title_edit.text() for row in dialog.milestone_rows] == ["시작", "중간 점검", "제출"]

    choose(dialog, "")
    assert len(dialog.milestone_rows) == 1
    assert dialog.values().category is Category.GENERAL


def test_values_carry_template_category(dialog):
    choose(dialog, "job_semiconductor")

    assert dialog.values().category is Category.JOB
    assert len(dialog.values().milestones) == 5


def test_edit_dialog_has_no_template_choice(qtbot):
    from dday_alarm.models import Project

    widget = ProjectDialog(Project(name="가", color="#000000"), templates=load_templates())
    qtbot.addWidget(widget)

    assert not hasattr(widget, "template_combo")


def test_creating_project_from_template_saves_steps_and_category(qapp):
    controller = AppController(AppData(settings=Settings(default_notify_offsets_hours=[])))

    def act() -> None:
        dialog = controller._project_dialog
        dialog.name_edit.setText("삼성전자 DS")
        choose(dialog, "job_semiconductor")
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    controller.open_new_project()

    saved = storage.load().data.projects[0]
    assert saved.category is Category.JOB
    assert [item.title for item in saved.milestones][0] == "서류 마감"
    assert len(saved.milestones) == 5
    controller.tray.hide()
    controller.overlay.deleteLater()


def test_user_template_in_data_folder_appears_in_dialog(qapp):
    write_user_templates(
        storage.data_dir(), [{"id": "mine", "name": "내 템플릿", "steps": [{"title": "하나"}]}]
    )
    controller = AppController(AppData(settings=Settings(default_notify_offsets_hours=[])))
    seen = []

    def act() -> None:
        combo = controller._project_dialog.template_combo
        seen.extend(combo.itemText(index) for index in range(combo.count()))
        controller._project_dialog.reject()

    QTimer.singleShot(0, act)
    controller.open_new_project()

    assert "내 템플릿" in seen
    controller.tray.hide()
    controller.overlay.deleteLater()
