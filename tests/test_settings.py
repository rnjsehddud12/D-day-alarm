from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QApplication

from dday_alarm import storage, winapi
from dday_alarm.app import AppController
from dday_alarm.models import AppData, DisplayMode, Milestone, Project, Settings, Theme, now_local
from dday_alarm.ui import theme
from dday_alarm.ui.edge_widget import EdgeWidget
from dday_alarm.ui.settings_dialog import FONT_SIZE, SettingsDialog, notify_label


def projects(count: int) -> list[Project]:
    now = now_local()
    return [
        Project(
            name=f"p{index}",
            color="#4F7CFF",
            milestones=[Milestone(title="단계", due=now + timedelta(days=30 + index))],
        )
        for index in range(count)
    ]


@pytest.fixture
def make_dialog(qtbot):
    def make(settings: Settings | None = None, autostart: bool = False) -> SettingsDialog:
        dialog = SettingsDialog(settings or Settings(), autostart)
        qtbot.addWidget(dialog)
        return dialog

    return make


def test_dialog_shows_current_values(make_dialog):
    settings = Settings(
        display_mode=DisplayMode.EDGE,
        max_visible=5,
        opacity=0.6,
        always_on_top=False,
        dday_show_minutes=True,
        hide_on_fullscreen=False,
        default_notify_offsets_hours=[24, 1],
    )

    dialog = make_dialog(settings, autostart=True)

    assert dialog.edge_radio.isChecked()
    assert dialog.max_visible_spin.value() == 5
    assert dialog.opacity_slider.value() == 60
    assert dialog.opacity_label.text() == "60%"
    assert not dialog.always_on_top_check.isChecked()
    assert dialog.dday_minutes_check.isChecked()
    assert not dialog.hide_on_fullscreen_check.isChecked()
    assert {h for h, c in dialog.notify_checks.items() if c.isChecked()} == {24, 1}
    assert dialog.autostart_check.isChecked()


def test_custom_notify_offset_from_file_is_kept_as_choice(make_dialog):
    dialog = make_dialog(Settings(default_notify_offsets_hours=[12]))

    assert dialog.notify_checks[12].text() == "12시간 전"
    assert dialog.notify_checks[12].isChecked()
    assert list(dialog.notify_checks) == [72, 24, 12, 3, 1]


def test_out_of_range_saved_count_is_clamped_in_spinbox(make_dialog):
    assert make_dialog(Settings(max_visible=99)).max_visible_spin.value() == 10


def test_notify_label():
    assert notify_label(72) == "3일 전"
    assert notify_label(5) == "5시간 전"


def test_notify_toggle_emits_sorted_selection(qtbot, make_dialog):
    dialog = make_dialog(Settings(default_notify_offsets_hours=[72, 24, 3]))

    with qtbot.waitSignal(dialog.notify_offsets_changed) as signal:
        dialog.notify_checks[1].setChecked(True)

    assert signal.args == [[72, 24, 3, 1]]


def test_opacity_drag_previews_and_saves_on_release(qtbot, make_dialog):
    dialog = make_dialog()
    emitted = []
    dialog.opacity_changed.connect(lambda value, save: emitted.append((value, save)))

    dialog.opacity_slider.setSliderDown(True)
    dialog.opacity_slider.setValue(70)
    dialog.opacity_slider.setSliderDown(False)

    assert emitted[0] == (0.7, False)
    assert emitted[-1] == (0.7, True)


def test_opacity_keyboard_change_saves_immediately(make_dialog):
    dialog = make_dialog()
    emitted = []
    dialog.opacity_changed.connect(lambda value, save: emitted.append((value, save)))

    dialog.opacity_slider.setValue(50)

    assert emitted == [(0.5, True)]


@pytest.fixture
def make_controller(qapp):
    created = []

    def make(count: int = 5, **settings) -> AppController:
        values = {"default_notify_offsets_hours": [], **settings}
        controller = AppController(AppData(settings=Settings(**values), projects=projects(count)))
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


def in_settings(controller, act) -> None:
    def step() -> None:
        act(controller._settings_dialog)
        controller._settings_dialog.accept()

    QTimer.singleShot(0, step)
    controller.settings_action.trigger()


def test_tray_opens_settings_and_closing_destroys_it(make_controller):
    controller = make_controller()

    in_settings(controller, lambda dialog: None)

    assert controller._settings_dialog is None


def test_max_visible_applies_immediately_and_survives_restart(make_controller):
    controller = make_controller(count=6)
    assert len(controller.overlay._rows) == 3

    in_settings(controller, lambda dialog: dialog.max_visible_spin.setValue(5))

    assert len(controller.overlay._rows) == 5
    assert controller.overlay._more_count == 1
    assert storage.load().data.settings.max_visible == 5


def test_count_choice_starts_limited_with_spin_enabled(make_dialog):
    dialog = make_dialog()

    assert dialog.limited_radio.isChecked()
    assert dialog.max_visible_spin.isEnabled()


def test_show_all_choice_disables_count_and_emits(qtbot, make_dialog):
    dialog = make_dialog()

    with qtbot.waitSignal(dialog.show_all_changed) as signal:
        dialog.show_all_radio.setChecked(True)

    assert signal.args == [True]
    assert not dialog.max_visible_spin.isEnabled()


def test_saved_show_all_is_shown_selected(make_dialog):
    dialog = make_dialog(Settings(show_all_projects=True, max_visible=4))

    assert dialog.show_all_radio.isChecked()
    assert not dialog.max_visible_spin.isEnabled()
    assert dialog.max_visible_spin.value() == 4


def test_show_all_removes_more_line_and_keeps_count_for_later(make_controller):
    controller = make_controller(count=9, max_visible=4)
    assert controller.overlay._more_count == 5

    in_settings(controller, lambda dialog: dialog.show_all_radio.setChecked(True))

    assert len(controller.overlay._rows) == 9
    assert controller.overlay._more_count == 0
    saved = storage.load().data.settings
    assert saved.show_all_projects is True
    assert saved.max_visible == 4

    in_settings(controller, lambda dialog: dialog.limited_radio.setChecked(True))

    assert len(controller.overlay._rows) == 4
    assert controller.overlay._more_count == 5


def test_opacity_changes_widget_background_and_open_panel(make_controller):
    controller = make_controller()
    controller.shell.show_list(pinned=True)

    in_settings(controller, lambda dialog: dialog.opacity_slider.setValue(50))

    assert controller.overlay._background.alpha() == 128
    assert controller.shell.panel._opacity == 0.5
    assert storage.load().data.settings.opacity == 0.5


def test_opacity_preview_does_not_save(make_controller):
    controller = make_controller()

    controller.set_opacity(0.45, save=False)

    assert controller.overlay._background.alpha() == round(0.45 * 255)
    assert not storage.data_path().exists()


def test_checkboxes_apply_and_save(make_controller):
    controller = make_controller()

    def act(dialog) -> None:
        dialog.always_on_top_check.setChecked(False)
        dialog.dday_minutes_check.setChecked(True)
        dialog.hide_on_fullscreen_check.setChecked(False)

    in_settings(controller, act)

    saved = storage.load().data.settings
    assert (saved.always_on_top, saved.dday_show_minutes, saved.hide_on_fullscreen) == (
        False,
        True,
        False,
    )
    assert not controller.overlay.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not controller.fullscreen_timer.isActive()
    assert controller.always_on_top_action.isChecked() is False
    assert controller.dday_minutes_action.isChecked() is True


def test_display_mode_switch_from_settings(make_controller):
    controller = make_controller()

    in_settings(controller, lambda dialog: dialog.edge_radio.setChecked(True))

    assert isinstance(controller.overlay, EdgeWidget)
    assert storage.load().data.settings.display_mode is DisplayMode.EDGE


def test_notify_offsets_are_saved(make_controller):
    controller = make_controller()

    def act(dialog) -> None:
        dialog.notify_checks[3].setChecked(True)
        dialog.notify_checks[1].setChecked(True)

    in_settings(controller, act)

    assert storage.load().data.settings.default_notify_offsets_hours == [3, 1]


def test_autostart_from_settings_uses_registry(make_controller):
    controller = make_controller()

    in_settings(controller, lambda dialog: dialog.autostart_check.setChecked(True))

    assert winapi.is_autostart_enabled() is True


def test_autostart_failure_puts_checkbox_back(make_controller, monkeypatch):
    controller = make_controller()
    monkeypatch.setattr(controller.tray, "showMessage", lambda *_args: None)

    def fail(_enabled):
        raise PermissionError("거부")

    monkeypatch.setattr(winapi, "set_autostart", fail)
    seen = []

    def act(dialog) -> None:
        dialog.autostart_check.setChecked(True)
        seen.append(dialog.autostart_check.isChecked())

    in_settings(controller, act)

    assert seen == [False]


def test_reset_position_from_settings(make_controller):
    area = QApplication.primaryScreen().availableGeometry()
    controller = make_controller(position={"x": area.left() + 30, "y": area.top() + 30})

    in_settings(controller, lambda dialog: dialog.reset_position_button.click())

    assert controller.overlay.frameGeometry().right() == area.right() - 16
    assert storage.load().data.settings.position is None


def test_settings_do_not_open_twice(make_controller):
    controller = make_controller()
    nested = []

    def act(dialog) -> None:
        controller.open_settings()
        nested.append(controller._settings_dialog is dialog)

    in_settings(controller, act)

    assert nested == [True]


def test_edge_widget_follows_opacity(make_controller):
    controller = make_controller(display_mode=DisplayMode.EDGE)

    controller.set_opacity(0.5)

    assert controller.overlay._background.alpha() == 128


def test_dialog_fits_a_small_laptop_screen(make_dialog):
    """1080p에 150% 배율이면 높이는 720이고, 작업 표시줄과 제목 표시줄을 빼면 약 640이 남는다."""
    size = make_dialog().sizeHint()

    assert size.height() <= 640
    assert size.width() <= 900


def test_dialog_uses_the_same_font_as_the_panels(make_dialog):
    dialog = make_dialog()

    for widget in (dialog.always_on_top_check, dialog.export_button, dialog.max_visible_spin):
        assert widget.font().family() == theme.FONT_FAMILY
        assert widget.font().pixelSize() == FONT_SIZE


def test_notify_hour_is_shown_and_saved(make_dialog, make_controller):
    assert make_dialog(Settings(notify_hour=20)).notify_hour_spin.value() == 20

    controller = make_controller()
    QTimer.singleShot(0, lambda: controller._settings_dialog.notify_hour_spin.setValue(7))
    QTimer.singleShot(50, lambda: controller._settings_dialog.accept())
    controller.open_settings()

    assert storage.load().data.settings.notify_hour == 7


# --- 미리보기


def test_preview_follows_count_and_keeps_more_count(make_dialog):
    dialog = make_dialog(Settings(max_visible=3))
    total = len(theme.PREVIEW_PROJECTS)
    assert (len(dialog.preview.widget._rows), dialog.preview.widget._more_count) == (3, total - 3)

    dialog.max_visible_spin.setValue(10)  # 최대로 올려도 "외 N개"가 남아야 차이가 보인다.
    assert (len(dialog.preview.widget._rows), dialog.preview.widget._more_count) == (10, total - 10)
    assert total > 10

    dialog.show_all_radio.setChecked(True)
    assert (len(dialog.preview.widget._rows), dialog.preview.widget._more_count) == (total, 0)


def test_preview_changes_while_dragging_opacity(make_dialog):
    dialog = make_dialog(Settings(opacity=1.0))
    before = dialog.preview.grab().toImage()

    dialog.opacity_slider.setSliderDown(True)
    dialog.opacity_slider.setValue(50)

    assert dialog.preview.widget._background.alpha() == 128
    assert dialog.preview.grab().toImage() != before


def test_preview_follows_mode_theme_and_minutes(make_dialog):
    dialog = make_dialog(Settings(opacity=0.4))

    dialog.edge_radio.setChecked(True)
    assert isinstance(dialog.preview.widget, EdgeWidget)
    assert dialog.preview.widget.is_peeking()
    dialog.floating_radio.setChecked(True)
    assert not isinstance(dialog.preview.widget, EdgeWidget)

    label = dialog.preview.widget._rows[0].label
    dialog.dday_minutes_check.setChecked(True)
    assert dialog.preview.widget._rows[0].label != label

    dialog.theme_buttons[Theme.LIGHT].setChecked(True)  # 밝은 테마는 최소 85%
    assert dialog.preview.widget._background.alpha() == round(0.85 * 255)


def test_preview_draws_the_widget_over_the_desktop(make_dialog):
    preview = make_dialog(Settings(opacity=1.0)).preview
    preview.resize(preview.sizeHint())
    image = preview.grab().toImage()

    ratio = image.devicePixelRatio()
    # 위젯 첫 행의 빈 곳. 위젯을 그리지 않으면 바탕화면 색이 보인다.
    inside = image.pixelColor(round((preview.width() / 2) * ratio), round(22 * ratio))
    assert inside.name().upper() != theme.PREVIEW_DESKTOP


def test_preview_does_not_touch_app_settings_or_survive_the_dialog(qapp, make_dialog):
    settings = Settings(max_visible=3)
    dialog = make_dialog(settings)
    hidden = list(dialog.preview._widgets.values())
    gone = []
    for widget in hidden:
        widget.destroyed.connect(lambda: gone.append(True))

    dialog.max_visible_spin.setValue(8)
    dialog.show()
    assert settings.max_visible == 3
    assert not any(widget.isVisible() for widget in hidden)

    dialog.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert len(gone) == 2
