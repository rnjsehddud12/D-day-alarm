"""펼친 목록 왼쪽의 요약, 미니 달력, 선택한 날짜, 다가오는 일정."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from dday_alarm.logic import Urgency
from dday_alarm.models import AppData, Milestone, MilestoneKind, Project, ProjectStatus, Theme
from dday_alarm.ui import theme
from dday_alarm.ui.expanded_list import MIN_HEIGHT, ExpandedList
from dday_alarm.ui.overview_panel import CalendarState, OverviewPanel
from dday_alarm.ui.views import (
    entries_on,
    list_view,
    month_grid,
    next_from,
    overview_view,
    relative_day,
    selected_entries,
    shift_month,
    upcoming_after,
    weekday_name,
)

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 22, 10, 0, tzinfo=KST)
TODAY = NOW.date()


def milestone(days: int, title: str = "단계", done: bool = False, hour: int = 23, **fields):
    due = datetime(2026, 11, 22, hour, 59 if hour == 23 else 0, tzinfo=KST) + timedelta(days=days)
    return Milestone(title=title, due=due, done=done, **fields)


def project(name: str, *milestones: Milestone, **fields) -> Project:
    return Project(name=name, color="#4F7CFF", milestones=list(milestones), **fields)


def view_of(*projects: Project, now: datetime = NOW):
    return overview_view(AppData(projects=list(projects)), now)


def test_summary_counts_pending_steps_at_the_boundaries():
    view = view_of(
        project("가", milestone(-1), milestone(0), milestone(1), milestone(7), milestone(8)),
        project("나", milestone(-3, done=True), milestone(0, done=True), milestone(3, done=True)),
        project("끝", milestone(-1), status=ProjectStatus.DONE),
        project("보관", milestone(0), status=ProjectStatus.ARCHIVED),
    )

    assert (view.overdue_count, view.today_count, view.week_count) == (1, 1, 2)


def test_summary_changes_at_midnight():
    item = project("가", milestone(0))
    before = view_of(item, now=NOW.replace(hour=23, minute=59))
    after = view_of(item, now=NOW.replace(hour=0) + timedelta(days=1))

    assert (before.today_count, before.overdue_count) == (1, 0)
    assert (after.today_count, after.overdue_count) == (0, 1)


def test_entries_are_sorted_by_due_and_carry_step_position_and_time():
    view = view_of(
        project("나", milestone(2, "발표", hour=17)),
        project("가", milestone(9), milestone(2, "시연", hour=9, kind=MilestoneKind.WAYPOINT)),
    )

    first, second = entries_on(view, TODAY + timedelta(days=2))

    assert (first.name, first.title, first.facts) == ("가", "시연", ("경유", "단계 1/2", "09:00"))
    assert (second.name, second.facts) == ("나", ("목적지", "17:00"))
    assert (first.label, first.urgency) == ("D-2", Urgency.URGENT)


def test_day_is_in_the_local_time_zone():
    due = datetime(2026, 11, 23, 20, 0, tzinfo=UTC)  # 한국 시간으로 24일 05:00
    view = view_of(project("가", Milestone(title="제출", due=due)))

    assert view.entries[0].day == date(2026, 11, 24)


def test_today_label_leaves_out_time_already_in_facts():
    [entry] = view_of(project("가", milestone(0, hour=18))).entries

    assert (entry.label, entry.facts[-1]) == ("D-DAY", "18:00")


def test_upcoming_skips_selected_day_and_finished_steps_and_is_limited():
    view = view_of(
        project("가", milestone(0, "오늘"), milestone(1, "완료", done=True)),
        project("나", *[milestone(day, f"{day}일") for day in range(2, 9)]),
    )

    assert [entry.title for entry in upcoming_after(view, TODAY)] == ["2일", "3일", "4일", "5일"]


@pytest.mark.parametrize("month", range(1, 13))
def test_month_grid_is_six_weeks_from_sunday_and_covers_the_month(month):
    days = month_grid(2026, month)

    assert len(days) == 42
    assert weekday_name(days[0]) == "일"
    assert days[0] <= date(2026, month, 1) <= days[6]
    assert sum(day.month == month for day in days) >= 28


@pytest.mark.parametrize(
    ("start", "step", "expected"),
    [((2026, 12), 1, (2027, 1)), ((2026, 1), -1, (2025, 12)), ((2026, 5), 1, (2026, 6))],
)
def test_shift_month(start, step, expected):
    assert shift_month(*start, step) == expected


def test_relative_day_and_weekday():
    assert relative_day(TODAY, TODAY) == "오늘"
    assert relative_day(TODAY + timedelta(days=2), TODAY) == "2일 후"
    assert relative_day(TODAY - timedelta(days=1), TODAY) == "1일 전"
    assert weekday_name(date(2026, 11, 24)) == "화"


@pytest.fixture
def make_panel(qtbot):
    def make(*projects: Project, state: CalendarState | None = None) -> OverviewPanel:
        panel = OverviewPanel(view_of(*projects), state or CalendarState())
        panel.resize(panel.width(), MIN_HEIGHT)
        qtbot.addWidget(panel)
        panel.grab()  # 누를 수 있는 자리는 그릴 때 정해진다.
        return panel

    return make


def click(panel: OverviewPanel, *key) -> None:
    area = next(area for area, found in panel._hits if found[: len(key)] == key)
    QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=area.center().toPoint())
    panel.grab()


def test_starts_on_today_and_selects_clicked_day(qtbot, make_panel):
    panel = make_panel(project("가", milestone(2)))
    assert (panel.selected, panel.month) == (TODAY, (2026, 11))

    with qtbot.waitSignal(panel.date_selected) as signal:
        click(panel, "day", TODAY + timedelta(days=2))

    assert signal.args == [TODAY + timedelta(days=2)]
    assert panel.selected == TODAY + timedelta(days=2)


def test_month_buttons_move_without_changing_selection(make_panel):
    panel = make_panel()

    click(panel, "month", 1)
    click(panel, "month", 1)
    assert (panel.month, panel.selected) == ((2027, 1), TODAY)

    click(panel, "month", -1)
    assert panel.month == (2026, 12)


def test_clicking_a_day_of_the_next_month_stays_on_this_month(make_panel):
    panel = make_panel()

    click(panel, "day", date(2026, 12, 1))

    assert (panel.selected, panel.month) == (date(2026, 12, 1), (2026, 11))


def test_entry_opens_project_and_upcoming_moves_calendar(qtbot, make_panel):
    item = project("가", milestone(0), milestone(16))
    panel = make_panel(item)

    with qtbot.waitSignal(panel.entry_clicked) as signal:
        click(panel, "entry")
    assert signal.args == [item.id]

    click(panel, "upcoming")
    assert (panel.selected, panel.month) == (date(2026, 12, 8), (2026, 12))


def test_right_click_and_empty_space_do_nothing(make_panel):
    panel = make_panel()
    clicked = []
    panel.date_selected.connect(clicked.append)
    area = next(area for area, key in panel._hits if key[0] == "day")

    QTest.mouseClick(panel, Qt.MouseButton.RightButton, pos=area.center().toPoint())
    QTest.mouseClick(panel, Qt.MouseButton.LeftButton, pos=QPointF(5, 5).toPoint())

    assert clicked == []


@pytest.mark.parametrize("selected", list(Theme))
def test_crowded_day_and_long_names_paint_without_errors(make_panel, selected):
    theme.set_theme(selected)
    long = [project("가" * 80, milestone(0, "나" * 80, hour=17), milestone(3)) for _ in range(6)]

    panel = make_panel(*long, project("끝낸 단계", milestone(0, done=True)))

    assert sum(key[0] == "entry" for _, key in panel._hits) == 3


@pytest.mark.parametrize("height", [1, 200, 340, 420])
def test_short_window_paints_without_errors(make_panel, height):
    panel = make_panel(project("가", milestone(0), *[milestone(day) for day in range(1, 6)]))
    panel.resize(panel.width(), height)

    assert not panel.grab().isNull()


def test_list_marks_projects_due_on_selected_day(qtbot):
    data = AppData(projects=[project("오늘", milestone(0)), project("모레", milestone(2))])
    content = ExpandedList(list_view(data, NOW), set(), CalendarState())
    qtbot.addWidget(content)
    assert [row.is_marked() for row in content.row_widgets] == [True, False]

    content.overview.select(TODAY + timedelta(days=2))

    assert [row.is_marked() for row in content.row_widgets] == [False, True]


def test_selected_day_counts_from_the_selected_day():
    view = view_of(project("가", milestone(5, "제출"), milestone(5, "끝낸 일", done=True)))
    day = TODAY + timedelta(days=5)

    labels = [(entry.label, entry.urgency) for entry in selected_entries(view, day)]

    assert labels == [("D-DAY", Urgency.TODAY), (theme.TEXT_STEP_DONE, Urgency.NONE)]


@pytest.mark.parametrize(
    ("day", "expected"),
    [(3, ("제출", "D-2")), (-4, ("지난 일", "D-3")), (5, ("발표", "D-7")), (12, None)],
)
def test_next_deadline_is_counted_from_the_selected_day(day, expected):
    view = view_of(
        project(
            "가",
            milestone(-1, "지난 일"),
            milestone(4, "끝낸 일", done=True),
            milestone(5, "제출"),
            milestone(12, "발표"),
        )
    )

    entry = next_from(view, TODAY + timedelta(days=day))

    assert (None if entry is None else (entry.title, entry.label)) == expected


def test_upcoming_stays_on_today_when_another_day_is_selected(make_panel):
    panel = make_panel(project("가", milestone(2), milestone(9)))

    def upcoming():
        return [key[2] for _, key in panel._hits if key[0] == "upcoming"]

    before = upcoming()
    click(panel, "day", TODAY + timedelta(days=5))

    assert before == upcoming() == [TODAY + timedelta(days=2), TODAY + timedelta(days=9)]


def test_empty_day_offers_the_next_deadline_except_today(qtbot, make_panel):
    item = project("가", milestone(9))
    panel = make_panel(item)
    assert not any(key[0] == "entry" for _, key in panel._hits)

    click(panel, "day", TODAY + timedelta(days=5))

    with qtbot.waitSignal(panel.entry_clicked) as signal:
        click(panel, "entry")
    assert signal.args == [item.id]
