"""Autonomous horizontal walking for the desktop pet.

The controller is intentionally independent of the pet widget: it asks for the
current position and screen bounds through callbacks and reports movement
through another callback.  That keeps the random-walk logic testable and
decoupled from window internals.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, Signal

import config


class MovementController(QObject):
    """Schedule idle pauses and smooth, variable-speed horizontal walks."""

    walkStarted = Signal()
    walkStopped = Signal()
    directionChanged = Signal(int)  # +1 = right, -1 = left

    def __init__(
        self,
        get_position: Callable[[], QPoint],
        get_bounds: Callable[[], QRect],
        move_to: Callable[[int, int], None],
        *,
        enabled: bool = True,
        direction: int = 1,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_position = get_position
        self._get_bounds = get_bounds
        self._move_to = move_to
        self._rng = rng or random.Random()
        self._clock = clock

        self._enabled = bool(enabled)
        self._interrupted = False
        self._walking = False
        self._direction = 1 if direction >= 0 else -1
        self._speed = 0.0
        self._walk_remaining = 0.0
        self._last_tick_time: float | None = None
        self._fractional_dx = 0.0

        self._walk_timer = QTimer(self)
        self._walk_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._walk_timer.setInterval(config.WALK_TICK_MS)
        self._walk_timer.timeout.connect(self._walk_tick)

        self._decision_timer = QTimer(self)
        self._decision_timer.setSingleShot(True)
        self._decision_timer.timeout.connect(self._start_walk)

        if self._enabled:
            self._schedule_next(initial=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        """User preference for autonomous movement."""
        return self._enabled

    @property
    def interrupted(self) -> bool:
        """True while dragging, sleeping or playing a one-shot reaction."""
        return self._interrupted

    @property
    def walking(self) -> bool:
        return self._walking

    @property
    def direction(self) -> int:
        return self._direction

    @property
    def speed(self) -> float:
        """Current speed in pixels/second (0 while not walking)."""
        return self._speed if self._walking else 0.0

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable autonomous walking based on the user preference."""
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if not enabled:
            self._decision_timer.stop()
            if self._walking:
                self._finish_walk()
        elif not self._interrupted:
            self._schedule_next()

    def set_interrupted(self, interrupted: bool) -> None:
        """Temporarily pause (drag/reaction/sleep) without changing preference."""
        interrupted = bool(interrupted)
        if interrupted == self._interrupted:
            return
        self._interrupted = interrupted
        if interrupted:
            self._decision_timer.stop()
            if self._walking:
                self._finish_walk()
        elif self._enabled:
            self._schedule_next()

    def shutdown(self) -> None:
        """Stop every timer; called when the application exits."""
        self._decision_timer.stop()
        self._walk_timer.stop()
        self._walking = False

    # ------------------------------------------------------------------
    # Scheduling and walking
    # ------------------------------------------------------------------
    def _schedule_next(self, *, initial: bool = False) -> None:
        if not self._enabled or self._interrupted or self._walking:
            return
        if initial:
            delay_ms = self._rng.uniform(1500, 3200)
        else:
            delay_ms = self._rng.uniform(
                config.MIN_WALK_PAUSE_MS, config.MAX_WALK_PAUSE_MS
            )
        self._decision_timer.start(int(delay_ms))

    def _start_walk(self) -> None:
        self._decision_timer.stop()
        if not self._enabled or self._interrupted or self._walking:
            return
        bounds = QRect(self._get_bounds())
        position = self._get_position()
        width = config.PET_WINDOW_WIDTH
        min_x = bounds.left()
        max_x = bounds.right() - width + 1
        if max_x <= min_x:
            # The work area is narrower than the cat; stay put and try later.
            self._schedule_next()
            return

        direction = self._direction
        if position.x() <= min_x:
            direction = 1
        elif position.x() >= max_x:
            direction = -1
        elif self._rng.random() < 0.3:
            direction = -direction
        self._set_direction(direction)

        self._speed = self._rng.uniform(config.MIN_WALK_SPEED, config.MAX_WALK_SPEED)
        self._walk_remaining = self._rng.uniform(
            config.MIN_WALK_DURATION_SEC, config.MAX_WALK_DURATION_SEC
        )
        self._fractional_dx = 0.0
        self._last_tick_time = self._clock()
        self._walking = True
        self.walkStarted.emit()
        self._walk_timer.start()

    def _walk_tick(self) -> None:
        if not self._walking:
            return
        now = self._clock()
        last = self._last_tick_time if self._last_tick_time is not None else now
        self._last_tick_time = now
        dt = max(0.0, min(now - last, 0.25))
        if dt <= 0.0:
            return

        self._walk_remaining -= dt
        if self._walk_remaining <= 0.0:
            self._finish_walk()
            self._schedule_next()
            return

        bounds = QRect(self._get_bounds())
        position = self._get_position()
        width = config.PET_WINDOW_WIDTH
        height = config.PET_WINDOW_HEIGHT
        min_x = bounds.left()
        max_x = bounds.right() - width + 1
        if max_x <= min_x:
            return
        min_y = bounds.top()
        max_y = bounds.bottom() - height + 1
        if max_y < min_y:
            max_y = min_y

        total = self._direction * self._speed * dt + self._fractional_dx
        step = int(total)  # truncates toward zero, preserving direction
        self._fractional_dx = total - step
        new_x = position.x() + step

        if new_x <= min_x:
            new_x = min_x
            self._fractional_dx = 0.0
            self._set_direction(1)
        elif new_x >= max_x:
            new_x = max_x
            self._fractional_dx = 0.0
            self._set_direction(-1)

        new_y = max(min_y, min(max_y, position.y()))
        if new_x != position.x() or new_y != position.y():
            self._move_to(new_x, new_y)

    def _finish_walk(self) -> None:
        was_walking = self._walking
        self._walk_timer.stop()
        self._walking = False
        self._speed = 0.0
        self._last_tick_time = None
        self._fractional_dx = 0.0
        if was_walking:
            self.walkStopped.emit()

    def _set_direction(self, direction: int) -> None:
        direction = 1 if direction >= 0 else -1
        if direction != self._direction:
            self._direction = direction
            self.directionChanged.emit(direction)
