"""지원 현황 보드 창. 열 때 만들고 닫으면 없앤다."""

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
from dday_alarm.ui.views import BoardColumnView
from dday_alarm.ui.widgets import ClickableFrame

COLUMN_WIDTH = 190
DIALOG_HEIGHT = 460
DOT_SIZE = 8


class BoardCard(ClickableFrame):
    def __init__(self, name: str, color: str, detail: str, active: bool) -> None:
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        if not active:
            # 끝난 지원은 열 상세 패널이 없으므로 클릭할 수 없어 보이게 한다.
            self.unsetCursor()
        dot = QFrame()
        dot.setFixedSize(DOT_SIZE, DOT_SIZE)
        dot.setStyleSheet(f"background: {color}; border-radius: {DOT_SIZE // 2}px")
        title = QLabel(name)
        title.setFont(make_font(13, True))
        title.setWordWrap(True)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(dot)
        top.addWidget(title, 1)
        sub = QLabel(detail)
        sub.setFont(make_font(11))
        sub.setWordWrap(True)
        sub.setProperty("tone", "hint")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)
        layout.addLayout(top)
        layout.addWidget(sub)


class BoardDialog(QDialog):
    project_clicked = Signal(str)

    def __init__(self, columns: tuple[BoardColumnView, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(theme.TEXT_BOARD)
        self.resize(COLUMN_WIDTH * len(columns) + 40, DIALOG_HEIGHT)
        self.setStyleSheet(dialog_stylesheet())
        self.cards: dict[str, BoardCard] = {}
        board = QHBoxLayout()
        for column in columns:
            board.addWidget(self._make_column(column), 1)

        empty = not any(column.cards for column in columns)
        self.close_button = QPushButton(theme.TEXT_CLOSE_WINDOW, default=True)
        self.close_button.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel(theme.TEXT_BOARD_EMPTY if empty else theme.TEXT_BOARD_HINT))
        bottom.addStretch(1)
        bottom.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addLayout(board, 1)
        layout.addLayout(bottom)

    def _make_column(self, column: BoardColumnView) -> QWidget:
        header = QLabel(f"{column.title}  {len(column.cards)}")
        header.setFont(make_font(13, True))
        cards = QWidget()
        card_layout = QVBoxLayout(cards)
        card_layout.setContentsMargins(0, 0, 0, 0)
        for card in column.cards:
            widget = BoardCard(card.name, card.color, card.detail, card.active)
            if card.active:
                widget.clicked.connect(lambda i=card.project_id: self.project_clicked.emit(i))
            self.cards[card.project_id] = widget
            card_layout.addWidget(widget)
        card_layout.addStretch(1)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(cards)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(header)
        layout.addWidget(scroll, 1)
        return container
