from datetime import UTC, date, datetime, time, timedelta, timezone

import pytest

from dday_alarm.logic import (
    ALL_DONE_LABEL,
    DEFAULT_MILESTONE_TITLE,
    NO_DUE_LABEL,
    ProjectInput,
    Urgency,
    add_project,
    complete_project,
    current_milestone,
    days_until,
    dday_info,
    dday_label,
    default_resource_label,
    delete_project,
    due_from_local,
    edit_target_milestone,
    find_project,
    new_resource,
    normalize_url,
    resources_by_type,
    sorted_active_projects,
    update_project,
    update_settings,
    urgency_for_days,
)
from dday_alarm.models import (
    AppData,
    Milestone,
    MilestoneKind,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
)

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)


def at(month: int, day: int, hour: int = 23, minute: int = 59, second: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, second, tzinfo=KST)


def milestone(due: datetime, title: str = "단계", done: bool = False) -> Milestone:
    return Milestone(title=title, due=due, done=done)


def project(name: str = "프로젝트", *milestones: Milestone, **fields) -> Project:
    return Project(name=name, color="#4F7CFF", milestones=list(milestones), **fields)


def names(projects: list[Project]) -> list[str]:
    return [item.name for item in projects]


@pytest.mark.parametrize(
    ("due", "now", "expected"),
    [
        pytest.param(at(11, 4), NOW, 0, id="same-day"),
        pytest.param(at(11, 5), NOW, 1, id="tomorrow"),
        pytest.param(at(11, 3), NOW, -1, id="yesterday"),
        pytest.param(at(11, 5, 0, 0), at(11, 4, 23, 59, 59), 1, id="one-second-before-midnight"),
        pytest.param(at(11, 4, 23, 59, 59), at(11, 4, 0, 0), 0, id="whole-day-is-still-zero"),
        pytest.param(at(11, 4, 23, 59), at(11, 5, 0, 0), -1, id="one-minute-after-midnight"),
        pytest.param(at(12, 1), at(11, 30), 1, id="month-boundary"),
        pytest.param(
            datetime(2027, 1, 1, 0, 0, tzinfo=KST), at(12, 31, 23, 0), 1, id="year-boundary"
        ),
        pytest.param(
            datetime(2026, 11, 5, 0, 30, tzinfo=KST),
            datetime(2026, 11, 4, 20, 0, tzinfo=UTC),
            0,
            id="due-converted-to-local-offset",
        ),
    ],
)
def test_days_until_uses_calendar_dates(due, now, expected):
    assert days_until(due, now) == expected


@pytest.mark.parametrize(
    ("due", "now", "expected"),
    [
        pytest.param(at(11, 6, 17, 0), NOW, "D-2", id="future"),
        pytest.param(at(11, 5, 0, 0), at(11, 4, 23, 59), "D-1", id="future-by-one-minute"),
        pytest.param(at(11, 4, 17, 0), NOW, "D-DAY 17:00", id="today-time-left"),
        pytest.param(at(11, 4, 14, 21), NOW, "D-DAY 14:21", id="today-one-minute-left"),
        pytest.param(at(11, 4, 14, 20), NOW, "D-DAY", id="today-exactly-due"),
        pytest.param(at(11, 4, 9, 0), NOW, "D-DAY", id="today-time-passed"),
        pytest.param(at(11, 3, 23, 59), at(11, 4, 0, 0), "D+1", id="past-just-after-midnight"),
        pytest.param(at(10, 25), NOW, "D+10", id="past"),
        pytest.param(
            datetime(2026, 11, 4, 8, 0, tzinfo=UTC), NOW, "D-DAY 17:00", id="time-in-local-offset"
        ),
    ],
)
def test_dday_label(due, now, expected):
    assert dday_label(due, now) == expected


@pytest.mark.parametrize(
    ("due", "now", "expected"),
    [
        pytest.param(at(11, 4, 17, 40), NOW, "D-DAY 3시간 20분", id="hours-and-minutes"),
        pytest.param(at(11, 4, 15, 20), NOW, "D-DAY 1시간", id="exact-hour-omits-zero-minutes"),
        pytest.param(at(11, 4, 14, 40), NOW, "D-DAY 20분", id="under-an-hour"),
        pytest.param(at(11, 4, 14, 21), NOW, "D-DAY 1분", id="one-minute"),
        pytest.param(at(11, 4, 14, 20, 30), NOW, "D-DAY 1분", id="seconds-round-up-not-zero"),
        pytest.param(at(11, 4, 15, 19, 30), NOW, "D-DAY 1시간", id="rounds-up-to-full-hour"),
        pytest.param(at(11, 4, 23, 59), at(11, 4, 0, 0), "D-DAY 23시간 59분", id="longest"),
        pytest.param(at(11, 4, 14, 20), NOW, "D-DAY", id="exactly-due"),
        pytest.param(at(11, 4, 9, 0), NOW, "D-DAY", id="time-passed"),
        pytest.param(at(11, 5, 0, 30), at(11, 4, 23, 50), "D-1", id="tomorrow-stays-calendar"),
        pytest.param(at(11, 1), NOW, "D+3", id="overdue-unaffected"),
    ],
)
def test_dday_label_with_minutes_shows_time_left_only_on_the_day(due, now, expected):
    assert dday_label(due, now, show_minutes=True) == expected


def test_dday_label_shows_deadline_time_when_minutes_are_off():
    assert dday_label(at(11, 4, 17, 40), NOW, show_minutes=False) == "D-DAY 17:40"


def test_dday_info_passes_minutes_option():
    item = project("가", milestone(at(11, 4, 14, 40)))

    assert dday_info(item, NOW, show_minutes=True).label == "D-DAY 20분"
    assert dday_info(item, NOW).label == "D-DAY 14:40"


def test_due_from_local_defaults_to_end_of_day_with_offset():
    due = due_from_local(date(2026, 11, 20))

    assert due.replace(tzinfo=None) == datetime(2026, 11, 20, 23, 59)
    assert due.utcoffset() is not None


def test_due_from_local_uses_given_time():
    due = due_from_local(date(2026, 11, 20), time(17, 0))

    assert due.replace(tzinfo=None) == datetime(2026, 11, 20, 17, 0)


def test_find_project():
    target = project("가")
    data = AppData(projects=[project("나"), target])

    assert find_project(data, target.id) is target
    assert find_project(data, "없음") is None


def test_add_project_with_due_creates_single_goal_milestone():
    data = AppData()
    due = at(11, 20, 17, 0)

    created = add_project(data, ProjectInput("  과제  ", "#2EB8A6", "제출", due))

    assert data.projects == [created]
    assert created.name == "과제"
    assert created.color == "#2EB8A6"
    [only] = created.milestones
    assert (only.title, only.due, only.kind, only.done) == ("제출", due, MilestoneKind.GOAL, False)
    assert created.created_at.utcoffset() is not None


def test_add_project_without_due_has_no_milestone():
    created = add_project(AppData(), ProjectInput("과제", "#2EB8A6"))

    assert created.milestones == []
    assert dday_info(created, NOW).label == NO_DUE_LABEL


@pytest.mark.parametrize("title", ["", "   "])
def test_blank_milestone_title_becomes_default(title):
    created = add_project(AppData(), ProjectInput("과제", "#000000", title, at(11, 20)))

    assert created.milestones[0].title == DEFAULT_MILESTONE_TITLE


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_name_is_rejected(name):
    data = AppData()

    with pytest.raises(ValueError):
        add_project(data, ProjectInput(name, "#000000"))
    assert data.projects == []

    existing = project("원래")
    with pytest.raises(ValueError):
        update_project(existing, ProjectInput(name, "#000000"))
    assert existing.name == "원래"


def test_update_project_changes_fields_and_keeps_identity_and_unknown_data():
    target = milestone(at(11, 20), "서류")
    target.note = "메모 유지"
    target.extra = {"future": 1}
    item = project("가", target, pinned=True, memo="메모", extra={"future": 2})
    created_at = item.created_at
    target_id = target.id

    update_project(item, ProjectInput("나", "#E86A8A", "면접", at(12, 1, 9, 0)))

    assert (item.name, item.color, item.pinned, item.memo) == ("나", "#E86A8A", True, "메모")
    assert item.created_at == created_at
    assert item.extra == {"future": 2}
    [only] = item.milestones
    assert only.id == target_id
    assert (only.title, only.due) == ("면접", at(12, 1, 9, 0))
    assert (only.note, only.extra) == ("메모 유지", {"future": 1})


def test_update_project_can_add_due_to_project_without_one():
    item = project("가")

    update_project(item, ProjectInput("가", "#000000", "제출", at(11, 20)))

    assert [entry.title for entry in item.milestones] == ["제출"]


def test_update_project_can_remove_due():
    item = project("가", milestone(at(11, 20)))

    update_project(item, ProjectInput("가", "#000000"))

    assert item.milestones == []


def test_update_project_edits_only_current_milestone():
    done = milestone(at(10, 1), "끝남", done=True)
    current = milestone(at(11, 10), "현재")
    later = milestone(at(12, 1), "나중")
    item = project("가", later, done, current)

    update_project(item, ProjectInput("가", "#000000", "바뀐 현재", at(11, 15)))

    assert current.title == "바뀐 현재"
    assert current.due == at(11, 15)
    assert (done.title, done.due) == ("끝남", at(10, 1))
    assert (later.title, later.due) == ("나중", at(12, 1))


def test_resources_grouped_by_type_in_fixed_order_with_empty_types_left_out():
    link = Resource(type=ResourceType.URL, target="https://a")
    first = Resource(type=ResourceType.FILE, target="a.txt")
    second = Resource(type=ResourceType.FILE, target="b.txt")
    item = project("가")
    item.resources = [link, first, second]

    groups = resources_by_type(item)

    assert list(groups) == [ResourceType.FILE, ResourceType.URL]
    assert groups[ResourceType.FILE] == [first, second]
    assert groups[ResourceType.URL] == [link]


def test_project_without_resources_has_no_groups():
    assert resources_by_type(project("가")) == {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://example.com/a?b=1", "https://example.com/a?b=1"),
        ("http://example.com", "http://example.com"),
        ("HTTPS://example.com", "HTTPS://example.com"),
        ("  https://example.com  ", "https://example.com"),
        ("example.com", "https://example.com"),
        ("example.com/채용", "https://example.com/채용"),
        ("localhost:3000", "https://localhost:3000"),
        ("", None),
        ("   ", None),
        ("두 단어", None),
        ("https://", None),
        ("file:///C:/a.txt", None),
        ("ftp://example.com", None),
        ("javascript:alert(1)", None),
        ("mailto:a@b.com", None),
        ("a@b.com", None),
        ("https://good.com@evil.com/", None),
        ("https://example.com:포트", None),
    ],
)
def test_normalize_url(text, expected):
    assert normalize_url(text) == expected


@pytest.mark.parametrize(
    ("resource_type", "target", "expected"),
    [
        (ResourceType.FOLDER, r"C:\Users\나\자소서", "자소서"),
        (ResourceType.FOLDER, "C:\\", "C:\\"),
        (ResourceType.FILE, r"C:\Users\나\이력서.pdf", "이력서.pdf"),
        (ResourceType.FILE, r"\\서버\공유\a.txt", "a.txt"),
        (ResourceType.URL, "https://www.example.com/a/b", "www.example.com"),
    ],
)
def test_default_resource_label(resource_type, target, expected):
    assert default_resource_label(resource_type, target) == expected


def test_new_resource_keeps_given_label_or_uses_default():
    assert new_resource(ResourceType.FILE, r"C:\a.txt").label == "a.txt"
    assert new_resource(ResourceType.FILE, r"C:\a.txt", "  이력서 ").label == "이력서"


def test_add_project_stores_resources():
    resource = new_resource(ResourceType.URL, "https://a.com")

    created = add_project(AppData(), ProjectInput("가", "#000000", resources=(resource,)))

    assert created.resources == [resource]


def test_update_project_replaces_resources_only_when_given():
    resource = new_resource(ResourceType.URL, "https://a.com")
    item = project("가")
    item.resources = [resource]

    update_project(item, ProjectInput("가", "#000000"))
    assert item.resources == [resource]

    update_project(item, ProjectInput("가", "#000000", resources=()))
    assert item.resources == []


def test_complete_project_sets_status_and_time_and_keeps_everything_else():
    item = project("가", milestone(at(11, 20), "제출"), memo="메모")

    complete_project(item, NOW)

    assert item.status is ProjectStatus.DONE
    assert item.completed_at == NOW
    assert item.memo == "메모"
    assert [entry.title for entry in item.milestones] == ["제출"]
    assert sorted_active_projects([item]) == []


def test_delete_project_removes_only_that_project():
    keep = project("가")
    remove = project("나")
    data = AppData(projects=[keep, remove])

    delete_project(data, remove.id)

    assert data.projects == [keep]


def test_delete_unknown_project_changes_nothing():
    keep = project("가")
    data = AppData(projects=[keep])

    delete_project(data, "없음")

    assert data.projects == [keep]


def test_edit_target_is_latest_when_all_done():
    first = milestone(at(10, 1), done=True)
    last = milestone(at(10, 20), done=True)

    assert edit_target_milestone(project("가", last, first)) is last


def test_edit_target_is_none_without_milestones():
    assert edit_target_milestone(project("가")) is None


def test_update_settings_changes_only_given_fields():
    data = AppData(settings=Settings(max_visible=5))

    update_settings(data, always_on_top=False)

    assert data.settings.always_on_top is False
    assert data.settings.max_visible == 5


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (-1, Urgency.OVERDUE),
        (0, Urgency.TODAY),
        (1, Urgency.URGENT),
        (3, Urgency.URGENT),
        (4, Urgency.SOON),
        (7, Urgency.SOON),
        (8, Urgency.CALM),
        (365, Urgency.CALM),
    ],
)
def test_urgency_thresholds(days, expected):
    assert urgency_for_days(days) is expected


def test_current_milestone_is_earliest_pending_regardless_of_list_order():
    later = milestone(at(11, 20), "면접")
    earlier = milestone(at(11, 10), "서류")

    assert current_milestone(project("가", later, earlier)) is earlier


def test_current_milestone_skips_done():
    done = milestone(at(11, 1), "완료됨", done=True)
    pending = milestone(at(11, 20), "남음")

    assert current_milestone(project("가", done, pending)) is pending


def test_current_milestone_prefers_overdue_over_upcoming():
    upcoming = milestone(at(11, 20), "다음")
    overdue = milestone(at(10, 1), "놓침")

    assert current_milestone(project("가", upcoming, overdue)) is overdue


def test_current_milestone_is_none_without_milestones_or_when_all_done():
    assert current_milestone(project("가")) is None
    assert current_milestone(project("가", milestone(at(11, 1), done=True))) is None


def test_dday_info_for_upcoming_milestone():
    target = milestone(at(11, 6, 17, 0), "시제품 시연")

    info = dday_info(project("캡스톤", target), NOW)

    assert info.milestone is target
    assert info.days == 2
    assert info.label == "D-2"
    assert info.urgency is Urgency.URGENT


def test_dday_info_today():
    info = dday_info(project("가", milestone(at(11, 4, 23, 59))), NOW)

    assert info.days == 0
    assert info.label == "D-DAY 23:59"
    assert info.urgency is Urgency.TODAY


def test_dday_info_overdue():
    info = dday_info(project("가", milestone(at(11, 1))), NOW)

    assert info.days == -3
    assert info.label == "D+3"
    assert info.urgency is Urgency.OVERDUE


def test_dday_info_done_milestone_in_the_past_is_not_overdue():
    info = dday_info(
        project("가", milestone(at(10, 1), done=True), milestone(at(11, 30))),
        NOW,
    )

    assert info.urgency is Urgency.CALM
    assert info.days == 26


def test_dday_info_without_milestones():
    info = dday_info(project("가"), NOW)

    assert info == dday_info(project("나"), NOW)
    assert info.milestone is None
    assert info.days is None
    assert info.label == NO_DUE_LABEL
    assert info.urgency is Urgency.NONE


def test_dday_info_when_all_milestones_done_suggests_completion():
    info = dday_info(project("가", milestone(at(10, 1), done=True)), NOW)

    assert info.milestone is None
    assert info.label == ALL_DONE_LABEL
    assert info.urgency is Urgency.NONE


def test_sort_orders_by_current_due_then_no_due():
    result = sorted_active_projects(
        [
            project("기한없음"),
            project("나중", milestone(at(12, 1))),
            project("지남", milestone(at(10, 1))),
            project("곧", milestone(at(11, 5))),
        ]
    )

    assert names(result) == ["지남", "곧", "나중", "기한없음"]


def test_sort_puts_pinned_first_even_without_due():
    result = sorted_active_projects(
        [
            project("급함", milestone(at(11, 4))),
            project("고정-기한없음", pinned=True),
            project("고정-나중", milestone(at(12, 1)), pinned=True),
            project("고정-곧", milestone(at(11, 10)), pinned=True),
        ]
    )

    assert names(result) == ["고정-곧", "고정-나중", "고정-기한없음", "급함"]


def test_sort_uses_name_when_due_is_equal_or_missing():
    same_due = at(11, 10, 17, 0)
    result = sorted_active_projects(
        [
            project("다", milestone(same_due)),
            project("가", milestone(same_due)),
            project("나중B"),
            project("나중a"),
        ]
    )

    assert names(result) == ["가", "다", "나중a", "나중B"]


def test_sort_uses_time_within_the_same_day():
    result = sorted_active_projects(
        [
            project("저녁", milestone(at(11, 10, 18, 0))),
            project("아침", milestone(at(11, 10, 9, 0))),
        ]
    )

    assert names(result) == ["아침", "저녁"]


def test_sort_compares_due_as_instants_across_offsets():
    result = sorted_active_projects(
        [
            project("UTC 10시", milestone(datetime(2026, 11, 10, 10, 0, tzinfo=UTC))),
            project("KST 18시", milestone(datetime(2026, 11, 10, 18, 0, tzinfo=KST))),
        ]
    )

    assert names(result) == ["KST 18시", "UTC 10시"]


def test_sort_uses_current_milestone_not_first_or_done_one():
    result = sorted_active_projects(
        [
            project("가", milestone(at(10, 1), done=True), milestone(at(12, 1))),
            project("나", milestone(at(11, 10))),
        ]
    )

    assert names(result) == ["나", "가"]


def test_sort_treats_all_done_like_no_due():
    result = sorted_active_projects(
        [
            project("가-모두완료", milestone(at(10, 1), done=True)),
            project("나-진행", milestone(at(12, 1))),
            project("다-기한없음"),
        ]
    )

    assert names(result) == ["나-진행", "가-모두완료", "다-기한없음"]


def test_sort_excludes_inactive_and_keeps_input_unchanged():
    items = [
        project("끝남", milestone(at(11, 1)), status=ProjectStatus.DONE),
        project("보관", milestone(at(11, 1)), status=ProjectStatus.ARCHIVED, pinned=True),
        project("나중", milestone(at(12, 1))),
        project("먼저", milestone(at(11, 5))),
    ]
    original = list(items)

    assert names(sorted_active_projects(items)) == ["먼저", "나중"]
    assert items == original


def test_sort_handles_no_projects():
    assert sorted_active_projects([]) == []
