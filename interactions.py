"""The transparent, always-on-top desktop pet window and its input handling.

``PetWindow`` is the only visible cat surface.  It owns animation playback,
paints the current sprite, detects clicks versus drags and forwards semantic
signals (``leftClicked``, ``doubleClicked``, ``dragStarted`` …) to the
controller in ``pet.py``.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QWidget

import config
from animations import AnimationController, AnimationState, SpriteLibrary
from window_effects import clear_native_window_frame


def screen_for_point(point: QPoint):
    """Return the screen under *point*, falling back to the primary screen."""
    screen = QApplication.screenAt(point)
    if screen is not None:
        return screen
    return QApplication.primaryScreen()


def clamp_position(
    pos: QPoint,
    width: int,
    height: int,
    reference: QPoint | None = None,
) -> QPoint:
    """Clamp a window top-left so the whole window sits in one work area.

    *reference* is the screen-selection point (for example the mouse cursor
    while dragging, or the window centre during startup).
    """
    screen = QApplication.screenAt(reference if reference is not None else pos)
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is None:
        return QPoint(pos)
    area = screen.availableGeometry()
    max_x = max(area.left(), area.right() - width + 1)
    max_y = max(area.top(), area.bottom() - height + 1)
    return QPoint(
        max(area.left(), min(max_x, pos.x())),
        max(area.top(), min(max_y, pos.y())),
    )


class PetWindow(QWidget):
    """Frameless translucent window that displays the animated cat."""

    leftClicked = Signal()
    doubleClicked = Signal()
    dragStarted = Signal()
    dragFinished = Signal()
    contextMenuRequested = Signal(QPoint)
    moved = Signal()
    animationChanged = Signal(str)
    animationFinished = Signal(str)
    closeRequested = Signal()

    def __init__(self, sprites: SpriteLibrary | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT)
        self.setWindowTitle(config.APP_NAME)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.sprites = sprites or SpriteLibrary()
        self.animator = AnimationController(self)
        self.animator.frameChanged.connect(self.update)
        self.animator.stateChanged.connect(self.animationChanged.emit)
        self.animator.finished.connect(self.animationFinished.emit)

        self._facing = 1
        self._sad = False
        self._pressed = False
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._suppress_next_click = False
        clear_native_window_frame(self)

    # ------------------------------------------------------------------
    # Animation / appearance API used by the controller
    # ------------------------------------------------------------------
    @property
    def animation_state(self) -> AnimationState:
        return self.animator.state

    @property
    def animation_label(self) -> str:
        return self.animator.spec.label

    def play_animation(self, state: AnimationState | str) -> None:
        """Switch to *state* and restart its frame sequence."""
        self.animator.play(state)

    def set_facing(self, direction: int) -> None:
        """Face right for +1 and left for -1 (sprites are mirrored)."""
        facing = 1 if direction >= 0 else -1
        if facing != self._facing:
            self._facing = facing
            self.update()

    def set_sad(self, sad: bool) -> None:
        """Show or hide the little tear overlay while idle/walking."""
        sad = bool(sad)
        if sad != self._sad:
            self._sad = sad
            self.update()

    def shutdown(self) -> None:
        """Stop the animation timer when the application closes."""
        self.animator.stop()

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        painter = QPainter(self)
        sad_overlay = self._sad and self.animator.state in (
            AnimationState.IDLE,
            AnimationState.WALKING,
        )
        self.sprites.draw(
            painter,
            self.animator.state,
            self.animator.frame_index,
            self._facing,
            self.rect(),
            sad=sad_overlay,
        )
        painter.end()

    # ------------------------------------------------------------------
    # Mouse input (left click = pet, double-click = special, drag = move)
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._dragging = False
            self._suppress_next_click = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            # The first click already produced a leftClicked signal on its
            # release; ignore any extra release belonging to this double click.
            self._suppress_next_click = True
            self._dragging = False
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._pressed or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return

        global_pos = event.globalPosition().toPoint()
        if not self._dragging:
            distance = (global_pos - self._press_global).manhattanLength()
            if distance < QApplication.startDragDistance():
                return
            self._dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.dragStarted.emit()

        target = global_pos - self._drag_offset
        clamped = clamp_position(
            target, self.width(), self.height(), reference=global_pos
        )
        self.move(clamped)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            suppress = self._suppress_next_click
            self._suppress_next_click = False
            if not self._pressed:
                event.accept()
                return
            self._pressed = False
            was_dragging = self._dragging
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            if was_dragging:
                self.dragFinished.emit()
            elif not suppress:
                self.leftClicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self.contextMenuRequested.emit(event.globalPos())
        event.accept()

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        """Re-apply the native no-frame tweak after Qt shows the window."""
        super().showEvent(event)
        clear_native_window_frame(self)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        """Tell the controller when the pet is closed from outside the menu.

        The controller decides whether this is a user-requested quit (for
        example Alt+F4) or part of its own orderly shutdown.
        """
        self.closeRequested.emit()
        event.accept()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self.moved.emit()
