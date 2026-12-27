"""앱 골격: QApplication, 단일 인스턴스, 위젯과 트레이 아이콘, 갱신 타이머."""

import logging
import os
import signal
import sys
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from PySide6.QtCore import (
    QDir,
    QLockFile,
    QObject,
    QPoint,
    QStandardPaths,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCursor,
    QGuiApplication,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QToolTip,
)

from dday_alarm import __version__, launcher, storage, winapi
from dday_alarm.command_server import CommandServer
from dday_alarm.ipc import command_server_name, instance_server_name
from dday_alarm.logic import (
    ProjectInput,
    add_project,
    archive_project,
    attach_resources,
    complete_current_milestone,
    complete_passed_milestones,
    complete_project,
    dday_info,
    delete_project,
    effective_opacity,
    find_project,
    resources_by_type,
    restore_project,
    set_memo,
    set_milestone_done,
    set_pinned,
    set_progress_mode,
    sorted_active_projects,
    update_project,
    update_settings,
)
from dday_alarm.models import (
    AppData,
    DisplayMode,
    ProgressMode,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Theme,
    now_local,
)
from dday_alarm.notifier import notification_body, take_due_notifications
from dday_alarm.templates import Template, load_templates
from dday_alarm.ui import theme
from dday_alarm.ui.archive_dialog import ArchiveDialog
from dday_alarm.ui.board_dialog import BoardDialog
from dday_alarm.ui.detail_panel import DetailPanel
from dday_alarm.ui.edge_widget import EdgeWidget
from dday_alarm.ui.expanded_list import ExpandedList
from dday_alarm.ui.icon import app_icon
from dday_alarm.ui.overlay import OverlayWidget, overlay_rows
from dday_alarm.ui.overview_panel import CalendarState
from dday_alarm.ui.project_dialog import ProjectDialog
from dday_alarm.ui.settings_dialog import SettingsDialog
from dday_alarm.ui.shell import Mode, WidgetShell
from dday_alarm.ui.style import apply_theme, dialog_stylesheet
from dday_alarm.ui.views import (
    DetailView,
    ListView,
    backup_rows,
    board_columns,
    detail_view,
    list_view,
    stored_rows,
)

logger = logging.getLogger("dday_alarm")

ShownView = ListView | DetailView | None

REFRESH_INTERVAL_MS = 60_000
FULLSCREEN_CHECK_MS = 2_000
MEMO_SAVE_DELAY_MS = 800
# 한 번만 튀는 판정(2026-11-06 실제 로그에서 2초짜리가 있었다)으로 위젯이 깜빡이지 않게 한다.
FULLSCREEN_CONFIRM_CHECKS = 2
INSTANCE_LOCK_TIMEOUT_MS = 5_000
INSTANCE_CONNECT_TIMEOUT_MS = 1_000
LOG_FILE_NAME = "dday_alarm.log"
LOG_MAX_BYTES = 256 * 1024


def instance_lock_path(name: str) -> str:
    return str(Path(QDir.tempPath()) / f"{name}.lock")


class SingleInstance(QObject):
    activated = Signal()  # 두 번째 실행이 기존 인스턴스를 불렀을 때

    def __init__(self, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

    def acquire(self) -> bool:
        """이 프로세스가 첫 인스턴스가 되면 True. 이미 실행 중이면 그쪽을 부르고 False."""
        # Windows의 QLocalServer.listen은 같은 이름이어도 성공하므로 실패로 중복을 알 수 없다.
        # 확인과 listen 사이를 잠가서 동시에 실행해도 하나만 살아남게 한다.
        lock = QLockFile(instance_lock_path(self._name))
        locked = lock.tryLock(INSTANCE_LOCK_TIMEOUT_MS)
        if not locked:
            logger.warning("단일 인스턴스 잠금을 얻지 못했습니다: %s", lock.error())
        try:
            if self._call_running_instance():
                return False
            if not self._server.listen(self._name):
                logger.warning("단일 인스턴스 서버 시작 실패: %s", self._server.errorString())
            return True
        finally:
            if locked:
                lock.unlock()

    def _call_running_instance(self) -> bool:
        socket = QLocalSocket(self)
        socket.connectToServer(self._name)
        connected = socket.waitForConnected(INSTANCE_CONNECT_TIMEOUT_MS)
        if connected:
            socket.disconnectFromServer()
        socket.deleteLater()
        return connected

    def _on_new_connection(self) -> None:
        # 연결 자체가 신호다. 주고받을 내용은 없다.
        while self._server.hasPendingConnections():
            self._server.nextPendingConnection().deleteLater()
        self.activated.emit()


def tray_tooltip(data: AppData, now: datetime) -> str:
    projects = sorted_active_projects(data.projects)
    if not projects:
        return f"{theme.APP_NAME}\n{theme.TEXT_NO_PROJECTS}"
    top = projects[0]
    label = dday_info(top, now, data.settings.dday_show_minutes).label
    return f"{theme.APP_NAME}\n{top.name} {label}"


def position_from_settings(position: dict | None) -> QPoint | None:
    """직접 고친 파일의 잘못된 값은 기본 위치로 처리한다."""
    if position is None:
        return None
    x, y = position.get("x"), position.get("y")
    if type(x) is not int or type(y) is not int:
        return None
    return QPoint(x, y)


def edge_y_from_settings(position: dict | None) -> int | None:
    value = position.get("edge_y") if position else None
    return value if type(value) is int else None


class AppController(QObject):
    """위젯과 트레이 아이콘, 주기적 갱신을 묶는다."""

    def __init__(self, data: AppData, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self._project_dialog: ProjectDialog | None = None
        self._archive_dialog: ArchiveDialog | None = None
        self._settings_dialog: SettingsDialog | None = None
        self._board_dialog: BoardDialog | None = None
        self._selected: set[str] = set()
        self._missing_resources: set[str] = set()
        self._shown_view: ShownView = None
        self._calendar = CalendarState()
        apply_theme(QApplication.instance(), data.settings.theme)
        self._build_collapsed_view()

        self.new_project_action = QAction(theme.TEXT_NEW_PROJECT, self)
        self.new_project_action.triggered.connect(self.open_new_project)
        self.board_action = QAction(theme.TEXT_BOARD, self)
        self.board_action.triggered.connect(self.open_board)
        self.archive_action = QAction(theme.TEXT_ARCHIVE_TITLE, self)
        self.archive_action.triggered.connect(self.open_archive)
        self.toggle_widget_action = QAction(theme.TEXT_HIDE_WIDGET, self)
        self.toggle_widget_action.triggered.connect(self.toggle_widget)
        # 설정 창이 생기기 전까지 트레이 메뉴에서 바꾼다 (ROADMAP v0.3).
        self.always_on_top_action = QAction(
            theme.TEXT_ALWAYS_ON_TOP, self, checkable=True, checked=data.settings.always_on_top
        )
        self.always_on_top_action.triggered.connect(self.set_always_on_top)
        self.dday_minutes_action = QAction(
            theme.TEXT_DDAY_SHOW_MINUTES,
            self,
            checkable=True,
            checked=data.settings.dday_show_minutes,
        )
        self.dday_minutes_action.triggered.connect(self.set_dday_show_minutes)
        self.autostart_action = QAction(
            theme.TEXT_AUTOSTART, self, checkable=True, checked=winapi.is_autostart_enabled()
        )
        self.autostart_action.triggered.connect(self.set_autostart)
        self.edge_mode_action = QAction(
            theme.TEXT_EDGE_MODE,
            self,
            checkable=True,
            checked=data.settings.display_mode is DisplayMode.EDGE,
        )
        self.edge_mode_action.triggered.connect(self.set_edge_mode)
        self.hide_on_fullscreen_action = QAction(
            theme.TEXT_HIDE_ON_FULLSCREEN,
            self,
            checkable=True,
            checked=data.settings.hide_on_fullscreen,
        )
        self.hide_on_fullscreen_action.triggered.connect(self.set_hide_on_fullscreen)
        self.reset_position_action = QAction(theme.TEXT_RESET_POSITION, self)
        self.reset_position_action.triggered.connect(self.reset_position)
        self.quit_action = QAction(theme.TEXT_QUIT, self)
        self.quit_action.triggered.connect(QApplication.quit)

        # setContextMenu는 소유권을 가져가지 않으므로 참조를 유지한다.
        self.menu = QMenu()
        # 설정 동작은 설정 창으로 옮기고 트레이 메뉴는 자주 쓰는 것만 둔다 (SPEC §5.4).
        self.settings_action = QAction(theme.TEXT_SETTINGS, self)
        self.settings_action.triggered.connect(self.open_settings)
        self.menu.addAction(self.new_project_action)
        self.menu.addAction(self.board_action)
        self.menu.addAction(self.archive_action)
        self.menu.addAction(self.toggle_widget_action)
        self.menu.addSeparator()
        self.menu.addAction(self.settings_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)

        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.messageClicked.connect(self._on_notification_clicked)
        self._notified_project_id: str | None = None
        # 종료 뒤 작업 표시줄에 유령 아이콘이 남지 않게 한다.
        QApplication.instance().aboutToQuit.connect(self.tray.hide)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(REFRESH_INTERVAL_MS)
        # 분 단위 표시에 정밀한 타이머는 필요 없다. OS가 다른 작업과 묶어서 깨우게 둔다.
        self.refresh_timer.setTimerType(Qt.TimerType.VeryCoarseTimer)
        self.refresh_timer.timeout.connect(self.refresh)

        # 숨기기 메뉴로 숨긴 것과 전체화면 때문에 숨은 것을 구분한다.
        self._user_visible = True
        self._fullscreen_active = False
        self._show_over_fullscreen = False
        self._fullscreen_streak = 0
        self.fullscreen_timer = QTimer(self)
        self.fullscreen_timer.setInterval(FULLSCREEN_CHECK_MS)
        self.fullscreen_timer.setTimerType(Qt.TimerType.VeryCoarseTimer)
        self.fullscreen_timer.timeout.connect(self.check_fullscreen)

        # 글자마다 파일에 쓰지 않도록 입력을 멈춘 뒤에 저장한다.
        self.memo_save_timer = QTimer(self, singleShot=True, interval=MEMO_SAVE_DELAY_MS)
        self.memo_save_timer.timeout.connect(self._save)
        QApplication.instance().aboutToQuit.connect(self.flush_pending_save)

    def _build_collapsed_view(self) -> None:
        """표시 방식에 맞는 접힌 위젯과 셸을 만든다."""
        settings = self._data.settings
        opacity = effective_opacity(settings)
        if settings.display_mode is DisplayMode.EDGE:
            self.overlay = EdgeWidget(opacity, settings.always_on_top, settings.collapse_delay_ms)
            edge_y = edge_y_from_settings(settings.position)
            custom = None if edge_y is None else QPoint(0, edge_y)
        else:
            self.overlay = OverlayWidget(opacity, settings.always_on_top)
            custom = position_from_settings(settings.position)
        self.overlay.row_context_requested.connect(self._show_row_menu)
        self.overlay.row_clicked.connect(self.open_detail)
        self.overlay.new_project_requested.connect(self.open_new_project)
        self.overlay.background_context_requested.connect(self._show_background_menu)
        self.overlay.moved.connect(self._on_overlay_moved)
        self.overlay.items_dropped.connect(self.attach_dropped)
        self.overlay.set_custom_position(custom)
        self.shell = WidgetShell(
            self.overlay,
            self._build_list,
            self._build_detail,
            hover_expand_ms=settings.hover_expand_ms,
            collapse_delay_ms=settings.collapse_delay_ms,
            opacity=opacity,
            always_on_top=settings.always_on_top,
            has_rows=lambda: bool(sorted_active_projects(self._data.projects)),
            has_selection=lambda: bool(self._selected),
            parent=self,
        )
        self.shell.closed.connect(self._on_panel_closed)
        self.shell.escape_pressed.connect(self._on_escape)

    def _on_panel_closed(self) -> None:
        self._selected.clear()
        self._calendar = CalendarState()  # 다시 열면 오늘부터 보인다.

    def set_edge_mode(self, enabled: bool) -> None:
        self.edge_mode_action.setChecked(enabled)
        mode = DisplayMode.EDGE if enabled else DisplayMode.FLOATING
        update_settings(self._data, display_mode=mode)
        self._rebuild_collapsed_view()
        self._save()

    def _rebuild_collapsed_view(self) -> None:
        """표시 방식이나 데이터 전체가 바뀌었을 때 접힌 위젯과 셸을 새로 만든다."""
        was_visible = self.shell.is_visible()
        old_overlay, old_shell = self.overlay, self.shell
        old_shell.collapse()
        self._build_collapsed_view()
        self.overlay.set_content(*overlay_rows(self._data, now_local()))
        self.shell.set_visible(was_visible)
        # 새 위젯을 먼저 보여서 아무 창도 없는 순간을 만들지 않는다.
        old_overlay.hide()
        old_overlay.deleteLater()
        old_shell.deleteLater()

    def start(self) -> None:
        # 알림은 트레이 아이콘이 보여야 뜨므로 먼저 띄운다.
        self.tray.show()
        self.refresh()
        self.show_widget()
        self.refresh_timer.start()
        if self._data.settings.hide_on_fullscreen:
            self.fullscreen_timer.start()
            self.check_fullscreen()

    def refresh(self) -> None:
        now = now_local()
        completed = complete_passed_milestones(self._data, now)
        self.overlay.set_content(*overlay_rows(self._data, now))
        tooltip = tray_tooltip(self._data, now)
        if tooltip != self.tray.toolTip():
            self.tray.setToolTip(tooltip)
        self._refresh_panel(now)
        notified = self._send_due_notifications(now)
        if completed or notified:
            # 저장에 실패해도 이번 실행에서는 다시 알리지 않는다.
            self._save()

    def _send_due_notifications(self, now: datetime) -> bool:
        """알림을 보내고, 보낸 기록이 바뀌어 저장이 필요한지를 돌려준다."""
        notifications, changed = take_due_notifications(self._data, now)
        if notifications:
            self._notified_project_id = notifications[0].project_id
            self.tray.showMessage(theme.TEXT_NOTIFY_TITLE, notification_body(notifications, now))
        return changed

    def _on_notification_clicked(self) -> None:
        if self._notified_project_id is not None:
            self.show_widget()
            self.open_detail(self._notified_project_id)

    def _refresh_panel(self, now: datetime) -> None:
        """패널이 열려 있고 내용이 바뀌었을 때만 다시 만든다."""
        if self.shell.mode is Mode.COLLAPSED:
            return
        if self.shell.mode is Mode.LIST:
            if not sorted_active_projects(self._data.projects):
                self.shell.collapse()
                return
            view = list_view(self._data, now)
        else:
            project = find_project(self._data, self.shell.detail_id)
            if project is None or project.status is not ProjectStatus.ACTIVE:
                self.shell.collapse()
                return
            view = detail_view(project, self._data, now, self._missing_resources)
        if view != self._shown_view:
            self.shell.rebuild()

    def _build_list(self) -> ExpandedList:
        view = list_view(self._data, now_local())
        self._shown_view = view
        self._selected &= {row.project_id for row in view.rows}
        content = ExpandedList(view, self._selected, self._calendar)
        content.project_clicked.connect(self.open_detail)
        content.project_context_requested.connect(self._show_row_menu)
        content.resource_clicked.connect(self.open_resources)
        content.resources_dropped.connect(self.attach_dropped)
        content.new_project_clicked.connect(self.open_new_project)
        content.settings_clicked.connect(self.open_settings)
        content.selection_toggled.connect(self.set_selected)
        content.select_all_clicked.connect(self.select_all)
        content.clear_selection_clicked.connect(self.clear_selection)
        content.complete_steps_clicked.connect(self.complete_selected_steps)
        content.complete_projects_clicked.connect(self.complete_selected_projects)
        content.delete_clicked.connect(self.confirm_delete_selected)
        return content

    def _build_detail(self, project_id: str) -> DetailPanel:
        project = find_project(self._data, project_id)
        view = detail_view(project, self._data, now_local(), self._missing_resources)
        self._shown_view = view
        content = DetailPanel(view)
        content.back_clicked.connect(self.back_to_list)
        content.close_clicked.connect(self.shell.collapse)
        content.pin_clicked.connect(lambda: self.toggle_pin(project_id))
        content.progress_mode_clicked.connect(lambda mode: self.change_mode(project_id, mode))
        content.milestone_clicked.connect(lambda m: self.toggle_milestone(project_id, m))
        content.resource_clicked.connect(lambda r, pos: self.open_one_resource(project_id, r, pos))
        content.open_all_clicked.connect(lambda: self.open_all_resources(project_id))
        content.items_dropped.connect(
            lambda items, pos: self.attach_dropped(project_id, items, pos)
        )
        content.edit_clicked.connect(lambda: self.open_edit_project(project_id))
        content.complete_clicked.connect(lambda: self.mark_project_done(project_id))
        content.archive_clicked.connect(lambda: self.archive(project_id))
        content.memo_changed.connect(lambda memo: self.set_memo(project_id, memo))
        content.delete_clicked.connect(lambda: self.confirm_delete_project(project_id))
        return content

    def open_detail(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is None:
            return
        self._selected.clear()
        self._update_missing_resources(project)
        self.shell.show_detail(project_id)

    def _update_missing_resources(self, project: Project | None) -> None:
        # 끊긴 네트워크 드라이브는 확인이 오래 걸릴 수 있으므로 60초 갱신에서는 하지 않는다.
        self._missing_resources = {
            resource.id
            for resource in (project.resources if project else [])
            if not launcher.resource_exists(resource)
        }

    def back_to_list(self) -> None:
        self.shell.show_list(pinned=True)

    def _on_escape(self) -> None:
        if self._selected:
            self.clear_selection()
        else:
            self.shell.collapse()

    def set_selected(self, project_id: str, selected: bool) -> None:
        if selected:
            self._selected.add(project_id)
            self.shell.activate_panel()
        else:
            self._selected.discard(project_id)
        self.shell.rebuild()

    def select_all(self) -> None:
        self._selected |= {project.id for project in sorted_active_projects(self._data.projects)}
        self.shell.rebuild()

    def clear_selection(self) -> None:
        self._selected.clear()
        self.shell.rebuild()

    def _selected_projects(self) -> list[Project]:
        return [project for project in self._data.projects if project.id in self._selected]

    def complete_selected_steps(self) -> None:
        now = now_local()
        for project in self._selected_projects():
            complete_current_milestone(project, now)
        self._selected.clear()
        self._after_data_change()

    def complete_selected_projects(self) -> None:
        now = now_local()
        for project in self._selected_projects():
            complete_project(project, now)
        self._selected.clear()
        self._after_data_change()

    def confirm_delete_selected(self) -> None:
        projects = self._selected_projects()
        names = "\n".join(f"· {project.name}" for project in projects)
        text = theme.TEXT_DELETE_CONFIRM_MANY.format(count=len(projects), names=names)
        if self._ask_delete(text):
            for project in projects:
                delete_project(self._data, project.id)
            self._selected.clear()
            self._after_data_change()

    def toggle_pin(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None:
            set_pinned(project, not project.pinned)
            self._after_data_change()

    def change_mode(self, project_id: str, mode: ProgressMode) -> None:
        project = find_project(self._data, project_id)
        if project is not None:
            set_progress_mode(project, mode)
            self._after_data_change()

    def toggle_milestone(self, project_id: str, milestone_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is None:
            return
        for milestone in project.milestones:
            if milestone.id == milestone_id:
                set_milestone_done(milestone, not milestone.done, now_local())
                self._after_data_change()
                return

    def archive(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None:
            archive_project(project)
            self._after_data_change()

    def open_one_resource(self, project_id: str, resource_id: str, position: QPoint) -> None:
        project = find_project(self._data, project_id)
        if project is None:
            return
        for resource in project.resources:
            if resource.id == resource_id:
                self._open_resource(resource, position)
                return

    def open_all_resources(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is None:
            return
        missing = 0
        for resource in project.resources:
            if launcher.resource_exists(resource):
                launcher.open_resource(resource)
            else:
                missing += 1
        if missing:
            self._show_notice(theme.TEXT_OPEN_ALL_MISSING.format(count=missing), QCursor.pos())

    def show_widget(self) -> None:
        self._user_visible = True
        # 전체화면 중에 직접 불렀다면 그 전체화면이 끝날 때까지 보여준다.
        self._show_over_fullscreen = self._fullscreen_active
        self.shell.set_visible(True)
        self.toggle_widget_action.setText(theme.TEXT_HIDE_WIDGET)

    def hide_widget(self) -> None:
        self._user_visible = False
        self._show_over_fullscreen = False
        self.shell.set_visible(False)
        self.toggle_widget_action.setText(theme.TEXT_SHOW_WIDGET)

    def check_fullscreen(self) -> None:
        active = winapi.is_fullscreen_active()
        # 숨길 때만 연속으로 확인한다. 전체화면이 끝나면 바로 다시 보여준다.
        self._fullscreen_streak = self._fullscreen_streak + 1 if active else 0
        if active and self._fullscreen_streak < FULLSCREEN_CONFIRM_CHECKS:
            return
        if active == self._fullscreen_active:
            return
        self._fullscreen_active = active
        # 드문 일이고, 위젯이 왜 사라졌는지 나중에 로그로 확인할 수 있게 남긴다.
        logger.info("전체화면 상태 변경: %s", active)
        if not active:
            self._show_over_fullscreen = False
        self._apply_fullscreen_visibility()

    def _apply_fullscreen_visibility(self) -> None:
        if not self._user_visible or self._show_over_fullscreen:
            return
        visible = not self._fullscreen_active
        if visible != self.shell.is_visible():
            self.shell.set_visible(visible)

    def set_hide_on_fullscreen(self, enabled: bool) -> None:
        update_settings(self._data, hide_on_fullscreen=enabled)
        self._apply_hide_on_fullscreen(enabled)
        self._save()

    def _apply_hide_on_fullscreen(self, enabled: bool) -> None:
        self.hide_on_fullscreen_action.setChecked(enabled)
        if enabled:
            self.fullscreen_timer.start()
            self.check_fullscreen()
        else:
            self.fullscreen_timer.stop()
            self._fullscreen_active = False
            self._show_over_fullscreen = False
            self._apply_fullscreen_visibility()

    def toggle_widget(self) -> None:
        if self.shell.is_visible():
            self.hide_widget()
        else:
            self.show_widget()

    def on_second_launch(self) -> None:
        self.show_widget()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # 항상 위 설정을 끄면 위젯이 다른 창에 가려지므로 아이콘 클릭으로 다시 불러온다.
        if reason is QSystemTrayIcon.ActivationReason.Trigger:
            self.show_widget()

    def open_new_project(self) -> None:
        values = self._ask_project_values(None)
        if values is not None:
            add_project(self._data, values)
            self._after_data_change()

    def open_edit_project(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is None:
            return
        values = self._ask_project_values(project)
        if values is not None:
            update_project(project, values)
            self._after_data_change()

    def _ask_project_values(self, project: Project | None) -> ProjectInput | None:
        # 트레이 메뉴는 모달 창이 떠 있어도 열리므로 창이 겹치지 않게 막는다.
        if self._project_dialog is not None:
            self._project_dialog.activateWindow()
            return None
        dialog = ProjectDialog(project, templates=self._templates_for(project))
        self._project_dialog = dialog
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            return dialog.values()
        finally:
            self._project_dialog = None
            dialog.deleteLater()
            self.shell.activate_panel()

    @staticmethod
    def _templates_for(project: Project | None) -> list[Template]:
        # 창을 열 때만 읽어서 평소에는 메모리를 쓰지 않는다.
        if project is not None:
            return []
        try:
            return load_templates(storage.data_dir())
        except (OSError, ValueError):
            logger.exception("기본 템플릿을 읽지 못했습니다")
            return []

    def _show_row_menu(self, project_id: str, position: QPoint) -> None:
        menu = QMenu()
        menu.addAction(theme.TEXT_EDIT, lambda: self.open_edit_project(project_id))
        menu.addAction(theme.TEXT_COMPLETE, lambda: self.mark_project_done(project_id))
        menu.addSeparator()
        menu.addAction(theme.TEXT_DELETE, lambda: self.confirm_delete_project(project_id))
        menu.addSeparator()
        menu.addAction(theme.TEXT_NEW_PROJECT, self.open_new_project)
        menu.addAction(theme.TEXT_SETTINGS, self.open_settings)
        menu.exec(position)
        menu.deleteLater()

    def _show_background_menu(self, position: QPoint) -> None:
        menu = QMenu()
        menu.addAction(theme.TEXT_NEW_PROJECT, self.open_new_project)
        menu.addAction(theme.TEXT_BOARD, self.open_board)
        menu.addAction(theme.TEXT_ARCHIVE_TITLE, self.open_archive)
        menu.addSeparator()
        # 트레이 아이콘은 Windows가 숨겨 두는 경우가 많아서 위젯에서도 설정을 열 수 있게 한다.
        menu.addAction(theme.TEXT_SETTINGS, self.open_settings)
        menu.exec(position)
        menu.deleteLater()

    def open_board(self) -> None:
        if self._board_dialog is not None:
            self._board_dialog.activateWindow()
            return
        dialog = BoardDialog(board_columns(self._data, now_local()))
        opened: list[str] = []
        # 카드를 누르면 보드를 닫고 그 프로젝트의 상세 패널을 연다.
        dialog.project_clicked.connect(
            lambda project_id: (opened.append(project_id), dialog.accept())
        )
        self._board_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._board_dialog = None
            dialog.deleteLater()
        if opened:
            self.show_widget()
            self.open_detail(opened[0])

    def set_memo(self, project_id: str, memo: str) -> None:
        """데이터에는 바로 넣고 저장만 미룬다. 그래서 패널을 다시 만들어도 내용을 잃지 않는다."""
        project = find_project(self._data, project_id)
        if project is not None and project.memo != memo:
            set_memo(project, memo)
            self.memo_save_timer.start()

    def flush_pending_save(self) -> None:
        if self.memo_save_timer.isActive():
            self.memo_save_timer.stop()
            self._save()

    def open_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(self._data.settings, winapi.is_autostart_enabled())
        dialog.theme_changed.connect(self.set_theme)
        dialog.edge_mode_changed.connect(self.set_edge_mode)
        dialog.max_visible_changed.connect(self.set_max_visible)
        dialog.show_all_changed.connect(self.set_show_all_projects)
        dialog.opacity_changed.connect(self.set_opacity)
        dialog.always_on_top_changed.connect(self.set_always_on_top)
        dialog.dday_minutes_changed.connect(self.set_dday_show_minutes)
        dialog.hide_on_fullscreen_changed.connect(self.set_hide_on_fullscreen)
        dialog.notify_offsets_changed.connect(self.set_notify_offsets)
        dialog.autostart_changed.connect(self.set_autostart)
        dialog.reset_position_clicked.connect(self.reset_position)
        dialog.export_clicked.connect(self.export_data)
        dialog.import_clicked.connect(self.import_data)
        dialog.backups_clicked.connect(self.open_backups)
        dialog.notify_hour_changed.connect(self.set_notify_hour)
        self._settings_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._settings_dialog = None
            dialog.deleteLater()

    def export_data(self) -> None:
        path = self._choose_export_path()
        if path is None:
            return
        try:
            storage.export_data(self._data, path)
        except OSError as error:
            logger.exception("데이터를 내보내지 못했습니다")
            self._show_message(theme.TEXT_EXPORT_FAILED.format(error=error), warning=True)
            return
        self._show_message(theme.TEXT_EXPORT_DONE.format(path=path))

    def import_data(self) -> None:
        """고른 파일로 전체를 바꾼다. 새 데이터가 디스크에 저장된 뒤에만 화면을 바꾼다."""
        if self._import_blocked():
            return
        path = self._choose_import_path()
        if path is not None:
            self._replace_with_file(path, theme.TEXT_IMPORT)

    def open_backups(self) -> None:
        """백업을 고르면 가져오기와 같은 확인과 백업을 거쳐 되돌린다."""
        if self._import_blocked():
            return
        # 드물게 여는 창이므로 그때 불러온다 (SPEC §10).
        from dday_alarm.ui.backup_dialog import BackupDialog

        rows = backup_rows(storage.list_backups(), now_local())
        dialog = BackupDialog(rows, self._settings_dialog)
        dialog.exec()
        path = dialog.chosen
        dialog.deleteLater()
        if path is not None:
            self._replace_with_file(path, theme.TEXT_ROLL_BACK)

    def _replace_with_file(self, path: Path, action: str) -> None:
        try:
            incoming = storage.read_export(path)
        except storage.InvalidDataError as error:
            logger.warning("가져올 수 없는 파일입니다: %s", error)
            self._show_message(theme.TEXT_IMPORT_INVALID.format(path=path), warning=True)
            return
        except OSError as error:
            logger.exception("가져올 파일을 읽지 못했습니다")
            self._show_message(theme.TEXT_IMPORT_FAILED.format(error=error), warning=True)
            return
        # 확인창이 떠 있는 동안에도 트레이 메뉴로 프로젝트 창을 열 수 있어서 다시 확인한다.
        if not self._confirm_import(path, incoming, action) or self._import_blocked():
            return
        try:
            backup = storage.backup_before_import(self._data)
            storage.save(incoming)
        except OSError as error:
            logger.exception("데이터를 가져오지 못했습니다")
            self._show_message(theme.TEXT_IMPORT_FAILED.format(error=error), warning=True)
            return
        self._replace_data(incoming)
        self._show_message(theme.TEXT_IMPORT_DONE.format(path=backup))
        if self._settings_dialog is not None:
            # 창에 남은 값은 가져오기 전 설정이므로 닫는다.
            self._settings_dialog.accept()

    def run_command(self, request: dict[str, Any]) -> dict[str, Any]:
        """Claude가 보낸 명령을 화면에서 바꾼 것과 똑같이 저장하고 다시 그린다 (SPEC §8)."""
        # 처음 쓸 때만 불러와서 평소 메모리를 아낀다 (SPEC §10).
        from dday_alarm.commands import CommandError, Context, execute, find_command

        name = request.get("command")
        context = Context(
            self._data,
            now_local(),
            storage.data_dir(),
            lambda: storage.backup_before_claude(self._data),
        )
        try:
            command = find_command(name)
            # 열린 수정 창을 저장하면 그사이 Claude가 바꾼 단계가 사라진다.
            if not command.read_only and self._project_dialog is not None:
                return {"error": theme.TEXT_CLAUDE_BUSY}
            result = execute(context, name, request.get("arguments"))
        except CommandError as error:
            return {"error": str(error)}
        except OSError as error:
            logger.exception("Claude 변경 전 백업을 만들지 못했습니다")
            return {"error": f"백업을 만들지 못해 바꾸지 않았습니다: {error}"}
        if not command.read_only:
            logger.info("Claude 명령 실행: %s", name)
            self._selected &= {project.id for project in self._data.projects}
            if not self._after_archive_change():
                return {"error": theme.TEXT_SAVE_FAILED}
        return {"result": result}

    def _import_blocked(self) -> bool:
        # 수정 중인 프로젝트가 사라지면 저장한 내용이 조용히 없어진다.
        if self._project_dialog is None:
            return False
        self._show_message(theme.TEXT_IMPORT_BUSY, warning=True)
        return True

    def _replace_data(self, data: AppData) -> None:
        self.memo_save_timer.stop()  # 이전 데이터의 메모는 가져오기 전 백업에 들어 있다.
        self._data = data
        self._selected.clear()
        self._missing_resources.clear()
        self._notified_project_id = None
        self._shown_view = None
        settings = data.settings
        self.always_on_top_action.setChecked(settings.always_on_top)
        self.dday_minutes_action.setChecked(settings.dday_show_minutes)
        self.edge_mode_action.setChecked(settings.display_mode is DisplayMode.EDGE)
        self._rebuild_collapsed_view()
        self._apply_theme()
        self._apply_hide_on_fullscreen(settings.hide_on_fullscreen)
        if self._archive_dialog is not None:
            self._archive_dialog.set_rows(stored_rows(self._data, now_local()))
        self.refresh()

    def _choose_export_path(self) -> Path | None:
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        name = theme.TEXT_EXPORT_FILE_NAME.format(date=now_local().strftime("%Y%m%d"))
        path, _ = QFileDialog.getSaveFileName(
            self._settings_dialog,
            theme.TEXT_EXPORT,
            str(Path(documents) / name),
            theme.TEXT_DATA_FILE_FILTER,
        )
        return Path(path) if path else None

    def _choose_import_path(self) -> Path | None:
        # 자동 백업을 바로 고를 수 있게 백업 폴더에서 시작한다.
        path, _ = QFileDialog.getOpenFileName(
            self._settings_dialog,
            theme.TEXT_IMPORT,
            str(storage.backup_dir()),
            theme.TEXT_DATA_FILE_FILTER,
        )
        return Path(path) if path else None

    def _confirm_import(
        self, path: Path, incoming: AppData, action: str = theme.TEXT_IMPORT
    ) -> bool:
        text = theme.TEXT_IMPORT_CONFIRM.format(
            path=path, current=len(self._data.projects), incoming=len(incoming.projects)
        )
        box = QMessageBox(
            QMessageBox.Icon.Warning, theme.APP_NAME, text, parent=self._settings_dialog
        )
        import_button = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton(theme.TEXT_CANCEL, QMessageBox.ButtonRole.RejectRole)
        # 실수로 Enter를 눌러도 바뀌지 않게 한다.
        box.setDefaultButton(cancel_button)
        box.exec()
        confirmed = box.clickedButton() is import_button
        box.deleteLater()
        return confirmed

    def _show_message(self, text: str, warning: bool = False) -> None:
        show = QMessageBox.warning if warning else QMessageBox.information
        show(self._settings_dialog, theme.APP_NAME, text)

    def set_max_visible(self, count: int) -> None:
        update_settings(self._data, max_visible=count)
        self._after_data_change()

    def set_show_all_projects(self, enabled: bool) -> None:
        update_settings(self._data, show_all_projects=enabled)
        self._after_data_change()

    def set_opacity(self, opacity: float, save: bool = True) -> None:
        update_settings(self._data, opacity=opacity)
        self._apply_opacity()
        if save:
            self._save()

    def _apply_opacity(self) -> None:
        opacity = effective_opacity(self._data.settings)
        self.overlay.set_opacity(opacity)
        self.shell.set_opacity(opacity)

    def set_theme(self, selected: Theme) -> None:
        update_settings(self._data, theme=selected)
        self._apply_theme()
        self._save()

    def _apply_theme(self) -> None:
        """다시 시작하지 않고 떠 있는 창까지 모두 새 테마로 그린다."""
        apply_theme(QApplication.instance(), self._data.settings.theme)
        self._apply_opacity()
        self.shell.rebuild()
        for dialog in (
            self._settings_dialog,
            self._project_dialog,
            self._archive_dialog,
            self._board_dialog,
        ):
            if dialog is not None:
                dialog.setStyleSheet(dialog_stylesheet())

    def set_notify_offsets(self, hours: list[int]) -> None:
        update_settings(self._data, default_notify_offsets_hours=list(hours))
        self._save()

    def set_notify_hour(self, hour: int) -> None:
        update_settings(self._data, notify_hour=hour)
        self._save()

    def open_archive(self) -> None:
        if self._archive_dialog is not None:
            self._archive_dialog.activateWindow()
            return
        dialog = ArchiveDialog(stored_rows(self._data, now_local()))
        dialog.restore_requested.connect(self.restore_from_archive)
        dialog.delete_requested.connect(self.delete_from_archive)
        self._archive_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._archive_dialog = None
            dialog.deleteLater()

    def restore_from_archive(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None:
            restore_project(project)
            self._after_archive_change()

    def delete_from_archive(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None and self._ask_delete(
            theme.TEXT_DELETE_CONFIRM.format(name=project.name)
        ):
            delete_project(self._data, project_id)
            self._after_archive_change()

    def _after_archive_change(self) -> bool:
        saved = self._after_data_change()
        if self._archive_dialog is not None:
            self._archive_dialog.set_rows(stored_rows(self._data, now_local()))
        return saved

    def attach_dropped(self, project_id: str, items: list, position: QPoint) -> None:
        """행에 놓았으면 그 프로젝트에, 아니면 어느 프로젝트에 연결할지 묻는다."""
        project = find_project(self._data, project_id) if project_id else None
        if project is None or project.status is not ProjectStatus.ACTIVE:
            project = self._choose_drop_target(position)
            if project is None:
                return
        added = attach_resources(project, items)
        if added:
            self._after_data_change()
            text = theme.TEXT_DROP_ADDED.format(name=project.name, count=added)
        else:
            text = theme.TEXT_DROP_ALREADY
        self._show_notice(text, position)

    def _choose_drop_target(self, position: QPoint) -> Project | None:
        projects = sorted_active_projects(self._data.projects)
        if not projects:
            self._show_notice(theme.TEXT_DROP_NO_PROJECT, position)
            return None
        menu = QMenu()
        menu.addAction(theme.TEXT_DROP_CHOOSE).setEnabled(False)
        menu.addSeparator()
        for project in projects:
            menu.addAction(project.name).setData(project.id)
        # exec()의 반환값은 마우스로 고를 때만 확실하므로 고른 항목을 신호로 받는다.
        chosen: list[QAction] = []
        menu.triggered.connect(chosen.append)
        menu.exec(position)
        menu.deleteLater()
        return find_project(self._data, chosen[0].data()) if chosen else None

    def open_resources(self, project_id: str, resource_type: str, position: QPoint) -> None:
        """같은 종류가 하나면 바로 열고, 여러 개면 고르게 한다."""
        project = find_project(self._data, project_id)
        if project is None:
            return
        kind = ResourceType(resource_type)
        group = resources_by_type(project).get(kind, [])
        if len(group) == 1:
            self._open_resource(group[0], position)
        elif group:
            self._show_resource_chooser(project, kind, group, position)

    def _open_resource(self, resource: Resource, position: QPoint) -> None:
        if not launcher.resource_exists(resource):
            self._show_notice(f"{theme.TEXT_PATH_MISSING}\n{resource.target}", position)
        elif not launcher.open_resource(resource):
            self._show_notice(f"{theme.TEXT_OPEN_FAILED}\n{resource.target}", position)

    def _show_notice(self, text: str, position: QPoint) -> None:
        # 알림 센터가 꺼져 있어도 보이도록 클릭한 자리에 바로 띄운다.
        QToolTip.showText(position, text, self.overlay)

    def _show_resource_chooser(
        self, project: Project, kind: ResourceType, group: list[Resource], position: QPoint
    ) -> None:
        menu = QMenu()
        menu.setToolTipsVisible(True)
        title = theme.TEXT_CHOOSER_TITLE.format(type_name=theme.RESOURCE_TYPE_NAMES[kind])
        menu.addAction(f"{title} · {project.name}").setEnabled(False)
        menu.addSeparator()
        for resource in group:
            text = resource.label or resource.target
            exists = launcher.resource_exists(resource)
            if not exists:
                # 탭 뒤의 글자는 메뉴 오른쪽에 정렬된다.
                text = f"{text}\t{theme.TEXT_PATH_MISSING}"
            action = menu.addAction(text)
            action.setToolTip(resource.target)
            action.setEnabled(exists)
            action.triggered.connect(lambda _=False, r=resource: self._open_resource(r, position))
        menu.exec(position)
        menu.deleteLater()

    def mark_project_done(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None:
            complete_project(project, now_local())
            self._after_data_change()

    def confirm_delete_project(self, project_id: str) -> None:
        project = find_project(self._data, project_id)
        if project is not None and self._ask_delete(
            theme.TEXT_DELETE_CONFIRM.format(name=project.name)
        ):
            delete_project(self._data, project_id)
            self._after_data_change()

    def _ask_delete(self, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, theme.APP_NAME, text)
        delete_button = box.addButton(theme.TEXT_DELETE, QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton(theme.TEXT_CANCEL, QMessageBox.ButtonRole.RejectRole)
        # 실수로 Enter를 눌러도 지워지지 않게 한다.
        box.setDefaultButton(cancel_button)
        box.exec()
        confirmed = box.clickedButton() is delete_button
        box.deleteLater()
        self.shell.activate_panel()
        return confirmed

    def _after_data_change(self) -> bool:
        # 선택이나 연결이 바뀌어도 값 비교로는 알 수 없으므로 패널을 항상 다시 만든다.
        self._shown_view = None
        self._update_missing_resources(find_project(self._data, self.shell.detail_id or ""))
        self.refresh()
        return self._save()

    def _on_overlay_moved(self, position: QPoint) -> None:
        current = self._data.settings.position or {}
        if self._data.settings.display_mode is DisplayMode.EDGE:
            # 떠 있는 위젯의 위치와 따로 기억해서 표시 방식을 바꿔도 잃지 않는다.
            updated = {**current, "edge_y": position.y()}
        else:
            screen = QGuiApplication.screenAt(position)
            updated = {
                **current,
                "screen": screen.name() if screen else "",
                "x": position.x(),
                "y": position.y(),
            }
        update_settings(self._data, position=updated)
        self._save()

    def reset_position(self) -> None:
        self.overlay.set_custom_position(None)
        update_settings(self._data, position=None)
        self._save()

    def set_always_on_top(self, enabled: bool) -> None:
        self.always_on_top_action.setChecked(enabled)
        update_settings(self._data, always_on_top=enabled)
        self.overlay.set_always_on_top(enabled)
        self.shell.set_always_on_top(enabled)
        self._save()

    def set_dday_show_minutes(self, enabled: bool) -> None:
        self.dday_minutes_action.setChecked(enabled)
        update_settings(self._data, dday_show_minutes=enabled)
        self._after_data_change()

    def set_autostart(self, enabled: bool) -> None:
        try:
            winapi.set_autostart(enabled)
        except OSError:
            logger.exception("컴퓨터 시작 시 실행 설정을 바꾸지 못했습니다")
            self.tray.showMessage(theme.APP_NAME, theme.TEXT_AUTOSTART_FAILED)
        # 체크 표시는 항상 레지스트리의 실제 상태를 따른다.
        actual = winapi.is_autostart_enabled()
        self.autostart_action.setChecked(actual)
        if self._settings_dialog is not None:
            self._settings_dialog.sync_autostart(actual)

    def repair_autostart(self) -> None:
        """앱 폴더를 옮긴 뒤 처음 켰을 때 자동 실행 등록을 새 위치로 고친다."""
        try:
            repaired = winapi.repair_autostart()
        except OSError:
            logger.exception("자동 실행 위치를 고치지 못했습니다")
            return
        if repaired:
            logger.info("자동 실행을 새 위치로 고쳤습니다")
            self.autostart_action.setChecked(True)
            self.tray.showMessage(theme.APP_NAME, theme.TEXT_AUTOSTART_REPAIRED)

    def _save(self) -> bool:
        """저장했으면 True. 실패는 여기서 알리므로 대부분의 호출은 결과를 보지 않아도 된다."""
        try:
            storage.save(self._data)
        except OSError:
            logger.exception("data.json을 저장하지 못했습니다")
            self.tray.showMessage(theme.APP_NAME, theme.TEXT_SAVE_FAILED)
            return False
        return True


def load_data_or_notify() -> AppData | None:
    """데이터를 읽고 문제가 있으면 사용자에게 알린다. 계속 실행할 수 없으면 None."""
    try:
        result = storage.load()
    except OSError as error:
        logger.exception("data.json을 읽지 못했습니다")
        QMessageBox.critical(
            None,
            theme.APP_NAME,
            theme.TEXT_UNREADABLE_DATA.format(path=storage.data_path(), error=error),
        )
        return None
    if result.corrupt_backup is not None:
        QMessageBox.warning(
            None, theme.APP_NAME, theme.TEXT_CORRUPT_DATA.format(path=result.corrupt_backup)
        )
    return result.data


class BoundedFileHandler(logging.FileHandler):
    """크기가 차면 이전 파일 하나만 남기고 새로 쓴다.

    logging.handlers.RotatingFileHandler는 socket, pickle 등을 함께 불러와
    메모리를 약 1.5MB 더 쓰므로 필요한 만큼만 직접 구현한다 (SPEC §10).
    """

    def emit(self, record: logging.LogRecord) -> None:
        if self.stream is not None and os.fstat(self.stream.fileno()).st_size >= LOG_MAX_BYTES:
            self._rotate()
        super().emit(record)

    def _rotate(self) -> None:
        self.stream.close()
        self.stream = None
        try:
            os.replace(self.baseFilename, f"{self.baseFilename}.1")
        except OSError:
            pass  # 교체하지 못해도 로그 때문에 앱이 멈추면 안 된다. 다음 기록 때 다시 시도한다.


def configure_logging() -> None:
    """자동 실행은 콘솔이 없으므로 파일에 남긴다. 파일 크기는 제한한다."""
    handlers: list[logging.Handler] = []
    # pythonw로 실행하면 sys.stderr가 None이다.
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    try:
        storage.data_dir().mkdir(parents=True, exist_ok=True)
        handlers.append(BoundedFileHandler(storage.data_dir() / LOG_FILE_NAME, encoding="utf-8"))
    except OSError:
        pass  # 로그를 못 남겨도 앱은 실행한다.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    sys.excepthook = log_uncaught_exception


def log_uncaught_exception(
    exc_type: type[BaseException], exc: BaseException, traceback: TracebackType | None
) -> None:
    logger.critical("처리되지 않은 예외", exc_info=(exc_type, exc, traceback))


def run() -> int:
    configure_logging()
    # Qt 이벤트 루프 안에서는 파이썬 시그널 처리기가 돌지 않아 Ctrl+C가 먹지 않는다.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = QApplication(sys.argv)
    app.setApplicationName(theme.APP_NAME)
    app.setWindowIcon(app_icon())
    # 트레이 앱이므로 안내창을 닫아도 종료되면 안 된다.
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    # 데이터를 읽지 못했다는 안내창도 앱의 색으로 뜨게 한다.
    apply_theme(app, Theme.DARK)

    instance = SingleInstance(instance_server_name(storage.data_dir()))
    if not instance.acquire():
        logger.info("이미 실행 중이므로 종료합니다")
        return 0

    data = load_data_or_notify()
    if data is None:
        return 1

    logger.info("D-day Alarm %s 시작 (데이터: %s)", __version__, storage.data_dir())
    controller = AppController(data)
    instance.activated.connect(controller.on_second_launch)
    controller.start()
    if storage.DATA_DIR_ENV not in os.environ:
        # 개발이나 측정용으로 따로 켠 앱이 사용자의 자동 실행을 바꾸면 안 된다.
        controller.repair_autostart()
    commands = CommandServer(command_server_name(storage.data_dir()), controller.run_command)
    commands.start()
    return app.exec()
