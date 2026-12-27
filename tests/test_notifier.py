from datetime import datetime, timedelta, timezone

import pytest

from dday_alarm.models import AppData, Milestone, Project, ProjectStatus, Settings
from dday_alarm.notifier import Notification, notification_body, take_due_notifications

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)


def milestone_in(hours: float, title: str = "제출", **fields) -> Milestone:
    return Milestone(title=title, due=NOW + timedelta(hours=hours), **fields)


def data_with(*milestones: Milestone, name: str = "캡스톤", **fields) -> AppData:
    project = Project(name=name, color="#000000", milestones=list(milestones), **fields)
    return AppData(projects=[project])


@pytest.mark.parametrize(
    ("hours_left", "sent", "recorded"),
    [
        pytest.param(100, False, [], id="before-first-offset"),
        pytest.param(72.01, False, [], id="just-before-72h"),
        pytest.param(72, True, [72], id="exactly-72h"),
        pytest.param(50, True, [72], id="between-72h-and-24h"),
        pytest.param(24, True, [72, 24], id="startup-at-24h-records-both"),
        pytest.param(2, True, [72, 24, 3], id="startup-at-2h-records-all"),
    ],
)
def test_offsets_passed_are_recorded_and_sent_once(hours_left, sent, recorded):
    target = milestone_in(hours_left)
    data = data_with(target)

    notifications, changed = take_due_notifications(data, NOW)

    assert bool(notifications) is sent
    assert changed is sent
    assert target.notified_hours == recorded


def test_same_offset_is_not_sent_twice():
    data = data_with(milestone_in(50))
    take_due_notifications(data, NOW)

    notifications, changed = take_due_notifications(data, NOW + timedelta(minutes=1))

    assert notifications == []
    assert changed is False


def test_next_offset_is_sent_when_time_comes():
    data = data_with(milestone_in(50))
    take_due_notifications(data, NOW)

    notifications, _ = take_due_notifications(data, NOW + timedelta(hours=26))

    assert len(notifications) == 1


def test_record_survives_restart_through_notified_hours():
    data = data_with(milestone_in(50, notified_hours=[72]))

    assert take_due_notifications(data, NOW) == ([], False)


def test_overdue_milestone_is_recorded_without_notification():
    target = milestone_in(-1)

    notifications, changed = take_due_notifications(data_with(target), NOW)

    assert notifications == []
    assert changed is True
    assert target.notified_hours == [72, 24, 3]


def test_due_exactly_now_is_not_notified():
    assert take_due_notifications(data_with(milestone_in(0)), NOW)[0] == []


def test_done_milestone_is_skipped():
    target = milestone_in(2, done=True)

    assert take_due_notifications(data_with(target), NOW) == ([], False)
    assert target.notified_hours == []


@pytest.mark.parametrize("status", [ProjectStatus.DONE, ProjectStatus.ARCHIVED])
def test_inactive_project_is_skipped(status):
    data = data_with(milestone_in(2), status=status)

    assert take_due_notifications(data, NOW) == ([], False)


def test_project_offsets_override_settings():
    target = milestone_in(10)
    data = data_with(target, notify_offsets_hours=[1])

    assert take_due_notifications(data, NOW) == ([], False)
    assert target.notified_hours == []


def test_settings_offsets_are_used_by_default():
    target = milestone_in(10)
    data = data_with(target)
    data.settings = Settings(default_notify_offsets_hours=[12])

    notifications, _ = take_due_notifications(data, NOW)

    assert len(notifications) == 1


def test_each_milestone_is_checked_and_result_is_sorted_by_due():
    later = milestone_in(10, "나중")
    sooner = milestone_in(2, "먼저")
    data = data_with(later, sooner)

    notifications, _ = take_due_notifications(data, NOW)

    assert [item.milestone_title for item in notifications] == ["먼저", "나중"]


def test_notification_carries_project_identity():
    data = data_with(milestone_in(2))

    [notification], _ = take_due_notifications(data, NOW)

    assert notification.project_id == data.projects[0].id
    assert notification.project_name == "캡스톤"


def make(title: str, hours: float) -> Notification:
    return Notification("p", "캡스톤", title, NOW + timedelta(hours=hours))


def test_single_notification_body_shows_time_left_and_due_date():
    assert notification_body([make("시연", 2)], NOW) == (
        "캡스톤 · 시연: 2시간 남음\n11월 4일 (수) 16:20"
    )


def test_several_notifications_are_listed():
    assert notification_body([make("가", 2), make("나", 26)], NOW) == (
        "캡스톤 · 가: 2시간 남음\n캡스톤 · 나: 1일 2시간 남음"
    )


def test_many_notifications_are_cut_off_with_count():
    body = notification_body([make(str(i), i + 1) for i in range(5)], NOW)

    assert body.splitlines()[-1] == "외 2건"
    assert len(body.splitlines()) == 4


def sent_times(due: datetime, offsets: list[int], notify_hour: int = 9) -> list[str]:
    """마감 나흘 전부터 분마다 확인했을 때 알림이 간 시각."""
    data = data_with(Milestone(title="제출", due=due))
    data.settings = Settings(default_notify_offsets_hours=offsets, notify_hour=notify_hour)
    now, sent = due - timedelta(days=4), []
    while now <= due + timedelta(hours=1):
        if take_due_notifications(data, now)[0]:
            sent.append(f"{now:%m-%d %H:%M}")
        now += timedelta(minutes=1)
    return sent


def test_date_only_deadline_is_announced_at_chosen_hour():
    due = datetime(2027, 1, 8, 23, 59, tzinfo=KST)

    # 하루가 안 되는 시점은 당일에 한 번으로 모은다.
    assert sent_times(due, [72, 24, 3, 1]) == ["01-05 09:00", "01-07 09:00", "01-08 09:00"]
    assert sent_times(due, [24], notify_hour=20) == ["01-07 20:00"]
    assert sent_times(due, []) == []


def test_timed_deadline_still_counts_back_from_its_time():
    due = datetime(2027, 1, 8, 17, 0, tzinfo=KST)

    assert sent_times(due, [24, 3]) == ["01-07 17:00", "01-08 14:00"]


@pytest.mark.parametrize("hour", [-1, 24, 99])
def test_out_of_range_hour_in_file_does_not_crash(hour):
    assert sent_times(datetime(2027, 1, 8, 23, 59, tzinfo=KST), [24], notify_hour=hour)


@pytest.mark.parametrize(("days", "text"), [(3, "3일 남음"), (0, "오늘")])
def test_date_only_notification_counts_days(days, text):
    due = datetime(2027, 1, 8, 23, 59, tzinfo=KST)
    now = datetime(2027, 1, 8 - days, 9, 0, tzinfo=KST)

    body = notification_body([Notification("id", "과제", "제출", due)], now)

    assert body.splitlines()[0] == f"과제 · 제출: {text}"
