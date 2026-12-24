"""보관함: 완료하거나 보관한 프로젝트를 복원하거나 영구 삭제한다. 열 때 만들고 닫으면 없앤다."""

from PySide6.QtCore import Signal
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

from dday_alarm.ui import theme
from dday_alarm.ui.dday import make_font
from dday_alarm.ui.style import dialog_stylesheet
from dday_alarm.ui.views import StoredRowView

DIALOG_WIDTH = 480
DIALOG_MIN_HEIGHT = 320
DOT_SIZE = 10


class ArchiveDialog(QDialog):
    restore_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, rows: tuple[StoredRowView, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_ARCHIVE_TITLE)
        self.setMinimumSize(DIALOG_WIDTH, DIALOG_MIN_HEIGHT)
        self.setStyleSheet(dialog_stylesheet())
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._rows_layout)
        outer.addStretch(1)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)

        self.close_button = QPushButton(theme.TEXT_CLOSE_WINDOW)
        self.close_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)
        self.set_rows(rows)

    def set_rows(self, rows: tuple[StoredRowView, ...]) -> None:
        """복원하거나 지운 뒤 창을 닫지 않고 목록만 바꾼다."""
        self.rows = rows
        while self._rows_layout.count():
            self._rows_layout.takeAt(0).widget().deleteLater()
        self.row_widgets: list[QWidget] = []
        if not rows:
            empty = QLabel(theme.TEXT_ARCHIVE_EMPTY)
            empty.setProperty("tone", "hint")
            empty.setContentsMargins(12, 12, 12, 12)
            self._rows_layout.addWidget(empty)
            return
        for row in rows:
            widget = self._make_row(row)
            self.row_widgets.append(widget)
            self._rows_layout.addWidget(widget)

    def _make_row(self, row: StoredRowView) -> QWidget:
        dot = QFrame()
        dot.setFixedSize(DOT_SIZE, DOT_SIZE)
        dot.setStyleSheet(f"background: {row.color}; border-radius: {DOT_SIZE // 2}px")
        name = QLabel(row.name)
        name.setFont(make_font(13, True))
        detail = QLabel(f"{row.status_text}  ·  {row.detail}")
        detail.setFont(make_font(11))
        detail.setProperty("tone", "hint")
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(name)
        text.addWidget(detail)

        restore = QPushButton(theme.TEXT_RESTORE)
        restore.setAccessibleName(f"{row.name} {theme.TEXT_RESTORE}")
        restore.clicked.connect(lambda: self.restore_requested.emit(row.project_id))
        delete = QPushButton(theme.TEXT_DELETE_FOREVER)
        delete.setAccessibleName(f"{row.name} {theme.TEXT_DELETE_FOREVER}")
        delete.setProperty("tone", "danger")
        delete.clicked.connect(lambda: self.delete_requested.emit(row.project_id))

        widget = QWidget()
        widget.restore_button = restore
        widget.delete_button = delete
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(dot)
        layout.addLayout(text, 1)
        layout.addWidget(restore)
        layout.addWidget(delete)
        return widget
