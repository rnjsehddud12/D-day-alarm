"""밝은 테마와 어두운 테마: 저장, 바로 바꾸기, 불투명도 제한, 글자 대비."""

import json

import pytest

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.logic import Urgency, effective_opacity
from dday_alarm.models import AppData, DisplayMode, Milestone, Project, Settings, Theme, now_local
from dday_alarm.ui import theme
from dday_alarm.ui.settings_dialog import SettingsDialog
from dday_alarm.ui.shell import Mode
from dday_alarm.ui.style import parse_color, qcolor, solid
from dday_alarm.ui.tokens import THEMES


@pytest.fixture
def make_controller(qapp):
    created = []

    def make(**settings) -> AppController:
        project = Project(
            name="가", color="#4F7CFF", milestones=[Milestone(title="나", due=now_local())]
        )
        controller = AppController(AppData(settings=Settings(**settings), projects=[project]))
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


def write_settings(**settings) -> None:
    path = storage.data_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 4, "settings": settings}), encoding="utf-8")


def test_v4_file_starts_dark_and_keeps_other_settings():
    write_settings(max_visible=5, opacity=0.5)

    settings = storage.load().data.settings

    assert settings.theme is Theme.DARK
    assert (settings.max_visible, settings.opacity) == (5, 0.5)


def test_theme_survives_save_and_load():
    storage.save(AppData(settings=Settings(theme=Theme.LIGHT)))

    assert storage.load().data.settings.theme is Theme.LIGHT


@pytest.mark.parametrize(
    ("selected", "opacity", "expected"),
    [
        (Theme.DARK, 0.4, 0.4),
        (Theme.LIGHT, 0.4, 0.85),
        (Theme.LIGHT, 0.85, 0.85),
        (Theme.LIGHT, 1.0, 1.0),
    ],
)
def test_only_light_theme_limits_opacity(selected, opacity, expected):
    assert effective_opacity(Settings(theme=selected, opacity=opacity)) == expected


def test_both_themes_have_the_same_tokens_and_all_are_colors():
    assert THEMES[Theme.DARK].keys() == THEMES[Theme.LIGHT].keys()
    for tokens in THEMES.values():
        for name, value in tokens.items():
            assert name == "fill_opacity" or parse_color(value).isValid(), name


def test_every_urgency_has_a_token():
    assert set(theme.URGENCY_TOKENS) == set(Urgency)


def luminance(color) -> float:
    def linear(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(value) for value in color.getRgbF()[:3])
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second) -> float:
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("selected", list(Theme))
@pytest.mark.parametrize("surface", ["list", "side"])
def test_small_text_is_readable(selected, surface):
    theme.set_theme(selected)

    texts = ["text", "sub", "faint", "accent_text", "alert", *theme.URGENCY_TOKENS.values()]
    for token in texts:
        assert contrast(qcolor(token), qcolor(surface)) >= 4.5, token


@pytest.mark.parametrize("selected", list(Theme))
@pytest.mark.parametrize("background", ["b_today_bg", "b_over_bg"])
def test_badge_text_is_readable(selected, background):
    theme.set_theme(selected)

    assert contrast(qcolor("b_fg"), solid(background)) >= 4.5


def test_changing_theme_repaints_everything_without_restart_and_saves(qapp, make_controller):
    controller = make_controller(opacity=0.5)
    controller.shell.show_list(pinned=True)
    before = controller.shell.panel.content()

    controller.set_theme(Theme.LIGHT)

    assert theme.active_theme() is Theme.LIGHT
    assert controller.shell.mode is Mode.LIST
    assert controller.shell.panel.content() is not before
    assert controller.overlay._background.name() == "#ffffff"
    assert controller.overlay._background.alpha() == round(0.85 * 255)
    assert qapp.palette().window().color().name() == "#ffffff"
    saved = storage.load().data.settings
    assert (saved.theme, saved.opacity) == (Theme.LIGHT, 0.5)

    controller.set_theme(Theme.DARK)

    assert controller.overlay._background.alpha() == 128


@pytest.mark.parametrize("mode", list(DisplayMode))
def test_app_starts_in_saved_theme(make_controller, mode):
    controller = make_controller(theme=Theme.LIGHT, display_mode=mode)

    assert controller.overlay._background.name() == "#ffffff"


def test_imported_theme_is_applied_while_detail_is_open(make_controller):
    controller = make_controller()
    controller.open_detail(controller._data.projects[0].id)

    controller._replace_data(AppData(settings=Settings(theme=Theme.LIGHT)))

    assert theme.active_theme() is Theme.LIGHT
    assert controller.shell.mode is Mode.COLLAPSED


def test_settings_opacity_range_follows_theme_and_restores_value(qtbot):
    dialog = SettingsDialog(Settings(opacity=0.6), False)
    qtbot.addWidget(dialog)
    changes = []
    dialog.opacity_changed.connect(lambda *args: changes.append(args))
    assert dialog.theme_buttons[Theme.DARK].isChecked()

    with qtbot.waitSignal(dialog.theme_changed) as signal:
        dialog.theme_buttons[Theme.LIGHT].click()

    assert signal.args == [Theme.LIGHT]
    assert (dialog.opacity_slider.minimum(), dialog.opacity_slider.value()) == (85, 85)
    assert dialog.opacity_label.text() == "85%"

    dialog.theme_buttons[Theme.DARK].click()

    assert (dialog.opacity_slider.minimum(), dialog.opacity_slider.value()) == (40, 60)
    assert changes == []  # 범위 때문에 바뀐 값은 사용자가 고른 값이 아니다.
