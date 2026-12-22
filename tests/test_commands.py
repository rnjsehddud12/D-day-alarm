from datetime import datetime, timedelta, timezone

import pytest

from dday_alarm.commands import COMMANDS, CommandError, Context, execute
from dday_alarm.models import (
    AppData,
    Milestone,
    MilestoneKind,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
)

NOW = datetime(2026, 12, 22, 14, 0).astimezone()


def due(day: int, hour: int = 23, minute: int = 59) -> datetime:
    return datetime(2026, 12, day, hour, minute).astimezone()


@pytest.fixture
def project() -> Project:
    return Project(
        name="캡스톤",
        color="#4F7CFF",
        milestones=[Milestone(title="발표", due=due(30), notified_hours=[72])],
        resources=[Resource(type=ResourceType.URL, label="참고", target="https://example.com")],
        memo="기존 메모",
    )


@pytest.fixture
def data(project) -> AppData:
    return AppData(projects=[project])


@pytest.fixture
def backups() -> list[dict]:
    return []


@pytest.fixture
def run(data, backups):
    context = Context(data, NOW, None, lambda: backups.append(data.to_dict()))

    def call(command: str, /, **arguments):  # 인자에도 name이 있어서 위치로만 받는다.
        return execute(context, command, arguments)

    return call


def test_list_shows_what_is_needed_to_edit(run, project):
    result = run("list_projects")

    (view,) = result["projects"]
    assert result["now"].startswith("2026-12-22T14:00")
    assert (view["id"], view["name"], view["dday"], view["memo"]) == (
        project.id,
        "캡스톤",
        "D-8",
        "기존 메모",
    )
    assert view["milestones"][0]["due"] == "2026-12-30"
    assert view["resources"][0]["target"] == "https://example.com"


def test_list_scope(run, project):
    project.status = ProjectStatus.DONE

    assert run("list_projects")["projects"] == []
    assert len(run("list_projects", scope="stored")["projects"]) == 1
    assert len(run("list_projects", scope="all")["projects"]) == 1


def test_add_project_with_steps_links_and_unused_color(run, data):
    run(
        "add_project",
        name=" 토익 ",
        category="exam",
        milestones=[
            {"title": "시험", "due": "2027-01-20T09:30"},
            {"title": "접수", "due": "2026-12-28"},
            {"title": "모의고사", "due": "2027-01-10"},
        ],
        resources=[{"type": "url", "target": "toeic.co.kr"}],
        memo="목표 900",
    )

    added = data.projects[1]
    assert (added.name, added.category, added.memo) == ("토익", "exam", "목표 900")
    assert added.color != "#4F7CFF"
    assert [(m.title, m.kind) for m in added.milestones] == [
        ("접수", MilestoneKind.START),
        ("모의고사", MilestoneKind.WAYPOINT),
        ("시험", MilestoneKind.GOAL),
    ]
    assert added.milestones[0].due == due(28)
    assert added.milestones[2].due == datetime(2027, 1, 20, 9, 30).astimezone()
    assert added.resources[0].target == "https://toeic.co.kr"


def test_single_deadline_is_goal(run, data):
    run("add_project", name="과제", milestones=[{"title": "제출", "due": "2026-12-24"}])

    assert data.projects[1].milestones[0].kind is MilestoneKind.GOAL


def test_add_project_from_template(run, data):
    template = next(t for t in run("list_templates")["templates"] if t["name"] == "과제")

    run("add_project", name="과제", template_id=template["id"], template_start="2026-12-24")

    added = data.projects[1]
    assert added.category == template["category"]
    assert [m.title for m in added.milestones] == [s["title"] for s in template["steps"]]
    assert added.milestones[0].due == due(24)


def test_add_milestones_keeps_existing_state(run, project, backups):
    existing = project.milestones[0]
    existing.done = True

    run(
        "add_milestones",
        project_id=project.id,
        milestones=[
            {"title": "설계", "due": "2026-12-24"},
            {"title": "보고서", "due": "2026-12-31"},
        ],
    )

    assert [(m.title, m.kind) for m in project.milestones] == [
        ("설계", MilestoneKind.START),
        ("발표", MilestoneKind.WAYPOINT),
        ("보고서", MilestoneKind.GOAL),
    ]
    assert project.milestones[1] is existing
    assert existing.done and existing.notified_hours == [72]
    assert backups == []


def test_update_milestone_moves_and_completes(run, project):
    target = project.milestones[0]

    run(
        "update_milestone",
        project_id=project.id,
        milestone_id=target.id,
        due="2026-12-29T17:00",
        done=True,
    )

    assert target.due == due(29, 17, 0)
    assert target.notified_hours == []
    assert (target.done, target.done_at, target.title) == (True, NOW, "발표")


def test_update_project_changes_only_given_fields(run, project, backups):
    run("update_project", project_id=project.id, pinned=True, status="done")

    assert (project.name, project.memo, project.pinned) == ("캡스톤", "기존 메모", True)
    assert (project.status, project.completed_at) == (ProjectStatus.DONE, NOW)
    assert backups == []

    run("update_project", project_id=project.id, status="active")
    assert (project.status, project.completed_at) == (ProjectStatus.ACTIVE, None)


def test_overwriting_memo_is_backed_up(run, project, backups):
    run("update_project", project_id=project.id, memo="새 메모")

    assert project.memo == "새 메모"
    assert backups[0]["projects"][0]["memo"] == "기존 메모"


def test_add_resources_skips_duplicates(run, project):
    result = run(
        "add_resources",
        project_id=project.id,
        resources=[
            {"type": "url", "target": "https://example.com"},
            {"type": "folder", "target": "C:\\work\\capstone", "label": "작업"},
            {"type": "folder", "target": "C:\\work\\capstone"},
        ],
    )

    assert (result["added"], result["already_linked"]) == (1, 2)
    assert project.resources[1].label == "작업"


def test_deletes_are_backed_up_first(run, data, project, backups):
    run("delete_resources", project_id=project.id, resource_ids=[project.resources[0].id])
    run("delete_milestones", project_id=project.id, milestone_ids=[project.milestones[0].id])
    run("delete_project", project_id=project.id, name="캡스톤")

    assert data.projects == []
    assert len(backups) == 3
    assert len(backups[0]["projects"][0]["resources"]) == 1


BAD_CALLS = [
    ("없는_명령", {}),
    ("list_projects", {"scope": "everything"}),
    ("add_project", {}),
    ("add_project", {"name": "  "}),
    ("add_project", {"name": "가", "deadline": "2026-12-30"}),
    ("add_project", {"name": "가", "color": "blue"}),
    ("add_project", {"name": "\ud800"}),
    ("add_project", {"name": "가", "template_id": "없음"}),
    ("add_project", {"name": "가", "template_start": "2026-12-30"}),
    ("add_project", {"name": "가", "milestones": [{"title": "나", "due": "내일"}]}),
    ("add_project", {"name": "가", "milestones": [{"title": "나"}]}),
    ("add_project", {"name": "가", "milestones": ["나"]}),
    ("add_project", {"name": "가", "resources": [{"type": "url", "target": "javascript:x"}]}),
    ("add_project", {"name": "가", "resources": [{"type": "folder", "target": "상대\\경로"}]}),
    ("update_project", {"project_id": "없음", "name": "가"}),
    ("update_project", {"project_id": "P", "name": "새 이름", "status": "gone"}),
    ("update_project", {"project_id": "P", "pinned": 1}),
    ("delete_project", {"project_id": "P", "name": "다른 이름"}),
    ("add_milestones", {"project_id": "P", "milestones": []}),
    (
        "add_milestones",
        {
            "project_id": "P",
            "milestones": [{"title": "가", "due": "2026-12-25"}, {"title": "나", "due": "x"}],
        },
    ),
    ("update_milestone", {"project_id": "P", "milestone_id": "없음"}),
    ("delete_milestones", {"project_id": "P", "milestone_ids": ["없음"]}),
    ("delete_resources", {"project_id": "P", "resource_ids": [1]}),
]


@pytest.mark.parametrize(("name", "arguments"), BAD_CALLS)
def test_rejected_command_changes_nothing(run, data, project, backups, name, arguments):
    project.id = "P"
    before = data.to_dict()

    with pytest.raises(CommandError):
        run(name, **arguments)

    assert data.to_dict() == before
    assert backups == []


def test_failed_backup_blocks_delete(data, project):
    def fail() -> None:
        raise PermissionError("거부")

    with pytest.raises(PermissionError):
        execute(
            Context(data, NOW, None, fail),
            "delete_project",
            {"project_id": project.id, "name": project.name},
        )

    assert data.projects == [project]


def test_due_with_offset_is_kept_as_same_moment(run, project):
    run(
        "update_milestone",
        project_id=project.id,
        milestone_id=project.milestones[0].id,
        due="2026-12-29T08:00:00+00:00",
    )

    expected = datetime(2026, 12, 29, 17, 0, tzinfo=timezone(timedelta(hours=9)))
    assert project.milestones[0].due == expected


def test_required_arguments_are_declared():
    for command in COMMANDS.values():
        assert set(command.required) <= set(command.properties)
