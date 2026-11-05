from datetime import datetime, timedelta, timezone

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from dday_alarm.logic import NO_DUE_LABEL, Urgency
from dday_alarm.models import (
    AppData,
    Milestone,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
)
from dday_alarm.ui import theme
from dday_alarm.ui.overlay import (
    MORE_HEIGHT,
    PADDING,
    ROW_HEIGHT,
    SCREEN_MARGIN,
    OverlayIcon,
    OverlayRow,
    OverlayWidget,
    overlay_rows,
)

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 4, 14, 20, tzinfo=KST)


def project(name: str, days: int | None = None, title: str = "마감", **fields) -> Project:
    milestones = [] if days is None else [Milestone(title=title, due=NOW + timedelta(days=days))]
    return Project(name=name, color="#4F7CFF", milestones=milestones, **fields)


def row(name: str = "가", label: str = "D-5", urgency: Urgency = Urgency.SOON) -> OverlayRow:
    return OverlayRow(name, "#4F7CFF", "서류 마감", label, urgency)


def data_with(*projects: Project, max_visible: int = 3) -> AppData:
    return AppData(settings=Settings(max_visible=max_visible), projects=list(projects))


@pytest.fixture
def widget(qtbot):
    overlay = OverlayWidget()
    qtbot.addWidget(overlay)
    return overlay


def has_color(image, color: str) -> bool:
    target = QColor(color).rgb()
    return any(
        image.pixel(x, y) == target for x in range(image.width()) for y in range(image.height())
    )


def test_rows_are_most_urgent_first_and_limited_to_max_visible():
    data = data_with(
        project("다섯째", 30),
        project("넷째", 20),
        project("첫째", 1),
        project("둘째", 2),
        project("셋째", 10),
    )

    rows, more = overlay_rows(data, NOW)

    assert [item.name for item in rows] == ["첫째", "둘째", "셋째"]
    assert more == 2


def test_rows_exclude_inactive_projects_from_list_and_more_count():
    data = data_with(project("진행", 1), project("끝남", 2, status=ProjectStatus.DONE))

    rows, more = overlay_rows(data, NOW)

    assert [item.name for item in rows] == ["진행"]
    assert more == 0


def test_row_carries_milestone_title_label_and_urgency():
    source = project("캡스톤", 2, title="최종발표")

    [item], _ = overlay_rows(data_with(source), NOW)

    assert item == OverlayRow("캡스톤", "#4F7CFF", "최종발표", "D-2", Urgency.URGENT, source.id)


def test_row_icons_are_grouped_with_counts_and_tooltips():
    source = project("가", 1)
    source.resources = [
        Resource(type=ResourceType.URL, label="공고", target="https://a"),
        Resource(type=ResourceType.FILE, label="이력서", target="a.pdf"),
        Resource(type=ResourceType.FILE, label="자소서", target="b.pdf"),
    ]

    [item], _ = overlay_rows(data_with(source), NOW)

    assert item.icons == (
        OverlayIcon(ResourceType.FILE, 2, "파일 2개"),
        OverlayIcon(ResourceType.URL, 1, "공고"),
    )


def test_single_resource_without_label_uses_target_as_tooltip():
    source = project("가", 1)
    source.resources = [Resource(type=ResourceType.FILE, target="a.pdf")]

    [item], _ = overlay_rows(data_with(source), NOW)

    assert item.icons[0].tooltip == "a.pdf"


def icons_row(project_id: str = "p1") -> OverlayRow:
    icons = (
        OverlayIcon(ResourceType.FOLDER, 1, "자소서 폴더"),
        OverlayIcon(ResourceType.FILE, 2, "파일 2개"),
        OverlayIcon(ResourceType.URL, 1, "공고"),
    )
    return OverlayRow("캡스톤", "#4F7CFF", "시연", "D-2", Urgency.URGENT, project_id, icons)


def icon_center(widget: OverlayWidget, row_index: int, icon_index: int) -> QPointF:
    y = PADDING + row_index * ROW_HEIGHT
    _, rect = widget._icon_rects(widget._rows[row_index], y)[icon_index]
    return rect.center()


def send_mouse(widget: OverlayWidget, kind: QEvent.Type, position: QPointF, button=None) -> None:
    button = Qt.MouseButton.LeftButton if button is None else button
    pressed = Qt.MouseButton.NoButton if kind is QEvent.Type.MouseMove else button
    global_position = QPointF(position.x() + 1000, position.y() + 2000)
    event = QMouseEvent(
        kind,
        position,
        global_position,
        Qt.MouseButton.NoButton if kind is QEvent.Type.MouseMove else button,
        pressed,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def click(widget: OverlayWidget, position: QPointF, button=None) -> None:
    send_mouse(widget, QEvent.Type.MouseButtonPress, position, button)
    send_mouse(widget, QEvent.Type.MouseButtonRelease, position, button)


@pytest.mark.parametrize(
    ("icon_index", "expected_type"),
    [(0, ResourceType.FOLDER), (1, ResourceType.FILE), (2, ResourceType.URL)],
)
def test_clicking_icon_reports_project_type_and_screen_position(
    qtbot, widget, icon_index, expected_type
):
    widget.set_content([icons_row()], 0)
    center = icon_center(widget, 0, icon_index)

    with qtbot.waitSignal(widget.resource_icon_clicked) as signal:
        click(widget, center)

    project_id, resource_type, position = signal.args
    assert (project_id, resource_type) == ("p1", expected_type.value)
    assert position == QPoint(int(center.x() + 1000), int(center.y() + 2000))


def test_clicking_icon_in_second_row_uses_that_row(qtbot, widget):
    widget.set_content([icons_row("p1"), icons_row("p2")], 0)

    with qtbot.waitSignal(widget.resource_icon_clicked) as signal:
        click(widget, icon_center(widget, 1, 0))

    assert signal.args[0] == "p2"


def test_clicking_rest_of_row_does_nothing(qtbot, widget):
    widget.set_content([icons_row()], 0)

    with qtbot.assertNotEmitted(widget.resource_icon_clicked):
        click(widget, QPointF(PADDING + 20, PADDING + 10))
        badge = widget._dday_rect(widget._rows[0], PADDING).center()
        click(widget, badge)


def test_right_button_on_icon_does_not_open_resource(qtbot, widget):
    widget.set_content([icons_row()], 0)

    with qtbot.assertNotEmitted(widget.resource_icon_clicked):
        click(widget, icon_center(widget, 0, 0), Qt.MouseButton.RightButton)


def test_press_and_release_on_different_icons_does_nothing(qtbot, widget):
    widget.set_content([icons_row()], 0)

    with qtbot.assertNotEmitted(widget.resource_icon_clicked):
        send_mouse(widget, QEvent.Type.MouseButtonPress, icon_center(widget, 0, 0))
        send_mouse(widget, QEvent.Type.MouseButtonRelease, icon_center(widget, 0, 1))


def test_hover_sets_tooltip_and_cursor_and_leaving_clears_them(widget):
    widget.set_content([icons_row()], 0)

    send_mouse(widget, QEvent.Type.MouseMove, icon_center(widget, 0, 1))
    assert widget.toolTip() == "파일 2개"
    assert widget.cursor().shape() == Qt.CursorShape.PointingHandCursor

    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
    assert widget.toolTip() == ""
    assert widget.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_mouse_moves_over_same_icon_repaint_only_once(widget, monkeypatch):
    widget.set_content([icons_row()], 0)
    repaints = []
    monkeypatch.setattr(widget, "update", lambda: repaints.append(1))
    center = icon_center(widget, 0, 0)

    send_mouse(widget, QEvent.Type.MouseMove, center)
    send_mouse(widget, QEvent.Type.MouseMove, QPointF(center.x() + 1, center.y()))
    send_mouse(widget, QEvent.Type.MouseMove, QPointF(center.x() - 1, center.y()))
    assert repaints == [1]

    send_mouse(widget, QEvent.Type.MouseMove, QPointF(PADDING + 30, center.y()))
    send_mouse(widget, QEvent.Type.MouseMove, QPointF(PADDING + 40, center.y()))
    assert repaints == [1, 1]


def test_new_content_clears_hover(widget):
    widget.set_content([icons_row()], 0)
    send_mouse(widget, QEvent.Type.MouseMove, icon_center(widget, 0, 0))

    widget.set_content([], 0)

    assert widget.toolTip() == ""


def test_icons_sit_left_of_dday_and_do_not_overlap(widget):
    widget.set_content([icons_row()], 0)
    row = widget._rows[0]

    rects = [rect for _, rect in widget._icon_rects(row, PADDING)]

    badge = widget._dday_rect(row, PADDING)
    assert rects[-1].right() <= badge.left()
    assert rects[0].right() <= rects[1].left()
    assert rects[1].right() <= rects[2].left()
    assert rects[1].width() > rects[0].width()


def test_long_label_and_all_icons_still_paint_inside_widget(widget):
    icons = icons_row().icons
    long_row = OverlayRow(
        "가" * 100, "#4F7CFF", "나" * 100, "D-DAY 23시간 59분", Urgency.TODAY, "p", icons
    )

    widget.set_content([long_row], 0)

    rects = [rect for _, rect in widget._icon_rects(long_row, PADDING)]
    assert rects[0].left() > PADDING
    assert not widget.grab().isNull()


def test_icons_are_painted(widget):
    no_icons = OverlayRow("가", "#4F7CFF", "", "D-2", Urgency.URGENT, "p")
    widget.set_content([no_icons], 0)
    before = widget.grab().toImage()

    widget.set_content([icons_row()], 0)
    after = widget.grab().toImage()

    assert after != before


def rows_with_ids(*ids: str) -> list[OverlayRow]:
    return [OverlayRow("가", "#4F7CFF", "", "D-1", Urgency.URGENT, item) for item in ids]


@pytest.mark.parametrize(
    ("y", "expected"),
    [
        pytest.param(PADDING - 1, None, id="above-rows"),
        pytest.param(PADDING, "a", id="first-row-top"),
        pytest.param(PADDING + ROW_HEIGHT - 1, "a", id="first-row-bottom"),
        pytest.param(PADDING + ROW_HEIGHT, "b", id="second-row-top"),
        pytest.param(PADDING + 2 * ROW_HEIGHT - 1, "b", id="second-row-bottom"),
        pytest.param(PADDING + 2 * ROW_HEIGHT, None, id="more-line"),
    ],
)
def test_project_id_at_maps_position_to_row(widget, y, expected):
    widget.set_content(rows_with_ids("a", "b"), 3)

    assert widget.project_id_at(y) == expected


def test_project_id_at_with_no_rows(widget):
    assert widget.project_id_at(PADDING + 1) is None


def send_context_menu(widget: OverlayWidget, y: int) -> None:
    local = QPoint(20, y)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, QPoint(700, y))
    QApplication.sendEvent(widget, event)


def test_right_click_on_row_requests_menu_at_screen_position(qtbot, widget):
    widget.set_content(rows_with_ids("a", "b"), 0)

    with qtbot.waitSignal(widget.row_context_requested) as signal:
        send_context_menu(widget, PADDING + ROW_HEIGHT + 2)

    assert signal.args == ["b", QPoint(700, PADDING + ROW_HEIGHT + 2)]


def test_right_click_outside_rows_asks_for_background_menu(qtbot, widget):
    widget.set_content(rows_with_ids("a"), 2)

    with (
        qtbot.assertNotEmitted(widget.row_context_requested),
        qtbot.waitSignal(widget.background_context_requested) as signal,
    ):
        send_context_menu(widget, PADDING + ROW_HEIGHT + 2)

    assert signal.args == [QPoint(700, PADDING + ROW_HEIGHT + 2)]


def test_right_click_on_empty_state_asks_for_background_menu(qtbot, widget):
    with qtbot.waitSignal(widget.background_context_requested):
        send_context_menu(widget, PADDING + 5)


def test_left_click_on_empty_state_requests_new_project(qtbot, widget):
    with qtbot.waitSignal(widget.new_project_requested):
        click(widget, QPointF(30, PADDING + 5))


def test_right_button_on_empty_state_does_not_request_new_project(qtbot, widget):
    with qtbot.assertNotEmitted(widget.new_project_requested):
        click(widget, QPointF(30, PADDING + 5), Qt.MouseButton.RightButton)


def test_release_outside_empty_card_does_not_request_new_project(qtbot, widget):
    with qtbot.assertNotEmitted(widget.new_project_requested):
        send_mouse(widget, QEvent.Type.MouseButtonPress, QPointF(30, PADDING + 5))
        send_mouse(widget, QEvent.Type.MouseButtonRelease, QPointF(-20, -20))


def test_clicking_widget_with_rows_does_not_request_new_project(qtbot, widget):
    widget.set_content(rows_with_ids("a"), 0)

    with qtbot.assertNotEmitted(widget.new_project_requested):
        click(widget, QPointF(30, PADDING + 5))


def test_empty_state_looks_clickable_and_rows_do_not(widget):
    assert widget.cursor().shape() == Qt.CursorShape.PointingHandCursor

    widget.set_content(rows_with_ids("a"), 0)
    assert widget.cursor().shape() == Qt.CursorShape.ArrowCursor

    widget.set_content([], 0)
    assert widget.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_empty_state_paints_add_hint(widget):
    image = widget.grab().toImage()
    pixels = (
        image.pixelColor(x, y)
        for x in range(image.width() // 2, image.width())
        for y in range(image.height())
    )

    # 오른쪽 절반의 파란 안내 문구. 글자 가장자리는 배경과 섞이므로 색조로 본다.
    assert any(pixel.blue() > pixel.red() + 40 for pixel in pixels)


def test_changed_project_id_counts_as_changed_content(widget, monkeypatch):
    widget.set_content(rows_with_ids("a"), 0)
    repaints = []
    monkeypatch.setattr(widget, "update", lambda: repaints.append(1))

    widget.set_content(rows_with_ids("b"), 0)

    assert repaints == [1]
    assert widget.project_id_at(PADDING) == "b"


def test_overdue_row_says_so_in_words():
    [item], _ = overlay_rows(data_with(project("가", -3)), NOW)

    assert item.label == f"D+3 {theme.TEXT_OVERDUE_SUFFIX}"
    assert item.urgency is Urgency.OVERDUE


def test_project_without_due_has_no_title():
    [item], _ = overlay_rows(data_with(project("가")), NOW)

    assert item.title == ""
    assert item.label == NO_DUE_LABEL


def test_max_visible_below_one_still_shows_one_row():
    rows, more = overlay_rows(data_with(project("가", 1), project("나", 2), max_visible=0), NOW)

    assert len(rows) == 1
    assert more == 1


def test_no_projects():
    assert overlay_rows(AppData(), NOW) == ([], 0)


def test_window_is_frameless_on_top_hidden_from_taskbar_and_never_takes_focus(widget):
    flags = widget.windowFlags()

    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.Tool
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert widget.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert widget.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_widget_sits_in_top_right_of_available_area(widget):
    area = QGuiApplication.primaryScreen().availableGeometry()

    widget.set_content([row()], 0)

    assert widget.geometry().right() == area.right() - SCREEN_MARGIN
    assert widget.geometry().top() == area.top() + SCREEN_MARGIN


@pytest.mark.parametrize(
    ("row_count", "more", "expected_body"),
    [
        (0, 0, ROW_HEIGHT),
        (1, 0, ROW_HEIGHT),
        (3, 0, 3 * ROW_HEIGHT),
        (3, 2, 3 * ROW_HEIGHT + MORE_HEIGHT),
    ],
)
def test_height_follows_content(widget, row_count, more, expected_body):
    widget.set_content([row(str(index)) for index in range(row_count)], more)

    assert widget.height() == 2 * PADDING + expected_body


def test_top_right_corner_stays_put_when_height_changes(widget):
    widget.set_content([row()], 0)
    corner = widget.geometry().topRight()

    widget.set_content([row("가"), row("나"), row("다")], 4)

    assert widget.geometry().topRight() == corner


def test_widget_returns_to_corner_when_screen_changes(widget):
    widget.set_content([row()], 0)
    corner = widget.pos()
    widget.move(-5000, -5000)

    QGuiApplication.instance().screenRemoved.emit(QGuiApplication.primaryScreen())

    assert widget.pos() == corner


def test_same_content_does_not_repaint_or_relayout(widget, monkeypatch):
    rows = [row("가"), row("나")]
    widget.set_content(rows, 1)
    repaints = []
    resizes = []
    monkeypatch.setattr(widget, "update", lambda: repaints.append(1))
    monkeypatch.setattr(widget, "setFixedSize", lambda *args: resizes.append(args))

    widget.set_content([row("가"), row("나")], 1)

    assert repaints == []
    assert resizes == []


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param(([row(label="D-2")], 0), ([row(label="D-1")], 0), id="label"),
        pytest.param(([row()], 0), ([row()], 1), id="more-count"),
        pytest.param(([row()], 0), ([], 0), id="row-removed"),
    ],
)
def test_changed_content_repaints(widget, monkeypatch, first, second):
    widget.set_content(*first)
    repaints = []
    monkeypatch.setattr(widget, "update", lambda: repaints.append(1))

    widget.set_content(*second)

    assert repaints == [1]


def test_widget_has_no_child_widgets_to_stay_light(widget):
    widget.set_content([row("가"), row("나"), row("다")], 2)

    assert widget.findChildren(QWidget) == []


def test_only_card_corners_are_fully_transparent(widget):
    widget.set_content([row()], 0)

    image = widget.grab().toImage()

    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(widget.width() // 2, widget.height() // 2).alpha() >= 1


def test_opacity_setting_controls_background_alpha(qtbot):
    overlay = OverlayWidget(opacity=0.5)
    qtbot.addWidget(overlay)

    image = overlay.grab().toImage()

    assert image.pixelColor(overlay.width() // 2, overlay.height() - 3).alpha() == pytest.approx(
        128, abs=2
    )


def test_zero_opacity_still_receives_mouse_events(qtbot):
    overlay = OverlayWidget(opacity=0)
    qtbot.addWidget(overlay)

    image = overlay.grab().toImage()

    assert image.pixelColor(overlay.width() // 2, overlay.height() - 3).alpha() >= 1


def test_today_and_overdue_get_red_badge_but_calm_does_not(widget):
    badge = theme.URGENCY_COLORS[Urgency.TODAY][1]

    for urgency, expected in [
        (Urgency.TODAY, True),
        (Urgency.OVERDUE, True),
        (Urgency.URGENT, False),
        (Urgency.CALM, False),
    ]:
        widget.set_content([row(label="D-1", urgency=urgency)], 0)
        assert has_color(widget.grab().toImage(), badge) is expected, urgency


@pytest.mark.parametrize("urgency", list(Urgency))
def test_every_urgency_has_colors_and_paints(widget, urgency):
    widget.set_content([row(urgency=urgency)], 0)

    assert not widget.grab().isNull()


@pytest.mark.parametrize(
    "item",
    [
        pytest.param(
            OverlayRow("가" * 200, "#4F7CFF", "나" * 200, "D-1", Urgency.URGENT), id="long"
        ),
        pytest.param(OverlayRow("", "#4F7CFF", "", "D-1", Urgency.URGENT), id="empty"),
        pytest.param(
            OverlayRow("가", "잘못된색", "", "D-1", Urgency.URGENT),
            id="invalid-color",
        ),
        pytest.param(
            OverlayRow("가", "#4F7CFF", "", "D+9999 지남", Urgency.OVERDUE), id="wide-label"
        ),
    ],
)
def test_unusual_content_paints_without_crashing(widget, item):
    widget.set_content([item], 3)

    assert not widget.grab().isNull()


def test_long_name_does_not_cover_dday_badge(widget):
    badge = theme.URGENCY_COLORS[Urgency.TODAY][1]
    item = OverlayRow("가" * 200, "#4F7CFF", "나" * 200, "D-DAY 17:00", Urgency.TODAY)

    widget.set_content([item], 0)

    assert has_color(widget.grab().toImage(), badge)


def test_empty_state_paints_message_in_its_color(widget):
    image = widget.grab().toImage()
    pixels = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))

    # 빈 상태 문구는 초록색이다. 글자 가장자리는 배경과 섞이므로 정확한 색 대신 색조로 본다.
    assert any(pixel.green() > pixel.red() + 40 for pixel in pixels)
