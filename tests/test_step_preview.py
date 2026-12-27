"""목록에서 현재 단계에 마우스를 올리면 뜨는 차후 단계 미리보기 (SPEC §5.2)."""

from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtWidgets import QApplication

from dday_alarm.models import AppData, Milestone, Project, now_local
from dday_alarm.ui.expanded_list import ExpandedList
from dday_alarm.ui.overview_panel import CalendarState
from dday_alarm.ui.views import PREVIEW_LIMIT, list_rows, list_view


def project(name: str, steps: int, done: int = 0) -> Project:
    due = now_local() + timedelta(days=2)
    milestones = [
        Milestone(title=f"{name}{i}", due=due + timedelta(days=i), done=i < done)
        for i in range(steps)
    ]
    return Project(name=name, color="#4F7CFF", milestones=milestones)


@pytest.fixture
def make_list(qtbot):
    def make(*projects: Project) -> ExpandedList:
        content = ExpandedList(
            list_view(AppData(projects=[*projects]), now_local()), set(), CalendarState()
        )
        qtbot.addWidget(content)
        content.resize(640, 562)
        content.show()
        return content

    return make


def enter(widget) -> None:
    center = QPointF(widget.rect().center())
    QApplication.sendEvent(widget, QEnterEvent(center, center, center))


def leave(widget) -> None:
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def test_upcoming_skips_done_and_current_steps():
    (row,) = list_rows(AppData(projects=[project("a", 4, done=1)]), now_local())

    assert row.step == "a1"
    assert [step.title for step in row.upcoming] == ["a2", "a3"]
    assert row.upcoming_more == 0


def test_long_list_is_cut_with_count():
    (row,) = list_rows(AppData(projects=[project("a", PREVIEW_LIMIT + 3)]), now_local())

    assert len(row.upcoming) == PREVIEW_LIMIT
    assert row.upcoming_more == 2


@pytest.mark.parametrize("steps", [0, 1])
def test_nothing_shows_without_later_steps(make_list, steps):
    content = make_list(project("a", steps))

    enter(content.row_widgets[0].step_line)

    assert not content.preview_timer.isActive()


def test_preview_appears_and_fades_without_moving_rows(qtbot, make_list):
    content = make_list(project("a", 4), project("b", 2))
    line = content.row_widgets[0].step_line
    before = [row.geometry() for row in content.row_widgets]

    enter(line)
    assert content.preview.isHidden()  # 스치기만 하면 뜨지 않는다.
    qtbot.waitUntil(lambda: content.preview.animation.currentValue() == 1.0)
    assert content.preview.isVisible()
    assert [row.geometry() for row in content.row_widgets] == before

    leave(line)
    qtbot.waitUntil(content.preview.isHidden)


def test_brushing_past_does_not_show_preview(qtbot, make_list):
    content = make_list(project("a", 4))
    line = content.row_widgets[0].step_line

    enter(line)
    leave(line)

    assert not content.preview_timer.isActive()
    assert content.preview.isHidden()


def test_preview_goes_above_when_there_is_no_room_below(make_list):
    content = make_list(*(project(name, 6) for name in "abcdef"))
    row = content.row_widgets[-1]

    content.preview.show_for(row.view, row.step_line)

    top = row.step_line.mapTo(content, row.step_line.rect().topLeft()).y()
    assert content.preview.geometry().bottom() <= top
    assert content.rect().contains(content.preview.geometry())


def test_clicking_the_line_still_opens_the_project(qtbot, make_list):
    content = make_list(project("a", 4))
    line = content.row_widgets[0].step_line

    with qtbot.waitSignal(content.project_clicked, timeout=1000) as caught:
        center = line.mapTo(content, line.rect().center())
        qtbot.mouseClick(content.windowHandle(), Qt.MouseButton.LeftButton, pos=center)

    assert caught.args == [content.rows[0].project_id]


def test_scrolling_hides_preview(qtbot, make_list):
    content = make_list(*(project(str(i), 3) for i in range(10)))
    enter(content.row_widgets[0].step_line)
    qtbot.waitUntil(content.preview.isVisible)

    content.scroll.verticalScrollBar().setValue(40)

    qtbot.waitUntil(content.preview.isHidden)
