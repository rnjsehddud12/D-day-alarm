"""마감 알림 시점 계산. 보내는 일은 app.py가 트레이로 한다. Qt를 import하지 않는다."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from dday_alarm.logic import (
    days_until,
    format_due,
    has_due_time,
    remaining_text,
    sorted_active_projects,
)
from dday_alarm.models import AppData, Milestone, Project

MAX_LINES = 3


@dataclass(frozen=True, slots=True)
class Notification:
    project_id: str
    project_name: str
    milestone_title: str
    due: datetime


def _offsets_for(project: Project, data: AppData) -> list[int]:
    if project.notify_offsets_hours is not None:
        return project.notify_offsets_hours
    return data.settings.default_notify_offsets_hours


def _notify_at(due: datetime, hours: int, notify_hour: int, now: datetime) -> datetime:
    """알릴 시각. 날짜만 정한 마감은 23:59가 기준이면 밤늦게 울리므로 정해 둔 시각에 알린다.

    하루가 안 되는 시점(3시간 전 등)은 마감 당일의 그 시각이 된다.
    """
    if has_due_time(due, now):
        return due - timedelta(hours=hours)
    day = due.astimezone(now.tzinfo).date() - timedelta(days=hours // 24)
    # 직접 고친 파일의 범위를 벗어난 값 때문에 앱이 멈추지 않게 한다.
    return datetime.combine(day, time(min(max(notify_hour, 0), 23)), tzinfo=now.tzinfo)


def _check_milestone(
    milestone: Milestone, offsets: list[int], notify_hour: int, now: datetime
) -> tuple[bool, bool]:
    """(알림을 보낼지, 기록이 바뀌었는지). 지난 시점을 모두 기록해서 다시 보내지 않는다."""
    pending = [hours for hours in offsets if hours not in milestone.notified_hours]
    passed = [
        hours for hours in pending if now >= _notify_at(milestone.due, hours, notify_hour, now)
    ]
    if not passed:
        return False, False
    milestone.notified_hours = sorted({*milestone.notified_hours, *passed}, reverse=True)
    # 이미 지난 마감은 위젯이 빨갛게 알리고 있으므로 알림을 보내지 않고 기록만 한다.
    return milestone.due > now, True


def take_due_notifications(data: AppData, now: datetime) -> tuple[list[Notification], bool]:
    """이번에 보낼 알림과 저장이 필요한지를 돌려주고, 보낸 기록을 마일스톤에 남긴다.

    앱이 꺼져 있는 동안 72시간과 24시간 시점이 모두 지났어도 알림은 한 번만 보낸다.
    """
    notifications = []
    changed = False
    for project in sorted_active_projects(data.projects):
        offsets = _offsets_for(project, data)
        for milestone in project.milestones:
            if milestone.done:
                continue
            send, updated = _check_milestone(milestone, offsets, data.settings.notify_hour, now)
            changed = changed or updated
            if send:
                notifications.append(
                    Notification(project.id, project.name, milestone.title, milestone.due)
                )
    notifications.sort(key=lambda notification: notification.due)
    return notifications, changed


def notification_line(notification: Notification, now: datetime) -> str:
    name = f"{notification.project_name} · {notification.milestone_title}"
    if has_due_time(notification.due, now):
        return f"{name}: {remaining_text(notification.due - now)} 남음"
    days = days_until(notification.due, now)
    return f"{name}: {days}일 남음" if days > 0 else f"{name}: 오늘"


def notification_body(notifications: list[Notification], now: datetime) -> str:
    """토스트는 하나만 보여주므로 여러 건을 한 알림에 모은다."""
    lines = [notification_line(item, now) for item in notifications[:MAX_LINES]]
    if len(notifications) == 1:
        lines.append(format_due(notifications[0].due, now))
    elif len(notifications) > MAX_LINES:
        lines.append(f"외 {len(notifications) - MAX_LINES}건")
    return "\n".join(lines)
