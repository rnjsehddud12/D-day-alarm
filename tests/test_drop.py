import os
from datetime import timedelta

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.logic import attach_resources
from dday_alarm.models import (
    AppData,
    DisplayMode,
    Milestone,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
    now_local,
)
from dday_alarm.ui import theme
from dday_alarm.ui.drop import dropped_items
from dday_alarm.ui.overlay import PADDING, ROW_HEIGHT


def mime_with(urls=(), text: str | None = None) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(url) if os.path.isabs(url) else QUrl(url) for url in urls])
    if text is not None:
        mime.setText(text)
    return mime


def test_folder_file_and_web_link_are_recognized(tmp_path):
    file = tmp_path / "이력서.pdf"
    file.touch()

    items = dropped_items(mime_with([str(tmp_path), str(file), "https://example.com/공고"]))

    assert items == [
        (ResourceType.FOLDER, str(tmp_path)),
        (ResourceType.FILE, str(file)),
        (ResourceType.URL, "https://example.com/공고"),
    ]


def test_local_paths_use_windows_separators(tmp_path):
    [(_, target)] = dropped_items(mime_with([str(tmp_path)]))

    assert "/" not in target


def test_address_bar_text_becomes_link():
    assert dropped_items(mime_with(text="  example.com/채용 ")) == [
        (ResourceType.URL, "https://example.com/채용")
    ]


@pytest.mark.parametrize(
    "mime",
    [
        pytest.param(mime_with(), id="empty"),
        pytest.param(mime_with(text="그냥 글자"), id="plain-text"),
        pytest.param(mime_with(text="글자"), id="single-word-is-not-a-host"),
        pytest.param(mime_with(["javascript:alert(1)"]), id="script-url"),
        pytest.param(mime_with(["ftp://example.com/a"]), id="ftp"),
    ],
)
def test_things_that_cannot_be_linked_are_rejected(mime):
    assert dropped_items(mime) == []


def test_same_item_twice_in_one_drop_is_counted_once(tmp_path):
    assert len(dropped_items(mime_with([str(tmp_path), str(tmp_path)]))) == 1


def test_attach_skips_already_linked_and_counts_new():
    project = Project(name="가", color="#000000")
    project.resources = [Resource(type=ResourceType.URL, label="a", target="https://a.com")]

    added = attach_resources(
        project, [(ResourceType.URL, "https://a.com"), (ResourceType.URL, "https://b.com")]
    )

    assert added == 1
    assert [resource.target for resource in project.resources] == [
        "https://a.com",
        "https://b.com",
    ]
    assert project.resources[1].label == "b.com"


def drag_enter(widget, mime: QMimeData, y: float) -> QDragEnterEvent:
    event = QDragEnterEvent(
        QPointF(20, y),
        Qt.DropAction.LinkAction | Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)
    return event


def drag_move(widget, mime: QMimeData, y: float) -> None:
    event = QDragMoveEvent(
        QPointF(20, y),
        Qt.DropAction.LinkAction | Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def drop(widget, mime: QMimeData, y: float) -> None:
    drag_enter(widget, mime, y)
    event = QDropEvent(
        QPointF(20, y),
        Qt.DropAction.LinkAction | Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def project(name: str, days: int = 30) -> Project:
    milestone = Milestone(title="단계", due=now_local() + timedelta(days=days))
    return Project(name=name, color="#4F7CFF", milestones=[milestone])


@pytest.fixture
def notices(monkeypatch):
    shown = []
    monkeypatch.setattr(
        "dday_alarm.app.QToolTip.showText",
        lambda _position, text, _widget=None: shown.append(text),
    )
    return shown


@pytest.fixture
def make_controller(qapp):
    created = []

    def make(*projects: Project, **settings) -> AppController:
        values = {"default_notify_offsets_hours": [], **settings}
        controller = AppController(AppData(settings=Settings(**values), projects=list(projects)))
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


def row_y(index: int) -> float:
    return PADDING + index * ROW_HEIGHT + ROW_HEIGHT / 2


def test_widget_accepts_linkable_drag_and_rejects_others(make_controller, tmp_path):
    controller = make_controller(project("가"))

    assert drag_enter(controller.overlay, mime_with([str(tmp_path)]), row_y(0)).isAccepted()
    assert not drag_enter(controller.overlay, mime_with(text="글자"), row_y(0)).isAccepted()


def test_dragging_over_row_highlights_it_and_leaving_clears(make_controller, tmp_path):
    controller = make_controller(project("가", 1), project("나", 2))
    mime = mime_with([str(tmp_path)])

    drag_enter(controller.overlay, mime, row_y(0))
    drag_move(controller.overlay, mime, row_y(1))
    assert controller.overlay._drop_row == 1

    QApplication.sendEvent(controller.overlay, QDragLeaveEvent())
    assert controller.overlay._drop_row is None


def test_drop_on_widget_row_links_to_that_project_and_saves(make_controller, tmp_path, notices):
    controller = make_controller(project("가", 1), project("나", 2))

    drop(controller.overlay, mime_with([str(tmp_path)]), row_y(1))

    target = controller._data.projects[1]
    assert [(r.type, r.target) for r in target.resources] == [(ResourceType.FOLDER, str(tmp_path))]
    assert controller._data.projects[0].resources == []
    assert storage.load().data.projects[1].resources[0].target == str(tmp_path)
    assert notices == [theme.TEXT_DROP_ADDED.format(name="나", count=1)]


def test_dropping_same_thing_again_says_already_linked(make_controller, tmp_path, notices):
    controller = make_controller(project("가"))
    mime = mime_with([str(tmp_path)])
    drop(controller.overlay, mime, row_y(0))

    drop(controller.overlay, mime, row_y(0))

    assert len(controller._data.projects[0].resources) == 1
    assert notices[-1] == theme.TEXT_DROP_ALREADY


def test_drop_outside_rows_asks_which_project(qapp, make_controller, tmp_path, notices):
    controller = make_controller(*[project(f"p{i}", i + 1) for i in range(5)])
    seen = []

    def act() -> None:
        popup = qapp.activePopupWidget()
        actions = [action for action in popup.actions() if not action.isSeparator()]
        seen.append([action.text() for action in actions])
        next(action for action in actions if action.text() == "p4").trigger()
        popup.close()

    QTimer.singleShot(0, act)
    drop(controller.overlay, mime_with(["https://example.com"]), PADDING + 3 * ROW_HEIGHT + 5)

    assert seen[0][0] == theme.TEXT_DROP_CHOOSE
    assert seen[0][1:] == ["p0", "p1", "p2", "p3", "p4"]
    assert controller._data.projects[4].resources[0].target == "https://example.com"


def test_closing_project_choice_links_nothing(qapp, make_controller, tmp_path):
    controller = make_controller(project("가"))

    QTimer.singleShot(0, lambda: qapp.activePopupWidget().close())
    controller.attach_dropped("", [(ResourceType.FOLDER, str(tmp_path))], QPoint(1, 1))

    assert controller._data.projects[0].resources == []
    assert not storage.data_path().exists()


def test_drop_with_no_projects_says_create_one_first(make_controller, tmp_path, notices):
    controller = make_controller()

    drop(controller.overlay, mime_with([str(tmp_path)]), row_y(0))

    assert notices == [theme.TEXT_DROP_NO_PROJECT]


def test_drop_on_expanded_list_row(make_controller, tmp_path, notices):
    controller = make_controller(project("가", 1), project("나", 2))
    controller.shell.show_list(pinned=True)
    row = controller.shell.panel.content().row_widgets[1]

    assert drag_enter(row, mime_with([str(tmp_path)]), 10).isAccepted()
    assert row._drop_target is True
    drop(row, mime_with([str(tmp_path)]), 10)

    assert controller._data.projects[1].resources[0].target == str(tmp_path)
    assert notices == [theme.TEXT_DROP_ADDED.format(name="나", count=1)]


def test_drop_on_detail_panel_links_and_shows_it(make_controller, tmp_path):
    item = project("가")
    controller = make_controller(item)
    controller.open_detail(item.id)

    drop(controller.shell.panel.content(), mime_with([str(tmp_path), "https://a.com"]), 50)

    assert len(item.resources) == 2
    assert len(controller.shell.panel.content().resource_rows) == 2


def test_dragging_over_edge_sliver_opens_tab(make_controller, tmp_path):
    controller = make_controller(project("가"), display_mode=DisplayMode.EDGE)
    assert not controller.overlay.is_peeking()

    drag_enter(controller.overlay, mime_with([str(tmp_path)]), row_y(0))

    assert controller.overlay.is_peeking()


def test_drop_on_completed_project_id_asks_instead(qapp, make_controller, tmp_path):
    done = project("끝남")
    done.status = ProjectStatus.DONE
    active = project("진행")
    controller = make_controller(done, active)

    def act() -> None:
        popup = qapp.activePopupWidget()
        next(a for a in popup.actions() if a.text() == "진행").trigger()
        popup.close()

    QTimer.singleShot(0, act)
    controller.attach_dropped(done.id, [(ResourceType.FOLDER, str(tmp_path))], QPoint(1, 1))

    assert done.resources == []
    assert active.resources[0].target == str(tmp_path)
