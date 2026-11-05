from datetime import datetime, timedelta, timezone

from dday_alarm.logic import ALL_DONE_LABEL, NO_DUE_LABEL, Urgency
from dday_alarm.models import (
    AppData,
    Milestone,
    MilestoneKind,
    ProgressMode,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
)
from dday_alarm.ui import theme
from dday_alarm.ui.views import ResourceGroupView, detail_view, list_rows

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)


def milestone(days: float, title: str = "제출", **fields) -> Milestone:
    return Milestone(title=title, due=NOW + timedelta(days=days), **fields)


def project(name: str = "캡스톤", *milestones: Milestone, **fields) -> Project:
    return Project(name=name, color="#4F7CFF", milestones=list(milestones), **fields)


def test_list_rows_include_all_active_projects_in_widget_order():
    data = AppData(
        settings=Settings(max_visible=1),
        projects=[
            project("나중", milestone(30)),
            project("끝남", milestone(1), status=ProjectStatus.DONE),
            project("먼저", milestone(1)),
            project("기한없음"),
        ],
    )

    assert [row.name for row in list_rows(data, NOW)] == ["먼저", "나중", "기한없음"]


def test_row_for_upcoming_project():
    [row] = list_rows(AppData(projects=[project("가", milestone(2, "시연"))]), NOW)

    assert row.label == "D-2"
    assert row.urgency is Urgency.URGENT
    assert row.line == "시연 · 11월 6일 (금) 14:20"
    assert row.progress.text == "0/1"
    assert row.has_current_step is True


def test_row_marks_overdue_in_words():
    [row] = list_rows(AppData(projects=[project("가", milestone(-3))]), NOW)

    assert row.label == f"D+3 {theme.TEXT_OVERDUE_SUFFIX}"


def test_row_without_milestones():
    [row] = list_rows(AppData(projects=[project("가")]), NOW)

    assert row.label == NO_DUE_LABEL
    assert row.line == theme.TEXT_NO_DUE_LINE
    assert row.progress is None
    assert row.has_current_step is False


def test_row_when_all_steps_done():
    [row] = list_rows(AppData(projects=[project("가", milestone(-1, done=True))]), NOW)

    assert row.label == ALL_DONE_LABEL
    assert row.line == theme.TEXT_ALL_STEPS_DONE
    assert row.has_current_step is False


def test_row_uses_minutes_setting():
    data = AppData(
        settings=Settings(dday_show_minutes=True),
        projects=[project("가", Milestone(title="제출", due=NOW + timedelta(hours=2)))],
    )

    assert list_rows(data, NOW)[0].label == "D-DAY 2시간"


def test_row_groups_resources_by_type_with_counts_and_tooltips():
    item = project("가")
    item.resources = [
        Resource(type=ResourceType.URL, label="공고", target="https://a"),
        Resource(type=ResourceType.FILE, label="이력서", target="a.pdf"),
        Resource(type=ResourceType.FILE, label="자소서", target="b.pdf"),
        Resource(type=ResourceType.FOLDER, target="C:\\폴더"),
    ]

    [row] = list_rows(AppData(projects=[item]), NOW)

    assert row.groups == (
        ResourceGroupView(ResourceType.FOLDER, 1, "C:\\폴더"),
        ResourceGroupView(ResourceType.FILE, 2, "파일 2개"),
        ResourceGroupView(ResourceType.URL, 1, "공고"),
    )


def test_same_data_gives_equal_views_so_screen_is_not_rebuilt():
    data = AppData(projects=[project("가", milestone(2))])

    assert list_rows(data, NOW) == list_rows(data, NOW + timedelta(seconds=30))
    assert list_rows(data, NOW) != list_rows(data, NOW + timedelta(days=1))


def test_detail_summary_and_flags():
    item = project("가", milestone(2, "시연"), pinned=True, progress_mode=ProgressMode.TIME)

    view = detail_view(item, AppData(projects=[item]), NOW)

    assert view.name == "가"
    assert view.pinned is True
    assert view.label == "D-2"
    assert view.line == "시연 · 11월 6일 (금) 14:20"
    assert view.progress_mode is ProgressMode.TIME
    assert view.all_done is False


def test_detail_timeline_is_sorted_and_marks_current_and_done():
    done = milestone(-5, "서류", done=True, kind=MilestoneKind.START)
    current = milestone(2, "면접", kind=MilestoneKind.WAYPOINT)
    later = milestone(10, "최종", kind=MilestoneKind.GOAL)
    item = project("가", later, done, current)

    view = detail_view(item, AppData(projects=[item]), NOW)

    assert [entry.title for entry in view.milestones] == ["서류", "면접", "최종"]
    first, second, third = view.milestones
    assert (first.done, first.current, first.right) == (True, False, theme.TEXT_STEP_DONE)
    assert first.urgency is Urgency.NONE
    assert (second.done, second.current, second.right) == (False, True, "D-2")
    assert (third.done, third.current, third.right) == (False, False, "D-10")
    assert second.subtitle.startswith("경유 · ")
    assert third.subtitle.startswith("목적지 · ")


def test_overdue_milestone_in_timeline_uses_overdue_urgency():
    item = project("가", milestone(-3))

    [entry] = detail_view(item, AppData(projects=[item]), NOW).milestones

    assert entry.right == "D+3"
    assert entry.urgency is Urgency.OVERDUE


def test_detail_suggests_completion_when_all_done():
    item = project("가", milestone(-1, done=True))

    assert detail_view(item, AppData(projects=[item]), NOW).all_done is True


def test_detail_without_milestones_is_not_all_done_and_has_no_progress():
    item = project("가")

    view = detail_view(item, AppData(projects=[item]), NOW)

    assert view.all_done is False
    assert view.progress is None
    assert view.milestones == ()


def test_detail_resources_mark_missing_paths():
    present = Resource(type=ResourceType.FOLDER, label="있음", target="C:\\a")
    missing = Resource(type=ResourceType.FILE, target="C:\\b.pdf")
    item = project("가")
    item.resources = [present, missing]

    view = detail_view(item, AppData(projects=[item]), NOW, {missing.id})

    assert [(r.label, r.missing) for r in view.resources] == [("있음", False), ("C:\\b.pdf", True)]
