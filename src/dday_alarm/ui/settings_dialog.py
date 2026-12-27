"""설정 창. 바꾸는 즉시 적용하고 저장한다. 열 때 만들고 닫으면 없앤다."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.logic import min_opacity
from dday_alarm.models import DisplayMode, Settings, Theme
from dday_alarm.storage import BACKUP_KEEP
from dday_alarm.ui import theme
from dday_alarm.ui.dday import make_font
from dday_alarm.ui.overlay import SCROLL_ROWS
from dday_alarm.ui.settings_preview import PREVIEW_WIDTH, SettingsPreview
from dday_alarm.ui.style import dialog_stylesheet
from dday_alarm.ui.widgets import CheckBox, RadioButton

DIALOG_WIDTH = 460
FONT_SIZE = 13
CAPTION_WIDTH = 104
ROW_SPACING = 10
GROUP_SPACING = 13
MAX_VISIBLE_RANGE = (1, 10)
OPACITY_RANGE = (40, 100)  # 퍼센트. 너무 투명하면 글자를 읽을 수 없다.
OPACITY_STEP = 5
# 알림 시점 선택지 (시간, 이름)
NOTIFY_CHOICES: list[tuple[int, str]] = [
    (72, "3일 전"),
    (24, "1일 전"),
    (3, "3시간 전"),
    (1, "1시간 전"),
]


def notify_label(hours: int) -> str:
    for choice, label in NOTIFY_CHOICES:
        if choice == hours:
            return label
    return f"{hours}시간 전"


class SettingsDialog(QDialog):
    theme_changed = Signal(Theme)
    edge_mode_changed = Signal(bool)
    max_visible_changed = Signal(int)
    show_all_changed = Signal(bool)
    opacity_changed = Signal(float, bool)  # 값, 저장할지 (끄는 중에는 미리보기만)
    always_on_top_changed = Signal(bool)
    dday_minutes_changed = Signal(bool)
    hide_on_fullscreen_changed = Signal(bool)
    notify_offsets_changed = Signal(list)
    notify_hour_changed = Signal(int)
    autostart_changed = Signal(bool)
    reset_position_clicked = Signal()
    export_clicked = Signal()
    import_clicked = Signal()
    backups_clicked = Signal()

    def __init__(self, settings: Settings, autostart: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_SETTINGS)
        self.setMinimumWidth(DIALOG_WIDTH + PREVIEW_WIDTH)
        self.setFont(make_font(FONT_SIZE))
        self.setStyleSheet(dialog_stylesheet())
        self._opacity = settings.opacity  # 테마 때문에 제한하기 전의 값
        theme_row = self._build_theme_row(settings.theme)

        self.floating_radio = RadioButton(theme.TEXT_MODE_FLOATING)
        self.edge_radio = RadioButton(theme.TEXT_EDGE_MODE)
        mode_group = QButtonGroup(self)
        mode_group.addButton(self.floating_radio)
        mode_group.addButton(self.edge_radio)
        edge = settings.display_mode is DisplayMode.EDGE
        (self.edge_radio if edge else self.floating_radio).setChecked(True)
        self.edge_radio.toggled.connect(self.edge_mode_changed)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(20)
        mode_row.addWidget(self.floating_radio)
        mode_row.addWidget(self.edge_radio)
        mode_row.addStretch(1)

        self.max_visible_spin = QSpinBox()
        self.max_visible_spin.setRange(*MAX_VISIBLE_RANGE)
        self.max_visible_spin.setValue(
            min(max(settings.max_visible, MAX_VISIBLE_RANGE[0]), MAX_VISIBLE_RANGE[1])
        )
        self.max_visible_spin.setSuffix(theme.TEXT_COUNT_SUFFIX)
        self.max_visible_spin.valueChanged.connect(self.max_visible_changed)
        self.limited_radio = RadioButton(theme.TEXT_SHOW_LIMITED)
        self.show_all_radio = RadioButton(theme.TEXT_SHOW_ALL.format(rows=SCROLL_ROWS))
        count_group = QButtonGroup(self)
        count_group.addButton(self.limited_radio)
        count_group.addButton(self.show_all_radio)
        show_all = settings.show_all_projects
        (self.show_all_radio if show_all else self.limited_radio).setChecked(True)
        self.max_visible_spin.setEnabled(not show_all)
        self.show_all_radio.toggled.connect(self._on_show_all_toggled)
        limited_row = QHBoxLayout()
        limited_row.addWidget(self.limited_radio)
        limited_row.addWidget(self.max_visible_spin)
        limited_row.addWidget(QLabel(theme.TEXT_SHOW_LIMITED_TAIL))
        limited_row.addStretch(1)
        count_rows = QVBoxLayout()
        count_rows.setSpacing(8)
        count_rows.addLayout(limited_row)
        count_rows.addWidget(self.show_all_radio)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setSingleStep(OPACITY_STEP)
        self.opacity_slider.setPageStep(OPACITY_STEP * 2)
        self.opacity_label = QLabel()
        self.opacity_label.setMinimumWidth(40)
        self._sync_opacity_range(settings.theme)
        self.opacity_slider.valueChanged.connect(self._on_opacity_moved)
        self.opacity_slider.sliderReleased.connect(self._on_opacity_released)
        opacity_row = QHBoxLayout()
        opacity_row.setSpacing(10)
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_label)

        self.always_on_top_check = self._check(
            theme.TEXT_ALWAYS_ON_TOP, settings.always_on_top, self.always_on_top_changed
        )
        self.dday_minutes_check = self._check(
            theme.TEXT_DDAY_SHOW_MINUTES, settings.dday_show_minutes, self.dday_minutes_changed
        )
        self.hide_on_fullscreen_check = self._check(
            theme.TEXT_HIDE_ON_FULLSCREEN,
            settings.hide_on_fullscreen,
            self.hide_on_fullscreen_changed,
        )

        # 직접 고친 파일의 시점도 선택지에 넣어서 저장할 때 사라지지 않게 한다.
        hours = sorted(
            {*[choice for choice, _ in NOTIFY_CHOICES], *settings.default_notify_offsets_hours},
            reverse=True,
        )
        self.notify_checks: dict[int, QCheckBox] = {}
        notify_row = QHBoxLayout()
        notify_row.setSpacing(16)
        for value in hours:
            check = CheckBox(notify_label(value))
            check.setChecked(value in settings.default_notify_offsets_hours)
            check.toggled.connect(self._on_notify_toggled)
            self.notify_checks[value] = check
            notify_row.addWidget(check)
        notify_row.addStretch(1)

        self.notify_hour_spin = QSpinBox()
        self.notify_hour_spin.setRange(0, 23)
        self.notify_hour_spin.setValue(settings.notify_hour)
        self.notify_hour_spin.setSuffix(theme.TEXT_NOTIFY_HOUR_SUFFIX)
        self.notify_hour_spin.setAccessibleName(theme.TEXT_NOTIFY_HOUR)
        self.notify_hour_spin.setToolTip(theme.TEXT_NOTIFY_HOUR_HINT)
        self.notify_hour_spin.valueChanged.connect(self.notify_hour_changed)
        hour_row = QHBoxLayout()
        hour_row.setSpacing(8)
        hour_row.addWidget(QLabel(theme.TEXT_NOTIFY_HOUR))
        hour_row.addWidget(self.notify_hour_spin)
        hour_row.addWidget(QLabel(theme.TEXT_NOTIFY_HOUR_TAIL))
        hour_row.addStretch(1)

        self.autostart_check = self._check(theme.TEXT_AUTOSTART, autostart, self.autostart_changed)
        self.reset_position_button = QPushButton(theme.TEXT_RESET_POSITION, autoDefault=False)
        self.reset_position_button.clicked.connect(self.reset_position_clicked)
        self.reset_position_button.setProperty("tone", "plain")
        reset_row = QHBoxLayout()
        reset_row.addWidget(self.reset_position_button)
        reset_row.addStretch(1)

        self.export_button = QPushButton(theme.TEXT_EXPORT, autoDefault=False)
        self.export_button.clicked.connect(self.export_clicked)
        self.import_button = QPushButton(theme.TEXT_IMPORT, autoDefault=False)
        self.import_button.clicked.connect(self.import_clicked)
        self.export_button.setProperty("tone", "plain")
        self.import_button.setProperty("tone", "plain")
        data_buttons = QHBoxLayout()
        data_buttons.setSpacing(8)
        data_buttons.addWidget(self.export_button)
        data_buttons.addWidget(self.import_button)
        self.backups_button = QPushButton(theme.TEXT_BACKUPS, autoDefault=False)
        self.backups_button.setProperty("tone", "plain")
        self.backups_button.setToolTip(theme.TEXT_BACKUP_HINT.format(count=BACKUP_KEEP))
        self.backups_button.clicked.connect(self.backups_clicked)
        data_buttons.addWidget(self.backups_button)
        data_buttons.addStretch(1)

        content = QVBoxLayout()
        content.setContentsMargins(20, 18, 20, 20)
        content.setSpacing(GROUP_SPACING)
        look = self._add_group(content, theme.TEXT_GROUP_LOOK)
        look.addRow(self._caption(theme.TEXT_THEME, theme_row.sizeHint().height()), theme_row)
        look.addRow(self._caption(theme.TEXT_DISPLAY_MODE), mode_row)
        look.addRow(
            self._caption(theme.TEXT_MAX_VISIBLE, limited_row.sizeHint().height()), count_rows
        )
        look.addRow(self._caption(theme.TEXT_OPACITY), opacity_row)
        look.addRow(self._caption(theme.TEXT_POSITION, reset_row.sizeHint().height()), reset_row)
        behavior = self._add_group(content, theme.TEXT_GROUP_BEHAVIOR)
        checks = QGridLayout()
        checks.setVerticalSpacing(ROW_SPACING)
        checks.addWidget(self.always_on_top_check, 0, 0)
        checks.addWidget(self.hide_on_fullscreen_check, 0, 1)
        checks.addWidget(self.autostart_check, 1, 0)
        checks.addWidget(self.dday_minutes_check, 1, 1)
        behavior.addRow(checks)
        notify = self._add_group(content, theme.TEXT_NOTIFY)
        notify.addRow(notify_row)
        notify.addRow(hour_row)
        self._add_group(content, theme.TEXT_DATA).addRow(data_buttons)

        self.close_button = QPushButton(theme.TEXT_CLOSE_WINDOW, default=True)
        self.close_button.setProperty("tone", "plain")
        self.close_button.clicked.connect(self.accept)
        footer = QFrame()
        footer.setObjectName("footer")
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(20, 10, 14, 10)
        saved_hint = QLabel(theme.TEXT_SETTINGS_SAVED_HINT)
        saved_hint.setProperty("tone", "hint")
        buttons.addWidget(saved_hint)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        self.preview = SettingsPreview(settings)
        self._connect_preview()
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addLayout(content, 1)
        body.addWidget(self.preview)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(body)
        layout.addWidget(footer)

    def _connect_preview(self) -> None:
        """화면 설정이 바뀌면 미리보기도 바꾼다. 실제 위젯에는 앱이 같은 신호를 받아 적용한다."""
        apply = self.preview.apply
        self.edge_mode_changed.connect(
            lambda edge: apply(display_mode=DisplayMode.EDGE if edge else DisplayMode.FLOATING)
        )
        self.max_visible_changed.connect(lambda count: apply(max_visible=count))
        self.show_all_changed.connect(lambda show_all: apply(show_all_projects=show_all))
        self.opacity_changed.connect(lambda opacity, _save: apply(opacity=opacity))
        self.dday_minutes_changed.connect(lambda shown: apply(dday_show_minutes=shown))

    @staticmethod
    def _add_group(content: QVBoxLayout, title: str) -> QFormLayout:
        """굵은 제목이 달린 묶음. 첫 묶음이 아니면 위에 선을 긋는다."""
        if content.count():
            rule = QFrame()
            rule.setObjectName("rule")
            rule.setFixedHeight(1)
            content.addWidget(rule)
        heading = QLabel(title)
        heading.setProperty("tone", "heading")
        form = QFormLayout()
        form.setVerticalSpacing(ROW_SPACING)
        form.setHorizontalSpacing(16)
        group = QVBoxLayout()
        group.setSpacing(ROW_SPACING)
        group.addWidget(heading)
        group.addLayout(form)
        content.addLayout(group)
        return form

    @staticmethod
    def _caption(text: str, height: int = 0) -> QLabel:
        """왼쪽 이름. height를 주면 오른쪽 첫 줄의 가운데에 맞춘다."""
        label = QLabel(text)
        label.setProperty("tone", "caption")
        label.setMinimumWidth(CAPTION_WIDTH)
        if height:
            label.setFixedHeight(height)
        return label

    def _build_theme_row(self, selected: Theme) -> QHBoxLayout:
        segments = QFrame()
        segments.setObjectName("segments")
        inside = QHBoxLayout(segments)
        inside.setContentsMargins(2, 2, 2, 2)
        inside.setSpacing(2)
        group = QButtonGroup(self)
        self.theme_buttons: dict[Theme, QPushButton] = {}
        for choice, name in theme.THEME_NAMES.items():
            button = QPushButton(name, checkable=True, autoDefault=False)
            button.setChecked(choice is selected)
            button.setAccessibleName(f"{theme.TEXT_THEME}: {name}")
            button.toggled.connect(
                lambda checked, chosen=choice: self._on_theme_chosen(chosen) if checked else None
            )
            group.addButton(button)
            inside.addWidget(button)
            self.theme_buttons[choice] = button
        row = QHBoxLayout()
        row.addWidget(segments)
        row.addStretch(1)
        return row

    def _on_theme_chosen(self, chosen: Theme) -> None:
        self._sync_opacity_range(chosen)
        self.theme_changed.emit(chosen)
        self.preview.apply(theme=chosen)  # 앱이 색을 바꾼 뒤에 다시 그린다.

    def _sync_opacity_range(self, chosen: Theme) -> None:
        """테마마다 고를 수 있는 불투명도가 다르다. 범위 때문에 바뀐 값은 저장하지 않는다."""
        low, high = OPACITY_RANGE
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setRange(max(low, round(min_opacity(chosen) * 100)), high)
        self.opacity_slider.setValue(round(self._opacity * 100))
        self.opacity_slider.blockSignals(False)
        self._show_opacity(self.opacity_slider.value())

    @staticmethod
    def _check(text: str, checked: bool, signal) -> QCheckBox:
        check = CheckBox(text)
        check.setChecked(checked)
        check.toggled.connect(signal)
        return check

    def _on_show_all_toggled(self, show_all: bool) -> None:
        self.max_visible_spin.setEnabled(not show_all)
        self.show_all_changed.emit(show_all)

    def _show_opacity(self, percent: int) -> None:
        self.opacity_label.setText(f"{percent}%")

    def _on_opacity_moved(self, percent: int) -> None:
        self._show_opacity(percent)
        self._opacity = percent / 100
        # 끄는 동안에는 미리보기만 하고, 놓았을 때 한 번 저장한다. 키보드로 바꾸면 바로 저장한다.
        self.opacity_changed.emit(percent / 100, not self.opacity_slider.isSliderDown())

    def _on_opacity_released(self) -> None:
        self.opacity_changed.emit(self.opacity_slider.value() / 100, True)

    def _on_notify_toggled(self) -> None:
        selected = [value for value, check in self.notify_checks.items() if check.isChecked()]
        self.notify_offsets_changed.emit(sorted(selected, reverse=True))

    def sync_autostart(self, enabled: bool) -> None:
        """레지스트리를 바꾸지 못했을 때 실제 상태로 되돌린다."""
        self.autostart_check.blockSignals(True)
        self.autostart_check.setChecked(enabled)
        self.autostart_check.blockSignals(False)
