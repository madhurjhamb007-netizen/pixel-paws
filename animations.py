"""Animation state machine and sprite library for Pixel Paws.

``AnimationController`` advances frames with a QTimer using non-blocking Qt
events.  ``SpriteLibrary`` prefers PNG frames baked into ``assets/`` but
falls back to the procedural :class:`pixel_art.PixelCatRenderer` whenever a
state has missing or unreadable image files.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPixmap

import config
from pixel_art import PixelCatRenderer

logger = logging.getLogger(__name__)


class AnimationState(str, Enum):
    """The seven visual states of the cat."""

    IDLE = "idle"
    WALKING = "walking"
    SLEEPING = "sleeping"
    EATING = "eating"
    HAPPY = "happy"
    ANGRY = "angry"
    PLAYING = "playing"

    @property
    def label(self) -> str:
        return ANIMATION_SPECS[self].label


@dataclass(frozen=True)
class AnimationSpec:
    """Timing and looping metadata for one animation state."""

    state: AnimationState
    label: str
    frame_count: int
    frame_duration_ms: int
    loop: bool

    @property
    def duration_ms(self) -> int:
        return self.frame_count * self.frame_duration_ms


ANIMATION_SPECS: dict[AnimationState, AnimationSpec] = {
    AnimationState.IDLE: AnimationSpec(AnimationState.IDLE, "Idle", 6, 220, True),
    AnimationState.WALKING: AnimationSpec(
        AnimationState.WALKING, "Walking", 6, 115, True
    ),
    AnimationState.SLEEPING: AnimationSpec(
        AnimationState.SLEEPING, "Sleeping", 6, 450, True
    ),
    AnimationState.EATING: AnimationSpec(
        AnimationState.EATING, "Eating", 8, 165, False
    ),
    AnimationState.HAPPY: AnimationSpec(AnimationState.HAPPY, "Happy", 6, 125, False),
    AnimationState.ANGRY: AnimationSpec(AnimationState.ANGRY, "Angry", 6, 150, False),
    AnimationState.PLAYING: AnimationSpec(
        AnimationState.PLAYING, "Playing", 6, 140, False
    ),
}


def spec_for(state: AnimationState) -> AnimationSpec:
    """Return the animation metadata for *state*."""
    return ANIMATION_SPECS[state]


class AnimationController(QObject):
    """Advance the current animation state using a non-blocking QTimer.

    Looping states wrap around forever.  One-shot states stop on their final
    frame and emit :attr:`finished`; the controller (``PetController``) then
    decides which state comes next.
    """

    frameChanged = Signal()
    stateChanged = Signal(str)
    finished = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = AnimationState.IDLE
        self._frame_index = 0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._advance)

    # ------------------------------------------------------------------
    # Read-only properties
    # ------------------------------------------------------------------
    @property
    def state(self) -> AnimationState:
        return self._state

    @property
    def frame_index(self) -> int:
        return self._frame_index

    @property
    def spec(self) -> AnimationSpec:
        return ANIMATION_SPECS[self._state]

    @property
    def is_running(self) -> bool:
        return self._timer.isActive()

    # ------------------------------------------------------------------
    # Control
    # ------------------------------------------------------------------
    def play(self, state: AnimationState | str) -> None:
        """Start (or restart) *state* from frame zero."""
        if not isinstance(state, AnimationState):
            try:
                state = AnimationState(state)
            except ValueError:
                logger.warning("Unknown animation state: %r", state)
                return
        spec = ANIMATION_SPECS[state]
        self._state = state
        self._frame_index = 0
        self._timer.setInterval(spec.frame_duration_ms)
        self._timer.start()
        self.frameChanged.emit()
        self.stateChanged.emit(state.value)

    def stop(self) -> None:
        """Stop advancing frames without changing the current state."""
        self._timer.stop()

    def _advance(self) -> None:
        """QTimer slot: move to the next frame, emit signals at boundaries."""
        if not self._timer.isActive():
            return  # stopped (e.g. a completed one-shot); ignore stray calls
        spec = ANIMATION_SPECS[self._state]
        next_frame = self._frame_index + 1
        if next_frame >= spec.frame_count:
            if spec.loop:
                next_frame = 0
            else:
                self._timer.stop()
                self.finished.emit(self._state.value)
                return
        self._frame_index = next_frame
        self.frameChanged.emit()


class SpriteLibrary:
    """Optional PNG sprite cache with procedural-renderer fallback."""

    def __init__(
        self,
        renderer: PixelCatRenderer | None = None,
        assets_dir: str | Path | None = None,
    ) -> None:
        self.renderer = renderer or PixelCatRenderer()
        self.assets_dir = Path(assets_dir) if assets_dir is not None else config.ASSETS_DIR
        self._frames: dict[AnimationState, list[QPixmap]] = {}
        self.load()

    @property
    def loaded_states(self) -> tuple[AnimationState, ...]:
        return tuple(self._frames.keys())

    def load(self) -> None:
        """Try to load every state's PNG frame sequence (log and skip failures)."""
        self._frames.clear()
        for state, spec in ANIMATION_SPECS.items():
            frame_files = [
                self.assets_dir / state.value / f"frame_{index:02d}.png"
                for index in range(spec.frame_count)
            ]
            if not all(path.is_file() for path in frame_files):
                continue
            pixmaps: list[QPixmap] = []
            valid = True
            for path in frame_files:
                try:
                    pixmap = QPixmap(str(path))
                except Exception:  # pragma: no cover - defensive against bad plugins
                    pixmap = QPixmap()
                if pixmap.isNull():
                    valid = False
                    break
                pixmaps.append(pixmap)
            if valid and len(pixmaps) == spec.frame_count:
                self._frames[state] = pixmaps
            else:
                logger.warning("Sprite frames for %s are unreadable; using fallback.", state.value)

    def has_assets(self, state: AnimationState) -> bool:
        """True when all frames for *state* were loaded from disk."""
        return state in self._frames

    def draw(
        self,
        painter: QPainter,
        state: AnimationState,
        frame_index: int,
        facing: int,
        target_rect: QRectF | QRect | None = None,
        *,
        sad: bool = False,
    ) -> None:
        """Draw the current frame of *state* (assets first, renderer fallback)."""
        rect = QRectF(
            target_rect
            or QRect(0, 0, config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT)
        )
        spec = ANIMATION_SPECS.get(state, ANIMATION_SPECS[AnimationState.IDLE])
        frames = self._frames.get(state)
        index = int(frame_index) % spec.frame_count

        if frames:
            pixmap = frames[index]
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.translate(rect.x(), rect.y())
            painter.scale(
                rect.width() / pixmap.width(), rect.height() / pixmap.height()
            )
            if facing < 0:
                painter.translate(pixmap.width(), 0)
                painter.scale(-1, 1)
            painter.drawPixmap(0, 0, pixmap)
            painter.restore()
        else:
            self.renderer.paint_frame(painter, state, index, rect, facing)

        if sad:
            self.renderer.paint_tear(painter, rect, facing)
