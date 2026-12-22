"""설정 창. 바꾸는 즉시 적용하고 저장한다. 열 때 만들고 닫으면 없앤다."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.models import DisplayMode, Settings
from dday_alarm.storage import BACKUP_KEEP
from dday_alarm.ui import theme
from dday_alarm.ui.overlay import SCROLL_ROWS

DIALOG_WIDTH = 440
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
    edge_mode_changed = Signal(bool)
    max_visible_changed = Signal(int)
    show_all_changed = Signal(bool)
    opacity_changed = Signal(float, bool)  # 값, 저장할지 (끄는 중에는 미리보기만)
    always_on_top_changed = Signal(bool)
    dday_minutes_changed = Signal(bool)
    hide_on_fullscreen_changed = Signal(bool)
    notify_offsets_changed = Signal(list)
    autostart_changed = Signal(bool)
    reset_position_clicked = Signal()
    export_clicked = Signal()
    import_clicked = Signal()

    def __init__(self, settings: Settings, autostart: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_SETTINGS)
        self.setMinimumWidth(DIALOG_WIDTH)

        self.floating_radio = QRadioButton(theme.TEXT_MODE_FLOATING)
        self.edge_radio = QRadioButton(theme.TEXT_EDGE_MODE)
        mode_group = QButtonGroup(self)
        mode_group.addButton(self.floating_radio)
        mode_group.addButton(self.edge_radio)
        edge = settings.display_mode is DisplayMode.EDGE
        (self.edge_radio if edge else self.floating_radio).setChecked(True)
        self.edge_radio.toggled.connect(self.edge_mode_changed)
        mode_row = QVBoxLayout()
        mode_row.addWidget(self.floating_radio)
        mode_row.addWidget(self.edge_radio)

        self.max_visible_spin = QSpinBox()
        self.max_visible_spin.setRange(*MAX_VISIBLE_RANGE)
        self.max_visible_spin.setValue(
            min(max(settings.max_visible, MAX_VISIBLE_RANGE[0]), MAX_VISIBLE_RANGE[1])
        )
        self.max_visible_spin.setSuffix(theme.TEXT_COUNT_SUFFIX)
        self.max_visible_spin.valueChanged.connect(self.max_visible_changed)
        self.limited_radio = QRadioButton(theme.TEXT_SHOW_LIMITED)
        self.show_all_radio = QRadioButton(theme.TEXT_SHOW_ALL.format(rows=SCROLL_ROWS))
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
        count_rows.addLayout(limited_row)
        count_rows.addWidget(self.show_all_radio)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(*OPACITY_RANGE)
        self.opacity_slider.setSingleStep(OPACITY_STEP)
        self.opacity_slider.setPageStep(OPACITY_STEP * 2)
        self.opacity_slider.setValue(round(settings.opacity * 100))
        self.opacity_label = QLabel()
        self.opacity_label.setMinimumWidth(40)
        self._show_opacity(self.opacity_slider.value())
        self.opacity_slider.valueChanged.connect(self._on_opacity_moved)
        self.opacity_slider.sliderReleased.connect(self._on_opacity_released)
        opacity_row = QHBoxLayout()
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
        for value in hours:
            check = QCheckBox(notify_label(value))
            check.setChecked(value in settings.default_notify_offsets_hours)
            check.toggled.connect(self._on_notify_toggled)
            self.notify_checks[value] = check
            notify_row.addWidget(check)
        notify_row.addStretch(1)

        self.autostart_check = self._check(theme.TEXT_AUTOSTART, autostart, self.autostart_changed)
        self.reset_position_button = QPushButton(theme.TEXT_RESET_POSITION, autoDefault=False)
        self.reset_position_button.clicked.connect(self.reset_position_clicked)
        reset_row = QHBoxLayout()
        reset_row.addWidget(self.reset_position_button)
        reset_row.addStretch(1)

        self.export_button = QPushButton(theme.TEXT_EXPORT, autoDefault=False)
        self.export_button.clicked.connect(self.export_clicked)
        self.import_button = QPushButton(theme.TEXT_IMPORT, autoDefault=False)
        self.import_button.clicked.connect(self.import_clicked)
        data_buttons = QHBoxLayout()
        data_buttons.addWidget(self.export_button)
        data_buttons.addWidget(self.import_button)
        data_buttons.addStretch(1)
        data_rows = QVBoxLayout()
        data_rows.addLayout(data_buttons)
        data_rows.addWidget(QLabel(theme.TEXT_BACKUP_HINT.format(count=BACKUP_KEEP)))

        form = QFormLayout()
        form.addRow(theme.TEXT_DISPLAY_MODE, mode_row)
        form.addRow(theme.TEXT_MAX_VISIBLE, count_rows)
        form.addRow(theme.TEXT_OPACITY, opacity_row)
        form.addRow("", self.always_on_top_check)
        form.addRow("", self.dday_minutes_check)
        form.addRow("", self.hide_on_fullscreen_check)
        form.addRow(theme.TEXT_NOTIFY, notify_row)
        form.addRow("", self.autostart_check)
        form.addRow(theme.TEXT_POSITION, reset_row)
        form.addRow(theme.TEXT_DATA, data_rows)

        self.close_button = QPushButton(theme.TEXT_CLOSE_WINDOW, default=True)
        self.close_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(QLabel(theme.TEXT_SETTINGS_SAVED_HINT))
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)

    @staticmethod
    def _check(text: str, checked: bool, signal) -> QCheckBox:
        check = QCheckBox(text)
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
