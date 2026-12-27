"""백업 목록: 자동으로 남긴 백업을 골라 되돌린다. 열 때 만들고 닫으면 없앤다."""

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.storage import BACKUP_KEEP
from dday_alarm.ui import theme
from dday_alarm.ui.dday import make_font
from dday_alarm.ui.style import dialog_stylesheet
from dday_alarm.ui.views import BackupRowView

DIALOG_WIDTH = 440
DIALOG_HEIGHT = 420


class BackupDialog(QDialog):
    """고르면 닫히고 chosen에 경로가 남는다. 확인과 교체는 가져오기와 같은 길을 탄다."""

    def __init__(self, rows: tuple[BackupRowView, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.chosen: Path | None = None
        self.setWindowTitle(theme.TEXT_BACKUPS)
        self.setFont(make_font(13))
        self.setStyleSheet(dialog_stylesheet())
        self.resize(DIALOG_WIDTH, DIALOG_HEIGHT)

        hint = QLabel(theme.TEXT_BACKUP_HINT.format(count=BACKUP_KEEP))
        hint.setProperty("tone", "hint")
        container = QWidget()
        items = QVBoxLayout(container)
        items.setContentsMargins(0, 0, 0, 0)
        items.setSpacing(0)
        self.restore_buttons: list[QPushButton] = []
        for row in rows:
            items.addWidget(self._make_row(row))
        if not rows:
            empty = QLabel(theme.TEXT_BACKUPS_EMPTY)
            empty.setProperty("tone", "hint")
            items.addWidget(empty)
        items.addStretch(1)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)

        self.close_button = QPushButton(theme.TEXT_CLOSE_WINDOW, default=True)
        self.close_button.setProperty("tone", "plain")
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(hint)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)

    def _make_row(self, row: BackupRowView) -> QWidget:
        detail = QLabel(row.detail)
        detail.setFont(make_font(11))
        detail.setProperty("tone", "hint")
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(QLabel(row.title))
        text.addWidget(detail)
        button = QPushButton(theme.TEXT_ROLL_BACK, autoDefault=False)
        button.setProperty("tone", "plain")
        button.setAccessibleName(f"{row.title} {theme.TEXT_ROLL_BACK}")
        button.clicked.connect(lambda: self._choose(row.path))
        self.restore_buttons.append(button)
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 7, 8, 7)
        layout.addLayout(text, 1)
        layout.addWidget(button)
        return widget

    def _choose(self, path: Path) -> None:
        self.chosen = path
        self.accept()
