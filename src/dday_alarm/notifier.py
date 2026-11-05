"""마감 알림 시점 계산. 보내는 일은 app.py가 트레이로 한다. Qt를 import하지 않는다."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from dday_alarm.logic import format_due, remaining_text, sorted_active_projects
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


def _check_milestone(milestone: Milestone, offsets: list[int], now: datetime) -> tuple[bool, bool]:
    """(알림을 보낼지, 기록이 바뀌었는지). 지난 시점을 모두 기록해서 다시 보내지 않는다."""
    pending = [hours for hours in offsets if hours not in milestone.notified_hours]
    passed = [hours for hours in pending if now >= milestone.due - timedelta(hours=hours)]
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
            send, updated = _check_milestone(milestone, offsets, now)
            changed = changed or updated
            if send:
                notifications.append(
                    Notification(project.id, project.name, milestone.title, milestone.due)
                )
    notifications.sort(key=lambda notification: notification.due)
    return notifications, changed


def notification_line(notification: Notification, now: datetime) -> str:
    left = remaining_text(notification.due - now)
    return f"{notification.project_name} · {notification.milestone_title}: {left} 남음"


def notification_body(notifications: list[Notification], now: datetime) -> str:
    """토스트는 하나만 보여주므로 여러 건을 한 알림에 모은다."""
    lines = [notification_line(item, now) for item in notifications[:MAX_LINES]]
    if len(notifications) == 1:
        lines.append(format_due(notifications[0].due, now))
    elif len(notifications) > MAX_LINES:
        lines.append(f"외 {len(notifications) - MAX_LINES}건")
    return "\n".join(lines)
