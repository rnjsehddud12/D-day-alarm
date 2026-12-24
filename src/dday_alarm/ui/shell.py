"""접힌 위젯과 패널 창 사이를 오가는 상태를 맡는다: 호버 지연, 클릭 고정, 닫기.

패널은 열 때 만들고 닫으면 없앤다. 항상 켜져 있는 앱이라 평소에는 접힌 위젯 하나만 남긴다.
"""

from collections.abc import Callable
from enum import Enum, auto

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from dday_alarm.ui import theme
from dday_alarm.ui.style import qcolor

PANEL_WIDTH = 372  # 상세 패널
LIST_PANEL_WIDTH = 638  # 개요(달력) 264 + 목록 372 + 테두리 2
CORNER_RADIUS = 8
BUSY_RETRY_MS = 200
QWIDGETSIZE_MAX = 16_777_215  # Qt의 "제한 없음" 값. PySide6가 내보내지 않는다.
HOVER_GUARD_MS = 800
DEACTIVATION_CHECK_MS = 50


class Mode(Enum):
    COLLAPSED = auto()
    LIST = auto()
    DETAIL = auto()


class PanelWindow(QWidget):
    """둥근 카드 창. 내용 위젯을 하나 담고, 오른쪽 위 모서리를 기준으로 크기가 변한다."""

    hover_entered = Signal()
    hover_left = Signal()
    deactivated = Signal()
    escape_pressed = Signal()

    def __init__(self, opacity: float, always_on_top: bool, flush_right: bool = False) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, always_on_top)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # 호버로 펼칠 때는 사용자가 쓰던 창의 포커스를 뺏지 않는다.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._opacity = opacity
        self._flush_right = flush_right
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._content: QWidget | None = None
        self._anchor = QPoint(0, 0)
        self._was_active = False
        self._width = PANEL_WIDTH
        self.setFixedWidth(self._width)

    def content(self) -> QWidget | None:
        return self._content

    def set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        self.update()

    def set_content(self, content: QWidget, width: int = PANEL_WIDTH) -> None:
        """내용과 폭을 바꾸고 스크롤 위치는 유지한다."""
        self._width = width
        scroll_value = self._scroll_value()
        # 교체 중간 모습이 화면에 나가지 않도록 끝날 때까지 그리지 않는다.
        self.setUpdatesEnabled(False)
        if self._content is not None:
            self._layout.removeWidget(self._content)
            self._content.hide()
            self._content.deleteLater()
        self._content = content
        self._layout.addWidget(content)
        # 부모가 이미 보이면 Qt가 자식 표시를 다음 이벤트로 미룬다. 숨겨진 자식은 크기가 0으로
        # 계산되어 창 높이가 1px이 되므로 여기서 바로 보여준다.
        content.show()
        self.fit_to_screen()
        self._layout.activate()
        self._restore_scroll(scroll_value)
        self.setUpdatesEnabled(True)

    def _scroll_value(self) -> int | None:
        scroll = self._find_scroll()
        return None if scroll is None else scroll.verticalScrollBar().value()

    def _restore_scroll(self, value: int | None) -> None:
        scroll = self._find_scroll()
        if value is not None and scroll is not None:
            scroll.verticalScrollBar().setValue(value)

    def _find_scroll(self) -> QScrollArea | None:
        return None if self._content is None else self._content.findChild(QScrollArea)

    def set_anchor(self, top_right: QPoint) -> None:
        self._anchor = top_right
        self.fit_to_screen()

    def fit_to_screen(self) -> None:
        """기준 모서리에서 내용 높이만큼 펼치되 화면 안에 머문다."""
        screen = QGuiApplication.screenAt(self._anchor) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        top = min(max(self._anchor.y(), area.top()), area.bottom() - 100)
        max_height = area.bottom() + 1 - top
        hint = self._layout.sizeHint().height()
        height = min(max(hint, 1), max_height)
        left = self._anchor.x() - self._width + 1
        left = max(area.left(), min(left, area.right() + 1 - self._width))
        # 크기와 위치를 따로 바꾸면 폭이 다른 화면으로 넘어갈 때 창이 옆으로 튀어 보인다.
        self.setMinimumSize(0, 0)
        self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        self.setGeometry(left, top, self._width, height)
        self.setFixedSize(self._width, height)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(qcolor("frame_border"))
        # 자식 위젯이 많은 창이라 글자 대비를 위해 접힌 위젯보다 불투명하게 그린다.
        alpha = max(round(self._opacity * 255), theme.PANEL_MIN_ALPHA)
        background = qcolor("frame")
        background.setAlpha(alpha)
        painter.setBrush(background)
        rect = self.rect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5)
        if self._flush_right:
            # 화면 가장자리에 붙으므로 오른쪽 모서리는 둥글게 하지 않는다.
            rect = rect.adjusted(0, 0, CORNER_RADIUS, 0)
        painter.drawRoundedRect(rect, CORNER_RADIUS, CORNER_RADIUS)

    def enterEvent(self, _event: QEvent) -> None:
        self.hover_entered.emit()

    def leaveEvent(self, _event: QEvent) -> None:
        self.hover_left.emit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() != QEvent.Type.ActivationChange:
            return
        # 활성화된 적 없는 창의 변화는 바깥 클릭이 아니다.
        if self.isActiveWindow():
            self._was_active = True
        elif self._was_active:
            self._was_active = False
            self.deactivated.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
        else:
            super().keyPressEvent(event)


class WidgetShell(QObject):
    """접힌 위젯 ↔ 펼친 목록 ↔ 상세 패널 전환."""

    closed = Signal()  # 패널이 닫혔을 때. 선택 상태를 비우는 데 쓴다.
    escape_pressed = Signal()

    def __init__(
        self,
        overlay: QWidget,
        build_list: Callable[[], QWidget],
        build_detail: Callable[[str], QWidget],
        *,
        hover_expand_ms: int,
        collapse_delay_ms: int,
        opacity: float,
        always_on_top: bool,
        has_rows: Callable[[], bool],
        has_selection: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._overlay = overlay
        self._build_list = build_list
        self._build_detail = build_detail
        self._opacity = opacity
        self._always_on_top = always_on_top
        self._has_rows = has_rows
        self._has_selection = has_selection
        self._panel: PanelWindow | None = None
        self._detail_id: str | None = None
        self._pinned = False
        self._visible = False
        self._ignore_hover_until_leave = False
        self.mode = Mode.COLLAPSED

        self.expand_timer = QTimer(self, singleShot=True, interval=hover_expand_ms)
        self.expand_timer.timeout.connect(self._on_expand_timeout)
        self.collapse_timer = QTimer(self, singleShot=True, interval=collapse_delay_ms)
        self.collapse_timer.timeout.connect(self._on_collapse_timeout)
        self._hover_guard_timer = QTimer(self, singleShot=True, interval=HOVER_GUARD_MS)
        self._hover_guard_timer.timeout.connect(self._clear_hover_guard)
        self._panel_entered = False
        self._deactivation_timer = QTimer(self, singleShot=True, interval=DEACTIVATION_CHECK_MS)
        self._deactivation_timer.timeout.connect(self._check_clicked_outside)

        overlay.hover_entered.connect(self._on_overlay_entered)
        overlay.hover_left.connect(self._on_overlay_left)
        overlay.pressed.connect(self._on_overlay_pressed)
        overlay.expand_requested.connect(lambda: self.show_list(pinned=True))

    @property
    def panel(self) -> PanelWindow | None:
        return self._panel

    @property
    def detail_id(self) -> str | None:
        return self._detail_id

    def is_visible(self) -> bool:
        return self._visible

    def set_visible(self, visible: bool) -> None:
        """위젯 전체를 보이거나 숨긴다. 숨기면 패널도 닫는다."""
        self._visible = visible
        if visible:
            if self.mode is Mode.COLLAPSED:
                self._overlay.show()
                self._overlay.raise_()
            elif self._panel is not None:
                self._panel.show()
                self._panel.raise_()
        else:
            self.collapse()
            self._overlay.hide()

    def set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        if self._panel is not None:
            self._panel.set_opacity(opacity)

    def set_always_on_top(self, enabled: bool) -> None:
        self._always_on_top = enabled
        if self._panel is not None:
            self.collapse()

    def _on_overlay_entered(self) -> None:
        if not self._overlay.expands_on_hover:
            return
        if self._ignore_hover_until_leave or not self._has_rows():
            return
        if self.mode is Mode.COLLAPSED:
            self.expand_timer.start()

    def _on_overlay_left(self) -> None:
        self._clear_hover_guard()
        self.expand_timer.stop()

    def _on_overlay_pressed(self) -> None:
        self.expand_timer.stop()
        self._ignore_hover_until_leave = True

    def _clear_hover_guard(self) -> None:
        self._ignore_hover_until_leave = False

    def _on_expand_timeout(self) -> None:
        if self.mode is Mode.COLLAPSED and self._visible:
            self.show_list()

    def _on_panel_entered(self) -> None:
        self._panel_entered = True
        self.collapse_timer.stop()

    def _on_panel_left(self) -> None:
        if self._auto_collapse_allowed():
            self.collapse_timer.start()

    def _auto_collapse_allowed(self) -> bool:
        return self.mode is Mode.LIST and not self._pinned and not self._has_selection()

    def _on_collapse_timeout(self) -> None:
        if self._panel is None or not self._auto_collapse_allowed():
            return
        if self._is_busy():
            # 우클릭 메뉴나 수정 창이 떠 있는 동안에는 접지 않고 닫힐 때까지 기다린다.
            self.collapse_timer.start(BUSY_RETRY_MS)
            return
        if not self._cursor_inside(self._panel.frameGeometry()):
            self.collapse()
        elif not self._panel_entered:
            # 창이 뜬 뒤 마우스가 움직이기 전이면 Enter가 아직 오지 않았다.
            # 그대로 빠져나가면 Leave도 오지 않으므로 Enter가 올 때까지 확인한다.
            self.collapse_timer.start()

    @staticmethod
    def _is_busy() -> bool:
        return (
            QApplication.activePopupWidget() is not None
            or QApplication.activeModalWidget() is not None
        )

    @staticmethod
    def _cursor_inside(rect: QRect) -> bool:
        return rect.contains(QCursor.pos())

    def show_list(self, pinned: bool = False) -> None:
        self.expand_timer.stop()
        self.collapse_timer.stop()
        self._detail_id = None
        self.mode = Mode.LIST
        self._pinned = pinned
        self._panel_entered = False
        self._show_content(self._build_list(), LIST_PANEL_WIDTH, activate=pinned)
        if not pinned:
            self.collapse_timer.start()

    def show_detail(self, project_id: str) -> None:
        """클릭으로 연 패널은 마우스가 떠나도 닫히지 않는다."""
        self.expand_timer.stop()
        self.collapse_timer.stop()
        self._detail_id = project_id
        self.mode = Mode.DETAIL
        self._show_content(self._build_detail(project_id), PANEL_WIDTH, activate=True)

    def activate_panel(self) -> None:
        """선택을 시작하면 Esc와 바깥 클릭을 받아야 하므로 창을 활성화한다."""
        if self._panel is not None:
            self._panel.activateWindow()
            self._panel.setFocus()

    def rebuild(self) -> None:
        """데이터가 바뀌었을 때 지금 화면을 다시 만든다."""
        if self.mode is Mode.LIST:
            self._panel.set_content(self._build_list(), LIST_PANEL_WIDTH)
        elif self.mode is Mode.DETAIL:
            self._panel.set_content(self._build_detail(self._detail_id))

    def collapse(self) -> None:
        self.expand_timer.stop()
        self.collapse_timer.stop()
        panel, self._panel = self._panel, None
        self.mode = Mode.COLLAPSED
        self._detail_id = None
        self._pinned = False
        if panel is None:
            return
        if self._visible:
            # 커서가 위젯 위에 남아 있으면 바로 다시 펼쳐지지 않게 한다.
            self._ignore_hover_until_leave = self._cursor_inside(self._overlay.frameGeometry())
            if self._ignore_hover_until_leave:
                self._hover_guard_timer.start()
            # 접힌 위젯을 먼저 보여서 아무 창도 없는 순간을 만들지 않는다.
            self._overlay.show()
        panel.hide()
        panel.deleteLater()
        self.closed.emit()

    def _show_content(self, content: QWidget, width: int, activate: bool) -> None:
        if self._panel is None:
            self._panel = PanelWindow(self._opacity, self._always_on_top, self._overlay.flush_right)
            self._panel.hover_entered.connect(self._on_panel_entered)
            self._panel.hover_left.connect(self._on_panel_left)
            self._panel.deactivated.connect(self._on_panel_deactivated)
            self._panel.escape_pressed.connect(self.escape_pressed)
        self._panel.set_content(content, width)
        self._panel.set_anchor(self._overlay.frameGeometry().topRight())
        if self._visible:
            # 패널을 다 그린 뒤에 접힌 위젯을 숨겨서 아무 창도 없는 순간을 만들지 않는다.
            self._panel.show()
            self._panel.raise_()
            self._panel.repaint()
            self._overlay.hide()
            if activate:
                self.activate_panel()

    def _on_panel_deactivated(self) -> None:
        # 수정 창을 닫는 순간처럼 활성 창이 잠깐 비는 경우가 있어 조금 뒤에 판단한다.
        self._deactivation_timer.start()

    def _check_clicked_outside(self) -> None:
        """다른 앱으로 넘어갔을 때만 바깥 클릭이다. 우리 창이 활성이면 아니다."""
        if self._panel is None or self._is_busy() or QApplication.activeWindow() is not None:
            return
        if self._pinned or self.mode is Mode.DETAIL or self._has_selection():
            self.collapse()
