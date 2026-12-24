"""펼침 목록, 상세 패널, 호버와 닫기 동작. 실제 창을 화면 밖 모드에서 띄워 확인한다."""

from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QEnterEvent, QKeyEvent
from PySide6.QtWidgets import QApplication, QScrollBar, QWidget

from dday_alarm import app as app_module
from dday_alarm import launcher, storage
from dday_alarm.app import AppController
from dday_alarm.logic import find_project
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
    now_local,
)
from dday_alarm.ui import shell as shell_module
from dday_alarm.ui import theme
from dday_alarm.ui.detail_panel import DetailPanel
from dday_alarm.ui.expanded_list import MIN_HEIGHT, ExpandedList
from dday_alarm.ui.overlay import SCROLL_ROWS
from dday_alarm.ui.shell import LIST_PANEL_WIDTH, PANEL_WIDTH, Mode, PanelWindow


def project(name: str, *days: float, **fields) -> Project:
    now = now_local()
    milestones = [Milestone(title=f"단계{d}", due=now + timedelta(days=d)) for d in days]
    return Project(name=name, color="#4F7CFF", milestones=milestones, **fields)


@pytest.fixture
def cursor(monkeypatch):
    """커서 위치를 테스트에서 정한다. 기본은 모든 창의 바깥."""
    state = {"position": QPoint(-5000, -5000)}
    monkeypatch.setattr(shell_module.QCursor, "pos", lambda *_: state["position"])
    return state


@pytest.fixture
def make_controller(qapp, cursor):
    created = []

    def make(*projects: Project, **settings) -> AppController:
        fast = {
            "hover_expand_ms": 1,
            "collapse_delay_ms": 1,
            "default_notify_offsets_hours": [],
            **settings,
        }
        controller = AppController(AppData(settings=Settings(**fast), projects=list(projects)))
        controller.start()
        created.append(controller)
        return controller

    yield make
    for controller in created:
        controller.refresh_timer.stop()
        controller.fullscreen_timer.stop()
        controller.tray.hide()
        controller.shell.collapse()
        controller.overlay.deleteLater()


@pytest.fixture
def controller(make_controller):
    return make_controller(project("캡스톤", 2, 10), project("전기기사", 6), project("기한없음"))


def enter(widget) -> None:
    point = QPointF(5, 5)
    QApplication.sendEvent(widget, QEnterEvent(point, point, point))


def leave(widget) -> None:
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def press_escape(widget) -> None:
    QApplication.sendEvent(
        widget,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
    )


def hover_open(qtbot, controller, cursor) -> None:
    """실제처럼 커서를 위젯 위에 두고 펼친다. 펼친 뒤에도 커서는 패널 안에 있다."""
    cursor["position"] = controller.overlay.frameGeometry().center()
    enter(controller.overlay)
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.LIST, timeout=2000)


@pytest.fixture
def app_lost_focus(monkeypatch):
    """다른 앱을 클릭한 상태: 활성 창이 없다."""
    monkeypatch.setattr(shell_module.QApplication, "activeWindow", staticmethod(lambda: None))


def click_outside(qtbot, controller) -> None:
    controller.shell.panel.deactivated.emit()
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.COLLAPSED, timeout=2000)


def content(controller):
    return controller.shell.panel.content()


def test_hover_opens_list_after_delay_and_replaces_collapsed_widget(qtbot, controller, cursor):
    assert controller.shell.mode is Mode.COLLAPSED

    hover_open(qtbot, controller, cursor)

    assert isinstance(content(controller), ExpandedList)
    assert controller.shell.panel.isVisible()
    assert not controller.overlay.isVisible()


def test_passing_over_widget_does_not_open(qtbot, make_controller):
    controller = make_controller(project("가", 1), hover_expand_ms=200)

    enter(controller.overlay)
    leave(controller.overlay)
    qtbot.wait(260)

    assert controller.shell.mode is Mode.COLLAPSED


def test_hover_delay_uses_setting(make_controller):
    controller = make_controller(project("가", 1), hover_expand_ms=321, collapse_delay_ms=654)

    assert controller.shell.expand_timer.interval() == 321
    assert controller.shell.collapse_timer.interval() == 654


def test_empty_widget_does_not_expand_on_hover(qtbot, make_controller):
    controller = make_controller()

    enter(controller.overlay)
    qtbot.wait(20)

    assert controller.shell.mode is Mode.COLLAPSED


def test_leaving_panel_collapses_after_delay(qtbot, controller, cursor):
    hover_open(qtbot, controller, cursor)
    enter(controller.shell.panel)

    cursor["position"] = QPoint(-5000, -5000)
    leave(controller.shell.panel)
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.COLLAPSED, timeout=2000)

    assert controller.overlay.isVisible()
    assert controller.shell.panel is None


def test_coming_back_before_delay_keeps_panel_open(qtbot, make_controller, cursor):
    controller = make_controller(project("가", 1), collapse_delay_ms=200)
    hover_open(qtbot, controller, cursor)
    enter(controller.shell.panel)

    leave(controller.shell.panel)
    enter(controller.shell.panel)
    qtbot.wait(260)

    assert controller.shell.mode is Mode.LIST


def test_panel_stays_open_while_cursor_is_inside_even_after_leave_event(qtbot, controller, cursor):
    hover_open(qtbot, controller, cursor)
    enter(controller.shell.panel)
    cursor["position"] = controller.shell.panel.frameGeometry().center()

    leave(controller.shell.panel)
    qtbot.wait(30)

    assert controller.shell.mode is Mode.LIST


def test_mouse_gone_before_enter_event_still_collapses(qtbot, controller, cursor):
    """창이 뜬 뒤 마우스가 안에서 움직이지 않고 나가면 Enter도 Leave도 오지 않는다."""
    hover_open(qtbot, controller, cursor)

    cursor["position"] = QPoint(-5000, -5000)
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.COLLAPSED, timeout=2000)


def test_panel_waits_for_enter_while_cursor_is_inside(qtbot, make_controller, cursor):
    controller = make_controller(project("가", 1))
    cursor["position"] = QPoint(-5000, -5000)
    controller.shell.show_list()
    panel = controller.shell.panel
    cursor["position"] = panel.frameGeometry().center()

    qtbot.wait(30)
    assert controller.shell.mode is Mode.LIST

    cursor["position"] = QPoint(-5000, -5000)
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.COLLAPSED, timeout=2000)


def test_collapse_does_not_reopen_while_cursor_stays_on_widget(qtbot, controller, cursor):
    hover_open(qtbot, controller, cursor)
    enter(controller.shell.panel)
    cursor["position"] = controller.overlay.frameGeometry().center()

    press_escape(controller.shell.panel)
    enter(controller.overlay)
    qtbot.wait(20)

    assert controller.shell.mode is Mode.COLLAPSED

    leave(controller.overlay)
    enter(controller.overlay)
    qtbot.waitUntil(lambda: controller.shell.mode is Mode.LIST, timeout=2000)


def test_pressing_on_widget_cancels_pending_hover(qtbot, make_controller):
    controller = make_controller(project("가", 1), hover_expand_ms=50)
    enter(controller.overlay)

    controller.overlay.pressed.emit()
    qtbot.wait(90)

    assert controller.shell.mode is Mode.COLLAPSED


def test_panel_opens_at_dragged_position(make_controller):
    controller = make_controller(project("가", 1))
    area = QApplication.primaryScreen().availableGeometry()
    controller.overlay.set_custom_position(QPoint(area.left() + 500, area.top() + 60))

    controller.shell.show_list(pinned=True)

    panel = controller.shell.panel.frameGeometry()
    assert panel.top() == area.top() + 60
    assert panel.right() == controller.overlay.frameGeometry().right()


def test_list_shows_all_active_projects_with_count(qtbot, make_controller):
    controller = make_controller(*[project(f"p{i}", i + 1) for i in range(6)], max_visible=2)

    controller.shell.show_list(pinned=True)

    assert len(content(controller).row_widgets) == 6


def test_panel_is_on_top_when_setting_is_on_and_not_otherwise(qapp):
    on = PanelWindow(0.9, True)
    off = PanelWindow(0.9, False)

    assert on.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not off.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert on.windowFlags() & Qt.WindowType.Tool
    on.deleteLater()
    off.deleteLater()


def test_panel_keeps_right_edge_at_widget_and_stays_on_screen(controller):
    controller.shell.show_list(pinned=True)
    panel = controller.shell.panel

    right = controller.overlay.frameGeometry().right()
    assert panel.width() == LIST_PANEL_WIDTH
    assert panel.frameGeometry().right() == right
    assert panel.frameGeometry().top() == controller.overlay.frameGeometry().top()

    controller.open_detail(controller._data.projects[0].id)

    assert panel.width() == PANEL_WIDTH
    assert panel.frameGeometry().right() == right


def test_panel_height_is_limited_to_screen(make_controller):
    projects = [project(f"p{i}", i + 1) for i in range(60)]
    controller = make_controller(*projects)

    controller.shell.show_list(pinned=True)

    panel = controller.shell.panel
    area = QApplication.primaryScreen().availableGeometry()
    assert panel.frameGeometry().bottom() <= area.bottom()
    assert panel.frameGeometry().top() >= area.top()


def test_panel_moves_inside_screen_when_anchor_is_off_screen(qapp):
    panel = PanelWindow(0.9, True)
    area = QApplication.primaryScreen().availableGeometry()

    panel.set_anchor(QPoint(area.left() + 10, area.top() + 10))

    assert panel.frameGeometry().left() >= area.left()
    panel.deleteLater()


def test_scroll_position_survives_rebuild(make_controller):
    controller = make_controller(*[project(f"p{i}", i + 1) for i in range(60)])
    controller.shell.show_list(pinned=True)
    bar = content(controller).scroll.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    value = bar.value()

    controller.shell.rebuild()

    assert content(controller).scroll.verticalScrollBar().value() == value


class WindowEvents(QObject):
    """최상위 창의 표시와 숨김을 순서대로 기록한다."""

    def __init__(self) -> None:
        super().__init__()
        self.events: list[tuple[str, str]] = []

    def eventFilter(self, watched, event):
        if isinstance(watched, QWidget) and watched.isWindow():
            if event.type() == QEvent.Type.Show:
                self.events.append(("show", type(watched).__name__))
            elif event.type() == QEvent.Type.Hide:
                self.events.append(("hide", type(watched).__name__))
        return False


@pytest.fixture
def window_events(qapp):
    recorder = WindowEvents()
    qapp.installEventFilter(recorder)
    yield recorder.events
    qapp.removeEventFilter(recorder)


def rebuild_actions(controller) -> list:
    return [
        lambda: content(controller).milestone_buttons[0].click(),
        lambda: content(controller).pin_button.click(),
        lambda: content(controller).time_button.click(),
        lambda: controller.shell.rebuild(),
    ]


@pytest.mark.parametrize("action_index", range(4))
def test_detail_panel_keeps_full_height_when_content_is_rebuilt(controller, action_index):
    """내용을 다시 만들 때 높이가 1px로 줄어 패널이 사라지던 버그."""
    controller.open_detail(controller._data.projects[0].id)
    assert controller.shell.panel.height() > 100

    rebuild_actions(controller)[action_index]()

    panel = controller.shell.panel
    assert panel.height() > 100
    assert panel.height() >= content(controller).sizeHint().height() - 1
    assert content(controller).isVisible()


def test_list_keeps_full_height_when_row_is_selected(controller):
    controller.shell.show_list()
    before = controller.shell.panel.height()

    select(controller, 0)

    # 작업 바는 목록 아래 빈자리에 들어간다.
    assert controller.shell.panel.height() == before
    assert content(controller).delete_button.isVisible()
    assert content(controller).isVisible()

    select(controller, 0)
    assert controller.shell.panel.height() == before


def test_panel_height_fits_new_content_when_switching_views(controller):
    controller.shell.show_list(pinned=True)
    list_height = controller.shell.panel.height()

    controller.open_detail(controller._data.projects[0].id)
    assert controller.shell.panel.height() > 100

    content(controller).back_button.click()
    assert controller.shell.panel.height() == list_height


def test_rebuild_shows_new_content_in_one_step_without_a_partial_frame(controller):
    controller.open_detail(controller._data.projects[0].id)
    panel = controller.shell.panel

    controller.shell.rebuild()

    assert panel.updatesEnabled()
    assert content(controller).isVisible()
    assert all(
        child.isVisible()
        for child in content(controller).findChildren(QWidget)
        # 스크롤바는 내용이 넘칠 때만 나타나므로 제외한다.
        if not child.isHidden() and not isinstance(child, QScrollBar)
    )


def test_opening_panel_shows_it_before_hiding_widget(controller, window_events):
    window_events.clear()

    controller.shell.show_list()

    assert window_events.index(("show", "PanelWindow")) < window_events.index(
        ("hide", "OverlayWidget")
    )


def test_closing_panel_shows_widget_before_hiding_panel(controller, window_events):
    controller.shell.show_list(pinned=True)
    window_events.clear()

    controller.shell.collapse()

    assert window_events.index(("show", "OverlayWidget")) < window_events.index(
        ("hide", "PanelWindow")
    )


def test_switching_views_inside_panel_never_hides_a_window(controller, window_events):
    controller.shell.show_list(pinned=True)
    window_events.clear()

    controller.open_detail(controller._data.projects[0].id)
    content(controller).pin_button.click()
    content(controller).back_button.click()

    assert ("hide", "PanelWindow") not in window_events
    assert ("hide", "OverlayWidget") not in window_events


def test_always_on_top_change_does_not_hide_widget(controller, window_events):
    window_events.clear()

    controller.always_on_top_action.trigger()

    assert window_events == []
    assert not controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert controller.overlay.isVisible()

    controller.always_on_top_action.trigger()
    assert controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert window_events == []


def test_always_on_top_setting_reaches_native_window(controller):
    controller.always_on_top_action.trigger()

    handle = controller.overlay.windowHandle()
    assert not handle.flags() & Qt.WindowType.WindowStaysOnTopHint

    controller.always_on_top_action.trigger()
    assert handle.flags() & Qt.WindowType.WindowStaysOnTopHint


def test_always_on_top_change_while_hidden_still_applies(controller):
    controller.hide_widget()

    controller.always_on_top_action.trigger()
    controller.show_widget()

    assert not controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not controller.overlay.windowHandle().flags() & Qt.WindowType.WindowStaysOnTopHint


def test_click_row_in_list_opens_detail(controller):
    controller.shell.show_list()
    row = content(controller).row_widgets[0]

    row.clicked.emit()

    assert controller.shell.mode is Mode.DETAIL
    assert isinstance(content(controller), DetailPanel)
    assert content(controller).view.project_id == row.view.project_id


def test_click_row_on_collapsed_widget_opens_detail_directly(controller):
    target = controller._data.projects[0]

    controller.overlay.row_clicked.emit(target.id)

    assert controller.shell.mode is Mode.DETAIL
    assert controller.shell.detail_id == target.id


def test_detail_stays_open_when_mouse_leaves(qtbot, controller):
    controller.open_detail(controller._data.projects[0].id)
    panel = controller.shell.panel

    enter(panel)
    leave(panel)
    qtbot.wait(20)

    assert controller.shell.mode is Mode.DETAIL


def test_escape_closes_detail(controller):
    controller.open_detail(controller._data.projects[0].id)

    press_escape(controller.shell.panel)

    assert controller.shell.mode is Mode.COLLAPSED
    assert controller.overlay.isVisible()


def test_clicking_another_app_closes_detail(qtbot, controller, app_lost_focus):
    controller.open_detail(controller._data.projects[0].id)

    click_outside(qtbot, controller)

    assert controller.shell.mode is Mode.COLLAPSED


def test_activation_moving_between_own_windows_keeps_detail_open(qtbot, controller):
    """수정 창을 닫는 순간처럼 우리 앱에 활성 창이 있으면 바깥 클릭이 아니다."""
    controller.open_detail(controller._data.projects[0].id)
    controller.shell.panel.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is not None, timeout=2000)

    controller.shell.panel.deactivated.emit()
    qtbot.wait(100)

    assert controller.shell.mode is Mode.DETAIL


def test_window_that_was_never_active_does_not_count_as_outside_click(qapp):
    panel = PanelWindow(0.9, True)
    fired = []
    panel.deactivated.connect(lambda: fired.append(1))

    QApplication.sendEvent(panel, QEvent(QEvent.Type.ActivationChange))

    assert fired == []
    panel.deleteLater()


def test_opening_dialog_from_detail_does_not_count_as_outside_click(
    qapp, controller, app_lost_focus
):
    project_id = controller._data.projects[0].id
    controller.open_detail(project_id)
    seen = []

    def act() -> None:
        # 다른 앱을 클릭한 것처럼 보여도 모달 창이 떠 있으면 닫지 않는다.
        controller.shell.panel.deactivated.emit()
        QTimer.singleShot(120, finish)

    def finish() -> None:
        seen.append(controller.shell.mode)
        controller._project_dialog.reject()

    QTimer.singleShot(0, act)
    content(controller).edit_clicked.emit()

    assert seen == [Mode.DETAIL]
    assert controller.shell.mode is Mode.DETAIL


def test_close_and_back_buttons(controller):
    controller.open_detail(controller._data.projects[0].id)

    content(controller).back_button.click()
    assert controller.shell.mode is Mode.LIST

    controller.open_detail(controller._data.projects[0].id)
    content(controller).close_button.click()
    assert controller.shell.mode is Mode.COLLAPSED


def test_list_reached_by_back_button_stays_until_closed(qtbot, controller):
    controller.open_detail(controller._data.projects[0].id)
    content(controller).back_button.click()

    leave(controller.shell.panel)
    qtbot.wait(20)

    assert controller.shell.mode is Mode.LIST


def test_detail_toggling_milestone_saves_and_updates_everywhere(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)
    first = content(controller).milestone_buttons[0]

    first.click()

    assert target.milestones[0].done is True
    assert target.milestones[0].done_at is not None
    assert storage.load().data.projects[0].milestones[0].done is True
    assert content(controller).view.progress.text == "1/2"
    assert content(controller).milestone_buttons[1].view.current is True

    content(controller).milestone_buttons[0].click()
    assert target.milestones[0].done is False
    assert target.milestones[0].done_at is None


def test_finishing_all_steps_suggests_completion_without_doing_it(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)
    assert not hasattr(content(controller), "finish_button")

    content(controller).milestone_buttons[0].click()
    content(controller).milestone_buttons[1].click()

    assert hasattr(content(controller), "finish_button")
    assert target.status is ProjectStatus.ACTIVE

    content(controller).finish_button.click()
    assert target.status is ProjectStatus.DONE
    assert controller.shell.mode is Mode.COLLAPSED


def test_progress_mode_switch_is_saved(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)

    content(controller).time_button.click()

    assert target.progress_mode is ProgressMode.TIME
    assert storage.load().data.projects[0].progress_mode is ProgressMode.TIME
    assert content(controller).view.progress.text.endswith("%")


def test_pin_toggle_moves_project_to_top_and_saves(controller):
    target = controller._data.projects[1]
    controller.open_detail(target.id)

    content(controller).pin_button.click()

    assert target.pinned is True
    assert controller.overlay._rows[0].project_id == target.id
    assert storage.load().data.projects[1].pinned is True

    content(controller).pin_button.click()
    assert target.pinned is False


def test_archive_from_detail_closes_and_removes_from_lists(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)

    content(controller).archive_button.click()

    assert target.status is ProjectStatus.ARCHIVED
    assert controller.shell.mode is Mode.COLLAPSED
    assert target.id not in [row.project_id for row in controller.overlay._rows]
    assert find_project(storage.load().data, target.id).status is ProjectStatus.ARCHIVED


def test_complete_from_detail_closes(controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)

    content(controller).complete_button.click()

    assert target.status is ProjectStatus.DONE
    assert controller.shell.mode is Mode.COLLAPSED


def test_delete_from_detail_confirms_then_closes(controller, monkeypatch):
    target = controller._data.projects[0]
    controller.open_detail(target.id)
    asked = []
    monkeypatch.setattr(controller, "_ask_delete", lambda text: asked.append(text) or True)

    content(controller).delete_button.click()

    assert target.name in asked[0]
    assert find_project(controller._data, target.id) is None
    assert controller.shell.mode is Mode.COLLAPSED


def test_edit_from_detail_refreshes_panel(qapp, controller):
    target = controller._data.projects[0]
    controller.open_detail(target.id)

    def act() -> None:
        dialog = controller._project_dialog
        dialog.name_edit.setText("새 이름")
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    content(controller).edit_clicked.emit()

    assert content(controller).view.name == "새 이름"
    assert controller.shell.mode is Mode.DETAIL


def with_resources(tmp_path) -> Project:
    existing = tmp_path / "a.pdf"
    existing.touch()
    item = project("가", 1)
    item.resources = [
        Resource(type=ResourceType.FOLDER, label="폴더", target=str(tmp_path)),
        Resource(type=ResourceType.FILE, label="파일", target=str(existing)),
        Resource(type=ResourceType.FILE, label="없음", target=str(tmp_path / "없음.pdf")),
        Resource(type=ResourceType.URL, label="링크", target="https://example.com"),
    ]
    return item


@pytest.fixture
def opened(monkeypatch):
    calls = []
    monkeypatch.setattr(launcher.os, "startfile", calls.append)
    monkeypatch.setattr("webbrowser.open", lambda url: calls.append(url) or True)
    return calls


def test_detail_marks_missing_resource(make_controller, tmp_path):
    item = with_resources(tmp_path)
    controller = make_controller(item)

    controller.open_detail(item.id)

    assert [row.view.missing for row in content(controller).resource_rows] == [
        False,
        False,
        True,
        False,
    ]


def test_click_resource_row_opens_it(make_controller, tmp_path, opened):
    item = with_resources(tmp_path)
    controller = make_controller(item)
    controller.open_detail(item.id)

    content(controller).resource_rows[1].clicked.emit()

    assert opened == [str(tmp_path / "a.pdf")]


def test_open_all_opens_everything_except_missing_and_says_so(
    make_controller, tmp_path, opened, monkeypatch
):
    item = with_resources(tmp_path)
    controller = make_controller(item)
    controller.open_detail(item.id)
    notices = []
    monkeypatch.setattr(
        app_module.QToolTip, "showText", lambda _pos, text, _widget=None: notices.append(text)
    )

    content(controller).open_all_button.click()

    assert opened == [str(tmp_path), str(tmp_path / "a.pdf"), "https://example.com"]
    assert notices == [theme.TEXT_OPEN_ALL_MISSING.format(count=1)]


def test_detail_without_resources_has_no_open_all(controller):
    controller.open_detail(controller._data.projects[0].id)

    assert not hasattr(content(controller), "open_all_button")


def test_refresh_does_not_touch_disk_while_detail_is_open(make_controller, tmp_path, monkeypatch):
    item = with_resources(tmp_path)
    controller = make_controller(item)
    controller.open_detail(item.id)

    def fail(_resource):
        raise AssertionError("60초 갱신에서 경로를 확인하면 네트워크 드라이브에서 멈춘다")

    monkeypatch.setattr(launcher, "resource_exists", fail)

    controller.refresh()


def test_list_icon_opens_resource(make_controller, tmp_path, opened):
    item = with_resources(tmp_path)
    controller = make_controller(item)
    controller.shell.show_list(pinned=True)

    content(controller).resource_clicked.emit(item.id, "folder", QPoint(1, 1))

    assert opened == [str(tmp_path)]


def test_same_view_does_not_rebuild_panel_on_refresh(controller):
    controller.shell.show_list(pinned=True)
    before = content(controller)

    controller.refresh()

    assert content(controller) is before


def test_changed_day_rebuilds_panel_on_refresh(controller, monkeypatch):
    controller.shell.show_list(pinned=True)
    before = content(controller)
    later = now_local() + timedelta(days=1)
    monkeypatch.setattr(app_module, "now_local", lambda: later)

    controller.refresh()

    assert content(controller) is not before


def test_panel_is_destroyed_when_closed_so_it_uses_no_memory(qapp, controller):
    controller.shell.show_list(pinned=True)
    panel = controller.shell.panel

    controller.shell.collapse()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert controller.shell.panel is None
    assert panel not in QApplication.topLevelWidgets()


def test_hiding_widget_closes_panel(controller):
    controller.shell.show_list(pinned=True)

    controller.hide_widget()

    assert controller.shell.mode is Mode.COLLAPSED
    assert not controller.overlay.isVisible()


def test_always_on_top_change_closes_open_panel(controller):
    controller.shell.show_list(pinned=True)

    controller.always_on_top_action.trigger()

    assert controller.shell.mode is Mode.COLLAPSED


def select(controller, index: int) -> None:
    content(controller).row_widgets[index].select_box.click()


def test_checkbox_selects_without_completing_or_opening_detail(controller):
    controller.shell.show_list()

    select(controller, 0)

    assert controller.shell.mode is Mode.LIST
    assert len(controller._selected) == 1
    assert all(p.status is ProjectStatus.ACTIVE for p in controller._data.projects)
    assert content(controller).row_widgets[0].select_box.isChecked()
    assert hasattr(content(controller), "delete_button")


def test_selection_keeps_panel_open_when_mouse_leaves(qtbot, controller):
    controller.shell.show_list()
    enter(controller.shell.panel)
    select(controller, 0)

    leave(controller.shell.panel)
    qtbot.wait(20)

    assert controller.shell.mode is Mode.LIST


def test_escape_clears_selection_first_then_closes(controller):
    controller.shell.show_list()
    select(controller, 0)

    press_escape(controller.shell.panel)
    assert controller.shell.mode is Mode.LIST
    assert controller._selected == set()

    press_escape(controller.shell.panel)
    assert controller.shell.mode is Mode.COLLAPSED


def test_clicking_outside_clears_selection_and_closes(qtbot, controller, app_lost_focus):
    controller.shell.show_list()
    select(controller, 0)

    click_outside(qtbot, controller)

    assert controller.shell.mode is Mode.COLLAPSED
    assert controller._selected == set()


def test_select_all_and_clear(controller):
    controller.shell.show_list()
    select(controller, 0)

    content(controller).select_all_button.click()
    assert len(controller._selected) == 3
    assert not hasattr(content(controller), "select_all_button")

    content(controller).clear_selection_button.click()
    assert controller._selected == set()
    assert not hasattr(content(controller), "delete_button")


def test_unchecking_last_row_removes_action_bar(controller):
    controller.shell.show_list()
    select(controller, 0)

    select(controller, 0)

    assert controller._selected == set()
    assert not hasattr(content(controller), "delete_button")


def test_bulk_complete_step_advances_each_and_skips_those_without_steps(controller):
    controller.shell.show_list()
    content(controller).select_all_clicked.emit()

    content(controller).complete_steps_button.click()

    first, second, third = controller._data.projects
    assert [item.done for item in first.milestones] == [True, False]
    assert [item.done for item in second.milestones] == [True]
    assert third.milestones == []
    assert controller._selected == set()
    assert storage.load().data.projects[0].milestones[0].done is True


def test_step_button_is_disabled_when_nothing_has_a_step(make_controller):
    controller = make_controller(project("기한없음"))
    controller.shell.show_list()

    select(controller, 0)

    assert not content(controller).complete_steps_button.isEnabled()


def test_bulk_complete_projects(controller):
    controller.shell.show_list()
    select(controller, 0)
    selected = next(iter(controller._selected))

    content(controller).complete_projects_button.click()

    assert find_project(controller._data, selected).status is ProjectStatus.DONE
    assert len(content(controller).row_widgets) == 2
    assert controller._selected == set()


def test_bulk_delete_names_targets_and_can_be_cancelled(controller, monkeypatch):
    controller.shell.show_list()
    select(controller, 0)
    select(controller, 1)
    asked = []
    monkeypatch.setattr(controller, "_ask_delete", lambda text: asked.append(text) or False)

    content(controller).delete_button.click()

    assert "캡스톤" in asked[0] and "전기기사" in asked[0]
    assert len(controller._data.projects) == 3
    assert len(controller._selected) == 2


def test_bulk_delete_confirmed(controller, monkeypatch):
    controller.shell.show_list()
    select(controller, 0)
    monkeypatch.setattr(controller, "_ask_delete", lambda _text: True)

    content(controller).delete_button.click()

    assert len(controller._data.projects) == 2
    assert len(storage.load().data.projects) == 2


def test_list_closes_when_last_project_is_gone(make_controller, monkeypatch):
    controller = make_controller(project("가", 1))
    controller.shell.show_list()
    select(controller, 0)
    monkeypatch.setattr(controller, "_ask_delete", lambda _text: True)

    content(controller).delete_button.click()

    assert controller.shell.mode is Mode.COLLAPSED


def test_header_new_project_button_opens_dialog(qapp, controller):
    controller.shell.show_list(pinned=True)

    def act() -> None:
        dialog = controller._project_dialog
        dialog.name_edit.setText("머리글에서 추가")
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    content(controller).new_project_button.click()

    assert "머리글에서 추가" in [item.name for item in controller._data.projects]


def test_header_settings_button_opens_settings(qapp, controller):
    controller.shell.show_list(pinned=True)
    opened = []

    def act() -> None:
        opened.append(controller._settings_dialog is not None)
        controller._settings_dialog.accept()

    QTimer.singleShot(0, act)
    content(controller).settings_button.click()

    assert opened == [True]
    assert controller._settings_dialog is None


def list_height_for(make_controller, count: int) -> tuple[int, int]:
    """(목록 스크롤 영역의 높이, 행 전체 높이)"""
    controller = make_controller(*(project(f"p{index}", index + 1) for index in range(count)))
    controller.shell.show_list(pinned=True)
    scroll = content(controller).scroll
    return scroll.height(), scroll.widget().sizeHint().height()


def test_list_with_seven_projects_shows_all_rows(make_controller):
    height, rows_height = list_height_for(make_controller, SCROLL_ROWS)

    assert height >= rows_height


def test_list_with_more_than_seven_projects_scrolls_after_seven(make_controller):
    controller = make_controller(*(project(f"p{index}", index + 1) for index in range(10)))
    controller.shell.show_list(pinned=True)
    listing = content(controller)
    seventh = listing.row_widgets[SCROLL_ROWS - 1]
    eighth = listing.row_widgets[SCROLL_ROWS]

    viewport = listing.scroll.viewport().height()

    assert seventh.geometry().bottom() <= viewport
    assert eighth.geometry().top() >= viewport - 2
    assert listing.scroll.verticalScrollBar().maximum() > 0


def test_row_right_click_in_list_uses_same_menu(qapp, controller):
    controller.shell.show_list(pinned=True)
    target = content(controller).row_widgets[0]
    seen = []

    def act() -> None:
        popup = qapp.activePopupWidget()
        seen.append([action.text() for action in popup.actions() if not action.isSeparator()])
        popup.close()

    QTimer.singleShot(0, act)
    target.context_requested.emit(QPoint(1, 1))

    assert seen == [
        [
            theme.TEXT_EDIT,
            theme.TEXT_COMPLETE,
            theme.TEXT_DELETE,
            theme.TEXT_NEW_PROJECT,
            theme.TEXT_SETTINGS,
        ]
    ]


def test_milestone_kinds_are_saved_from_dialog(qapp, controller):
    target = controller._data.projects[2]

    def act() -> None:
        dialog = controller._project_dialog
        dialog.add_new_milestone()
        dialog.add_new_milestone()
        dialog.save_button.click()

    QTimer.singleShot(0, act)
    controller.open_edit_project(target.id)

    assert [item.kind for item in target.milestones] == [
        MilestoneKind.START,
        MilestoneKind.GOAL,
    ]


def test_panels_paint_without_errors(make_controller, tmp_path):
    item = with_resources(tmp_path)
    item.milestones[0].done = True
    controller = make_controller(item, project("기한없음"), project("지남", -3))

    controller.shell.show_list(pinned=True)
    assert not controller.shell.panel.grab().isNull()

    controller.open_detail(item.id)
    assert not controller.shell.panel.grab().isNull()


def test_calendar_selection_survives_rebuild_and_resets_when_closed(controller):
    controller.shell.show_list(pinned=True)
    later = now_local().date() + timedelta(days=40)
    content(controller).overview.select(later)

    select(controller, 0)
    assert content(controller).overview.selected == later

    controller.shell.collapse()
    controller.shell.show_list(pinned=True)
    assert content(controller).overview.selected == now_local().date()


def test_calendar_entry_opens_detail(controller):
    controller.shell.show_list(pinned=True)
    target = controller._data.projects[1]

    content(controller).overview.entry_clicked.emit(target.id)

    assert controller.shell.mode is Mode.DETAIL
    assert controller.shell.detail_id == target.id


def test_list_height_does_not_change_with_few_projects(make_controller):
    one = make_controller(project("가", 1))
    one.shell.show_list(pinned=True)
    four = make_controller(*[project(f"p{i}", i + 1) for i in range(4)])
    four.shell.show_list(pinned=True)

    assert one.shell.panel.height() == four.shell.panel.height() == MIN_HEIGHT
