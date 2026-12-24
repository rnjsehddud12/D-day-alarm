"""프로젝트 상세 패널. 열 때 만들고 닫으면 없앤다."""

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from dday_alarm.board import JobResult
from dday_alarm.models import ProgressMode, ResourceType
from dday_alarm.ui import theme
from dday_alarm.ui.dday import make_font
from dday_alarm.ui.drop import dropped_items
from dday_alarm.ui.expanded_list import make_dot
from dday_alarm.ui.style import qcolor
from dday_alarm.ui.views import DetailView, MilestoneView, ResourceView
from dday_alarm.ui.widgets import (
    ICON_BACK,
    ICON_CLOSE,
    ICON_PIN,
    RESOURCE_ICONS,
    ClickableFrame,
    FitScrollArea,
    FlatButton,
    IconButton,
    ProgressBar,
    TextLabel,
    paint_icon,
)

MILESTONE_ROW_HEIGHT = 46
NODE_CENTER_X = 15
RESOURCE_ICON_LEFT = 8
MEMO_HEIGHT = 84


def _divider() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.color('line')}")
    return line


class MilestoneButton(QAbstractButton):
    """타임라인의 단계 한 줄. 클릭하면 완료를 켜고 끈다. 위아래 단계와 선으로 이어진다."""

    def __init__(self, view: MilestoneView, color: str, first: bool, last: bool) -> None:
        super().__init__()
        self.view = view
        self._color = QColor(color)
        self._first = first
        self._last = last
        self.setCheckable(True)
        self.setChecked(view.done)
        self.setAccessibleName(f"{view.title}, {view.subtitle}, {view.right}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(MILESTONE_ROW_HEIGHT)

    def sizeHint(self) -> QSize:
        return QSize(0, MILESTONE_ROW_HEIGHT)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor("item_hover"))
            painter.drawRoundedRect(self.rect(), 8, 8)
        self._paint_timeline(painter)
        self._paint_texts(painter)

    def _paint_timeline(self, painter: QPainter) -> None:
        center_y = self.height() / 2
        painter.setPen(QPen(qcolor("cal_today_ring"), 2))
        if not self._first:
            painter.drawLine(NODE_CENTER_X, 0, NODE_CENTER_X, int(center_y))
        if not self._last:
            painter.drawLine(NODE_CENTER_X, int(center_y), NODE_CENTER_X, self.height())
        radius = 7 if self.view.current else 5
        node = QRectF(NODE_CENTER_X - radius, center_y - radius, radius * 2, radius * 2)
        # 완료는 채우고, 현재 단계는 프로젝트 색 고리로 강조한다.
        ring = self._color if self.view.current or self.view.done else qcolor("check_hover")
        painter.setPen(QPen(ring, 2))
        painter.setBrush(self._color if self.view.done else qcolor("frame"))
        painter.drawEllipse(node)

    def _paint_texts(self, painter: QPainter) -> None:
        left = NODE_CENTER_X + 14
        painter.setFont(make_font(12, True, theme.dday_font_family(self.view.right)))
        right_width = painter.fontMetrics().horizontalAdvance(self.view.right)
        right_x = self.width() - right_width - 8
        painter.setPen(qcolor(theme.URGENCY_TOKENS[self.view.urgency]))
        painter.drawText(
            QRectF(right_x, 0, right_width, self.height()),
            Qt.AlignmentFlag.AlignVCenter,
            self.view.right,
        )
        available = right_x - left - 8
        painter.setFont(make_font(13, self.view.current))
        title = painter.fontMetrics().elidedText(
            self.view.title, Qt.TextElideMode.ElideRight, int(available)
        )
        painter.setPen(qcolor("sub" if self.view.done else "text"))
        painter.drawText(QRectF(left, 5, available, 20), Qt.AlignmentFlag.AlignVCenter, title)
        painter.setFont(make_font(11))
        subtitle = painter.fontMetrics().elidedText(
            self.view.subtitle, Qt.TextElideMode.ElideRight, int(available)
        )
        painter.setPen(qcolor("faint"))
        painter.drawText(QRectF(left, 24, available, 17), Qt.AlignmentFlag.AlignVCenter, subtitle)


class ResourceRow(ClickableFrame):
    def __init__(self, view: ResourceView) -> None:
        super().__init__()
        self.view = view
        self.setAccessibleName(
            f"{view.label}: {theme.TEXT_PATH_MISSING}" if view.missing else view.label
        )
        self.setToolTip(view.target)
        label_color = "sub" if view.missing else "text"

        icon = _ResourceIcon(view.resource_type, view.missing)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(TextLabel(view.label, 13, label_color, elide=True))
        text.addWidget(TextLabel(view.target, 11, "faint", elide=True))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(RESOURCE_ICON_LEFT, 4, 8, 4)
        layout.setSpacing(10)
        layout.addWidget(icon)
        layout.addLayout(text, 1)
        if view.missing:
            tag = TextLabel(theme.TEXT_PATH_MISSING, 11, "sub")
            tag.setStyleSheet(
                f"color: {theme.color('sub')}; background: {theme.color('hover')};"
                " border-radius: 5px; padding: 1px 6px"
            )
            layout.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)


class _ResourceIcon(QWidget):
    def __init__(self, resource_type: ResourceType, missing: bool) -> None:
        super().__init__()
        self._path = RESOURCE_ICONS[resource_type]
        self._color = qcolor("faint" if missing else "sub")
        self.setFixedSize(16, 16)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_icon(painter, self._path, 0, 0, self._color)


class DetailPanel(QWidget):
    back_clicked = Signal()
    close_clicked = Signal()
    pin_clicked = Signal()
    progress_mode_clicked = Signal(object)
    milestone_clicked = Signal(str)
    resource_clicked = Signal(str, QPoint)
    open_all_clicked = Signal()
    edit_clicked = Signal()
    complete_clicked = Signal()
    archive_clicked = Signal()
    delete_clicked = Signal()
    items_dropped = Signal(list, QPoint)
    job_result_clicked = Signal(object)
    memo_changed = Signal(str)

    def __init__(self, view: DetailView) -> None:
        super().__init__()
        self.view = view
        # 패널 어디에 놓아도 이 프로젝트에 연결한다.
        self.setAcceptDrops(True)
        container = QWidget()
        body = QVBoxLayout(container)
        body.setContentsMargins(12, 2, 12, 8)
        body.setSpacing(12)
        body.addLayout(self._build_summary())
        if view.job_result is not None:
            body.addLayout(self._build_job_result())
        if view.all_done:
            body.addWidget(self._build_all_done_banner())
        if view.progress is not None:
            body.addLayout(self._build_progress())
            body.addLayout(self._build_timeline())
        body.addWidget(_divider())
        body.addLayout(self._build_resources())
        body.addWidget(_divider())
        body.addLayout(self._build_memo())
        body.addStretch(1)
        self.scroll = FitScrollArea(container)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._build_header())
        layout.addWidget(self.scroll, 1)
        layout.addWidget(_divider())
        layout.addLayout(self._build_actions())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if dropped_items(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        items = dropped_items(event.mimeData())
        if items:
            event.acceptProposedAction()
            self.items_dropped.emit(items, self.mapToGlobal(event.position().toPoint()))

    def _build_header(self) -> QHBoxLayout:
        self.back_button = IconButton(ICON_BACK, theme.TEXT_BACK_TO_LIST)
        self.back_button.clicked.connect(self.back_clicked)
        pin_color = "accent_text" if self.view.pinned else "faint"
        self.pin_button = IconButton(ICON_PIN, theme.TEXT_PIN, color=pin_color)
        self.pin_button.clicked.connect(self.pin_clicked)
        self.close_button = IconButton(ICON_CLOSE, theme.TEXT_CLOSE)
        self.close_button.clicked.connect(self.close_clicked)
        header = QHBoxLayout()
        header.setContentsMargins(8, 8, 8, 6)
        header.setSpacing(6)
        header.addWidget(self.back_button)
        header.addWidget(make_dot(self.view.color, 10))
        header.addWidget(TextLabel(self.view.name, 15, bold=True, elide=True), 1)
        header.addWidget(self.pin_button)
        header.addWidget(self.close_button)
        return header

    def _build_summary(self) -> QVBoxLayout:
        color = theme.URGENCY_TOKENS[self.view.urgency]
        big = TextLabel(
            self.view.label, 34, color, bold=True, family=theme.dday_font_family(self.view.label)
        )
        summary = QVBoxLayout()
        summary.setSpacing(2)
        summary.setContentsMargins(4, 0, 4, 0)
        summary.addWidget(big)
        summary.addWidget(TextLabel(self.view.line, 13, "sub", elide=True))
        return summary

    def _build_job_result(self) -> QHBoxLayout:
        """최종 합격과 탈락만 직접 고른다. 나머지 전형 단계는 진행 단계로 정해진다."""
        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 0)
        row.addWidget(TextLabel(theme.TEXT_RESULT, 12, "sub"))
        row.addStretch(1)
        self.result_buttons: dict[JobResult, FlatButton] = {}
        for result, text in theme.JOB_RESULT_NAMES.items():
            active = self.view.job_result is result
            color = "accent_text" if active else "sub"
            button = FlatButton(text, color, "field_border" if active else None, 11)
            button.clicked.connect(lambda _=False, r=result: self.job_result_clicked.emit(r))
            self.result_buttons[result] = button
            row.addWidget(button)
        return row

    def _build_all_done_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("banner")
        banner.setStyleSheet(
            f"QFrame#banner {{ background: {theme.color('side')};"
            f" border: 1px solid {theme.color('field_border')}; border-radius: 6px }}"
        )
        self.finish_button = FlatButton(theme.TEXT_FINISH_PROJECT, "u_relaxed", "u_relaxed")
        self.finish_button.clicked.connect(self.complete_clicked)
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.addWidget(TextLabel(theme.TEXT_ALL_DONE_SUGGESTION, 12), 1)
        layout.addWidget(self.finish_button)
        return banner

    def _build_progress(self) -> QVBoxLayout:
        self.steps_button = self._mode_button(theme.TEXT_MODE_STEPS, ProgressMode.STEPS)
        self.time_button = self._mode_button(theme.TEXT_MODE_TIME, ProgressMode.TIME)
        top = QHBoxLayout()
        top.addWidget(
            TextLabel(
                theme.TEXT_PROGRESS.format(text=self.view.progress.text),
                12,
                "sub",
            )
        )
        top.addStretch(1)
        top.addWidget(self.steps_button)
        top.addWidget(self.time_button)
        section = QVBoxLayout()
        section.setContentsMargins(4, 0, 4, 0)
        section.setSpacing(4)
        section.addLayout(top)
        section.addWidget(ProgressBar(self.view.progress.fraction, self.view.color, 4))
        return section

    def _mode_button(self, text: str, mode: ProgressMode) -> FlatButton:
        active = self.view.progress_mode is mode
        color = "accent_text" if active else "sub"
        button = FlatButton(text, color, "field_border" if active else None, 11)
        button.clicked.connect(lambda: self.progress_mode_clicked.emit(mode))
        return button

    def _build_timeline(self) -> QVBoxLayout:
        timeline = QVBoxLayout()
        timeline.setSpacing(0)
        self.milestone_buttons: list[MilestoneButton] = []
        last_index = len(self.view.milestones) - 1
        for index, milestone in enumerate(self.view.milestones):
            button = MilestoneButton(milestone, self.view.color, index == 0, index == last_index)
            milestone_id = milestone.milestone_id
            button.clicked.connect(lambda _=False, m=milestone_id: self.milestone_clicked.emit(m))
            self.milestone_buttons.append(button)
            timeline.addWidget(button)
        return timeline

    def _build_resources(self) -> QVBoxLayout:
        top = QHBoxLayout()
        top.setContentsMargins(4, 0, 0, 0)
        top.addWidget(TextLabel(theme.TEXT_RESOURCE_SECTION, 12, "sub"))
        top.addStretch(1)
        section = QVBoxLayout()
        section.setSpacing(2)
        section.addLayout(top)
        self.resource_rows: list[ResourceRow] = []
        if not self.view.resources:
            empty = TextLabel(theme.TEXT_NO_RESOURCES, 12, "sub")
            empty.setContentsMargins(4, 4, 4, 4)
            section.addWidget(empty)
            return section
        self.open_all_button = FlatButton(theme.TEXT_OPEN_ALL, "accent_text")
        self.open_all_button.clicked.connect(self.open_all_clicked)
        top.addWidget(self.open_all_button)
        for resource in self.view.resources:
            row = ResourceRow(resource)
            resource_id = resource.resource_id
            row.clicked.connect(
                lambda r=row, i=resource_id: self.resource_clicked.emit(
                    i, r.mapToGlobal(r.rect().center())
                )
            )
            self.resource_rows.append(row)
            section.addWidget(row)
        return section

    def _build_memo(self) -> QVBoxLayout:
        self.memo_edit = QPlainTextEdit(self.view.memo)
        self.memo_edit.setPlaceholderText(theme.TEXT_MEMO_PLACEHOLDER)
        self.memo_edit.setAccessibleName(theme.TEXT_MEMO)
        self.memo_edit.setFixedHeight(MEMO_HEIGHT)
        self.memo_edit.setStyleSheet(
            f"QPlainTextEdit {{ color: {theme.color('text')};"
            f" background: {theme.color('field')}; border: 1px solid {theme.color('field_border')};"
            " border-radius: 6px; padding: 4px }"
        )
        self.memo_edit.setFont(make_font(12))
        self.memo_edit.textChanged.connect(
            lambda: self.memo_changed.emit(self.memo_edit.toPlainText())
        )
        section = QVBoxLayout()
        section.setSpacing(4)
        label = TextLabel(theme.TEXT_MEMO, 12, "sub")
        label.setContentsMargins(4, 0, 0, 0)
        section.addWidget(label)
        section.addWidget(self.memo_edit)
        return section

    def _build_actions(self) -> QHBoxLayout:
        self.edit_button = FlatButton(theme.TEXT_EDIT, font_size=13)
        self.edit_button.clicked.connect(self.edit_clicked)
        self.complete_button = FlatButton(theme.TEXT_COMPLETE, font_size=13)
        self.complete_button.clicked.connect(self.complete_clicked)
        self.archive_button = FlatButton(theme.TEXT_ARCHIVE, font_size=13)
        self.archive_button.clicked.connect(self.archive_clicked)
        self.delete_button = FlatButton(theme.TEXT_DELETE, "alert", font_size=13)
        self.delete_button.clicked.connect(self.delete_clicked)
        actions = QHBoxLayout()
        actions.setContentsMargins(8, 6, 8, 8)
        actions.setSpacing(4)
        for button in (
            self.edit_button,
            self.complete_button,
            self.archive_button,
            self.delete_button,
        ):
            actions.addWidget(button, 1)
        return actions
