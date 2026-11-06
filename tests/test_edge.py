"""가장자리 숨김 표시 방식."""

from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication

from dday_alarm import storage
from dday_alarm.app import AppController, edge_y_from_settings
from dday_alarm.logic import Urgency
from dday_alarm.models import AppData, DisplayMode, Milestone, Project, Settings, now_local
from dday_alarm.ui import theme
from dday_alarm.ui.edge_widget import PEEK_WIDTH, ZONE_WIDTH, EdgeWidget, short_label
from dday_alarm.ui.overlay import OverlayRow, OverlayWidget
from dday_alarm.ui.shell import Mode


def row(project_id: str = "a", label: str = "D-2", urgency: Urgency = Urgency.URGENT) -> OverlayRow:
    return OverlayRow("가", "#4F7CFF", "제출", label, urgency, project_id)


def screen_area():
    return QGuiApplication.primaryScreen().availableGeometry()


@pytest.fixture
def widget(qtbot):
    edge = EdgeWidget(collapse_delay_ms=1)
    edge.peek_timer.setInterval(1)
    qtbot.addWidget(edge)
    edge.set_content([row()], 0)
    return edge


def enter(widget_) -> None:
    point = QPointF(5, 5)
    QApplication.sendEvent(widget_, QEnterEvent(point, point, point))


def leave(widget_) -> None:
    QApplication.sendEvent(widget_, QEvent(QEvent.Type.Leave))


def send_mouse(widget_, kind: QEvent.Type, y: float, button=Qt.MouseButton.LeftButton) -> None:
    position = QPointF(5, y)
    move = kind is QEvent.Type.MouseMove
    event = QMouseEvent(
        kind,
        position,
        QPointF(5, y),
        Qt.MouseButton.NoButton if move else button,
        Qt.MouseButton.LeftButton if move else button,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget_, event)


def click(widget_, y: float = 5) -> None:
    send_mouse(widget_, QEvent.Type.MouseButtonPress, y)
    send_mouse(widget_, QEvent.Type.MouseButtonRelease, y)


def test_starts_as_narrow_zone_on_right_screen_edge(widget):
    area = screen_area()

    assert not widget.is_peeking()
    assert widget.width() == ZONE_WIDTH
    assert widget.frameGeometry().right() == area.right()


def test_hover_peeks_after_delay_and_stays_on_edge(qtbot, widget):
    enter(widget)
    qtbot.waitUntil(widget.is_peeking, timeout=2000)

    assert widget.width() == PEEK_WIDTH
    assert widget.frameGeometry().right() == screen_area().right()


def test_passing_by_quickly_does_not_peek(qtbot, widget):
    widget.peek_timer.setInterval(100)

    enter(widget)
    leave(widget)
    qtbot.wait(140)

    assert not widget.is_peeking()


def test_peek_delay_is_short_and_hide_delay_uses_setting(qtbot):
    edge = EdgeWidget(collapse_delay_ms=777)
    qtbot.addWidget(edge)

    assert edge.peek_timer.interval() == 120
    assert edge.hide_timer.interval() == 777


def test_leaving_hides_tab_after_delay(qtbot, widget):
    widget.set_peeking(True)

    leave(widget)

    qtbot.waitUntil(lambda: not widget.is_peeking(), timeout=2000)
    assert widget.width() == ZONE_WIDTH


def test_coming_back_keeps_tab_open(qtbot, widget):
    widget.set_peeking(True)
    widget.hide_timer.setInterval(100)

    leave(widget)
    enter(widget)
    qtbot.wait(140)

    assert widget.is_peeking()


def test_zone_is_only_tab_height_so_scrollbars_stay_usable(widget):
    widget.set_content([row("a"), row("b"), row("c")], 2)

    assert widget.height() < screen_area().height()
    assert widget.height() == 6 * 2 + 30 * 3 + 20


def test_zone_keeps_nonzero_alpha_so_it_receives_mouse(widget):
    image = widget.grab().toImage()

    assert image.pixelColor(1, widget.height() // 2).alpha() >= 1


@pytest.mark.parametrize(
    ("urgency", "expected"),
    [
        (Urgency.TODAY, theme.URGENCY_BIG_COLORS[Urgency.TODAY]),
        (Urgency.URGENT, theme.URGENCY_BIG_COLORS[Urgency.URGENT]),
        (Urgency.CALM, theme.URGENCY_BIG_COLORS[Urgency.CALM]),
        (Urgency.NONE, theme.OVERLAY_MUTED_COLOR),
    ],
)
def test_sliver_color_follows_most_urgent_project(widget, urgency, expected):
    widget.set_content([row(urgency=urgency), row("b", urgency=Urgency.CALM)], 0)

    image = widget.grab().toImage()
    pixel = image.pixelColor(widget.width() - 2, widget.height() // 2)

    assert pixel.name().upper() == expected.upper()


def test_empty_sliver_uses_calm_color(qtbot):
    edge = EdgeWidget()
    qtbot.addWidget(edge)

    image = edge.grab().toImage()

    pixel = image.pixelColor(edge.width() - 2, edge.height() // 2)
    assert pixel.name().upper() == theme.OVERLAY_EMPTY_COLOR.upper()


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("D-2", "D-2"),
        ("D-DAY 23:59", "D-DAY"),
        ("D-DAY 3시간 20분", "D-DAY"),
        ("D+3 지남", "D+3"),
        ("기한 없음", "기한 없음"),
        ("완료 처리?", "완료 처리?"),
    ],
)
def test_short_label(label, expected):
    assert short_label(label) == expected


def test_tab_paints_all_states(widget):
    widget.set_peeking(True)
    for item in [
        [row(label="D-DAY 23:59", urgency=Urgency.TODAY)],
        [row(label="D+3 지남", urgency=Urgency.OVERDUE)],
        [row(label="기한 없음", urgency=Urgency.NONE)],
        [],
    ]:
        widget.set_content(item, 2)
        assert not widget.grab().isNull()


def test_click_requests_expansion(qtbot, widget):
    with qtbot.waitSignal(widget.expand_requested):
        click(widget)


def test_clicking_empty_widget_requests_new_project(qtbot):
    edge = EdgeWidget()
    qtbot.addWidget(edge)

    with (
        qtbot.waitSignal(edge.new_project_requested),
        qtbot.assertNotEmitted(edge.expand_requested),
    ):
        click(edge)


def test_right_click_outside_widget_after_press_is_not_a_click(qtbot, widget):
    with qtbot.assertNotEmitted(widget.expand_requested):
        send_mouse(widget, QEvent.Type.MouseButtonPress, 5)
        send_mouse(widget, QEvent.Type.MouseButtonRelease, -50)


def test_dragging_changes_only_vertical_position(qtbot, widget):
    x = widget.x()
    start_y = widget.y()

    with qtbot.waitSignal(widget.moved) as signal, qtbot.assertNotEmitted(widget.expand_requested):
        send_mouse(widget, QEvent.Type.MouseButtonPress, 5)
        send_mouse(widget, QEvent.Type.MouseMove, 45)
        send_mouse(widget, QEvent.Type.MouseButtonRelease, 45)

    assert widget.x() == x
    assert widget.y() == start_y + 40
    assert signal.args[0].y() == start_y + 40


def test_small_vertical_move_is_still_a_click(qtbot, widget):
    y = widget.y()

    with qtbot.waitSignal(widget.expand_requested):
        send_mouse(widget, QEvent.Type.MouseButtonPress, 5)
        send_mouse(widget, QEvent.Type.MouseMove, 7)
        send_mouse(widget, QEvent.Type.MouseButtonRelease, 7)

    assert widget.y() == y


def test_saved_vertical_position_is_clamped_to_screen(widget):
    area = screen_area()

    widget.set_custom_position(QPoint(0, area.bottom() + 500))

    assert widget.frameGeometry().bottom() <= area.bottom()
    assert widget.frameGeometry().right() == area.right()


def test_returns_to_edge_when_screen_changes(widget):
    widget.move(-5000, -5000)

    QGuiApplication.instance().screenRemoved.emit(QGuiApplication.primaryScreen())

    assert widget.frameGeometry().right() == screen_area().right()


def test_showing_again_starts_as_sliver(widget):
    widget.set_peeking(True)

    widget.hide()
    widget.show()

    assert not widget.is_peeking()


def test_window_flags_are_inherited(widget):
    flags = widget.windowFlags()

    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.Tool
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert widget.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def project(name: str = "가") -> Project:
    milestone = Milestone(title="제출", due=now_local() + timedelta(days=30))
    return Project(name=name, color="#4F7CFF", milestones=[milestone])


@pytest.fixture
def make_controller(qapp):
    created = []

    def make(**settings) -> AppController:
        values = {"default_notify_offsets_hours": [], **settings}
        controller = AppController(AppData(settings=Settings(**values), projects=[project()]))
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


def test_floating_is_the_default_mode(make_controller):
    controller = make_controller()

    assert type(controller.overlay) is OverlayWidget
    assert controller.edge_mode_action.isChecked() is False


def test_saved_edge_mode_starts_as_edge_widget(make_controller):
    controller = make_controller(display_mode=DisplayMode.EDGE)

    assert isinstance(controller.overlay, EdgeWidget)
    assert controller.edge_mode_action.isChecked() is True
    assert controller.overlay.isVisible()
    assert [item.name for item in controller.overlay._rows] == ["가"]


def test_switching_mode_replaces_widget_and_saves(make_controller):
    controller = make_controller()

    controller.edge_mode_action.trigger()

    assert isinstance(controller.overlay, EdgeWidget)
    assert controller.overlay.isVisible()
    assert [item.name for item in controller.overlay._rows] == ["가"]
    assert storage.load().data.settings.display_mode is DisplayMode.EDGE

    controller.edge_mode_action.trigger()

    assert type(controller.overlay) is OverlayWidget
    assert controller.overlay.isVisible()
    assert storage.load().data.settings.display_mode is DisplayMode.FLOATING


def test_switching_mode_shows_new_widget_before_hiding_old_one(qapp, make_controller):
    controller = make_controller()
    events = []

    class Recorder(QObject):
        def eventFilter(self, watched, event):
            if isinstance(watched, OverlayWidget):
                if event.type() == QEvent.Type.Show:
                    events.append(("show", type(watched).__name__))
                elif event.type() == QEvent.Type.Hide:
                    events.append(("hide", type(watched).__name__))
            return False

    recorder = Recorder()
    qapp.installEventFilter(recorder)
    controller.edge_mode_action.trigger()
    qapp.removeEventFilter(recorder)

    assert events.index(("show", "EdgeWidget")) < events.index(("hide", "OverlayWidget"))


def test_switching_mode_while_hidden_stays_hidden(make_controller):
    controller = make_controller()
    controller.hide_widget()

    controller.edge_mode_action.trigger()

    assert not controller.overlay.isVisible()


def test_switching_mode_closes_open_panel(make_controller):
    controller = make_controller()
    controller.shell.show_list(pinned=True)

    controller.edge_mode_action.trigger()

    assert controller.shell.mode is Mode.COLLAPSED
    assert controller.shell.panel is None


def test_hover_does_not_expand_in_edge_mode(qtbot, make_controller):
    controller = make_controller(display_mode=DisplayMode.EDGE, hover_expand_ms=1)

    controller.overlay.hover_entered.emit()
    qtbot.wait(20)

    assert controller.shell.mode is Mode.COLLAPSED


def test_click_opens_pinned_list_flush_with_edge(qtbot, make_controller, monkeypatch):
    controller = make_controller(display_mode=DisplayMode.EDGE, collapse_delay_ms=1)
    monkeypatch.setattr("dday_alarm.ui.shell.QCursor.pos", lambda *_: QPoint(-5000, -5000))

    controller.overlay.expand_requested.emit()

    assert controller.shell.mode is Mode.LIST
    panel = controller.shell.panel
    assert panel.frameGeometry().right() == screen_area().right()
    assert not controller.overlay.isVisible()

    # 클릭으로 열었으므로 마우스가 떠나도 닫히지 않는다.
    QApplication.sendEvent(panel, QEvent(QEvent.Type.Leave))
    qtbot.wait(20)
    assert controller.shell.mode is Mode.LIST


def test_closing_panel_returns_to_sliver(make_controller):
    controller = make_controller(display_mode=DisplayMode.EDGE)
    controller.overlay.set_peeking(True)
    controller.overlay.expand_requested.emit()

    controller.shell.collapse()

    assert controller.overlay.isVisible()
    assert not controller.overlay.is_peeking()


def test_edge_position_is_saved_separately_from_floating_position(make_controller):
    area = screen_area()
    position = {"screen": "", "x": area.left() + 40, "y": area.top() + 50}
    controller = make_controller(display_mode=DisplayMode.EDGE, position=position)
    target = QPoint(0, area.top() + 200)

    controller.overlay.set_custom_position(target)
    controller.overlay.moved.emit(target)

    saved = storage.load().data.settings.position
    assert saved["edge_y"] == area.top() + 200
    assert (saved["x"], saved["y"]) == (position["x"], position["y"])

    controller.edge_mode_action.trigger()
    assert controller.overlay.pos() == QPoint(position["x"], position["y"])

    controller.edge_mode_action.trigger()
    assert controller.overlay.y() == area.top() + 200


def test_floating_move_keeps_edge_position(make_controller):
    area = screen_area()
    controller = make_controller(position={"edge_y": 123})
    target = QPoint(area.left() + 40, area.top() + 50)

    controller.overlay.moved.emit(target)

    saved = storage.load().data.settings.position
    assert saved["edge_y"] == 123
    assert saved["x"] == target.x()


def test_reset_position_clears_edge_position_too(make_controller):
    controller = make_controller(display_mode=DisplayMode.EDGE, position={"edge_y": 400})

    controller.reset_position_action.trigger()

    assert controller._data.settings.position is None
    assert controller.overlay.y() == screen_area().top() + 16


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (None, None),
        ({}, None),
        ({"edge_y": "1"}, None),
        ({"edge_y": True}, None),
        ({"edge_y": 42}, 42),
    ],
)
def test_edge_y_from_settings(position, expected):
    assert edge_y_from_settings(position) == expected


def test_fullscreen_hides_edge_widget(make_controller, monkeypatch):
    controller = make_controller(display_mode=DisplayMode.EDGE)
    monkeypatch.setattr("dday_alarm.winapi.is_fullscreen_active", lambda: True)

    controller.check_fullscreen()
    controller.check_fullscreen()

    assert not controller.overlay.isVisible()
