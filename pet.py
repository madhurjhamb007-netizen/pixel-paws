"""Central application controller for Pixel Paws.

``PetController`` owns the simulation model and wires together the pet
window, animation playback, autonomous movement, speech bubbles, the
statistics panel, timers and JSON persistence.  The view widgets stay dumb
and emit signals; this controller contains all decision-making.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QCoreApplication, QElapsedTimer, QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu

import config
from animations import AnimationState
from interactions import PetWindow, clamp_position
from movement import MovementController
from pet_stats import PetCondition, PetStats
from speech_bubble import SpeechBubbleWindow
from statistics_panel import StatisticsPanel
from storage import PetStorage

logger = logging.getLogger(__name__)

_MENU_STYLE = """
QMenu {
    background-color: #FFF7E8;
    color: #3B2418;
    border: 2px solid #3B2418;
    padding: 6px 4px;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QMenu::item {
    padding: 7px 28px 7px 14px;
    background-color: transparent;
}
QMenu::item:selected {
    background-color: #FFE1B5;
}
QMenu::separator {
    height: 2px;
    background: #E6D2B6;
    margin: 5px 10px;
}
"""


class PetController(QObject):
    """Coordinate the virtual pet's model, views, timers and persistence."""

    def __init__(
        self,
        storage: PetStorage | None = None,
        *,
        window: PetWindow | None = None,
        bubble: SpeechBubbleWindow | None = None,
        panel: StatisticsPanel | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage or PetStorage()
        saved = self.storage.load()

        # Model ---------------------------------------------------------
        self.stats = PetStats.from_dict(saved)
        self.stats.wake_up()  # every launch starts awake
        self.autonomous_enabled: bool = bool(saved.get("autonomous_enabled", True))

        # Views ---------------------------------------------------------
        self.window = window or PetWindow()
        self.bubble = bubble or SpeechBubbleWindow()
        self.panel = panel or StatisticsPanel()
        self.window.move(self._restore_position(saved.get("position")))

        # Runtime flags -------------------------------------------------
        self._rng = random.Random()
        self._last_message_by_category: dict[str, str] = {}
        self._last_message = ""
        self._reaction_state: AnimationState | None = None
        self._dragging = False
        self._sad_mode = False
        self._auto_sleeping = False
        self._shutting_down = False

        # Autonomous movement ------------------------------------------
        self.movement = MovementController(
            get_position=self.window.pos,
            get_bounds=self._active_bounds,
            move_to=self._move_window_to,
            enabled=self.autonomous_enabled,
            parent=self,
        )

        # Signal wiring -------------------------------------------------
        self.window.leftClicked.connect(self._on_left_clicked)
        self.window.doubleClicked.connect(self._on_double_clicked)
        self.window.dragStarted.connect(self._on_drag_started)
        self.window.dragFinished.connect(self._on_drag_finished)
        self.window.contextMenuRequested.connect(self._show_context_menu)
        self.window.moved.connect(self._on_window_moved)
        self.window.closeRequested.connect(self._on_window_close_requested)
        self.window.animationChanged.connect(self._on_animation_changed)
        self.window.animationFinished.connect(self._on_animation_finished)

        self.movement.walkStarted.connect(self._on_walk_started)
        self.movement.walkStopped.connect(self._on_walk_stopped)
        self.movement.directionChanged.connect(self._on_direction_changed)

        # Start animations and continuous timers ------------------------
        self.window.set_facing(self.movement.direction)
        self.window.set_sad(False)
        self.window.play_animation(AnimationState.IDLE)

        self._stats_elapsed = QElapsedTimer()
        self._stats_elapsed.start()
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(config.STATS_TICK_MS)
        self._stats_timer.timeout.connect(self._on_stats_tick)
        self._stats_timer.start()

        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.setInterval(config.AUTO_SAVE_MS)
        self._auto_save_timer.timeout.connect(self._on_auto_save)
        self._auto_save_timer.start()

        self._chatter_timer = QTimer(self)
        self._chatter_timer.setSingleShot(True)
        self._chatter_timer.timeout.connect(self._on_chatter_timer)

        self._refresh_panel()
        self._schedule_chatter(initial=True)

    # ------------------------------------------------------------------
    # Read-only conveniences
    # ------------------------------------------------------------------
    @property
    def last_message(self) -> str:
        """The most recent text shown in the speech bubble."""
        return self._last_message

    # ------------------------------------------------------------------
    # Geometry helpers
    # ------------------------------------------------------------------
    def _primary_area(self) -> QRect:
        screen = QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 720)

    def _area_for_point(self, point: QPoint) -> QRect:
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else self._primary_area()

    def _active_bounds(self) -> QRect:
        """Available work area of the screen currently containing the cat."""
        return self._area_for_point(self.window.frameGeometry().center())

    def _default_position(self) -> QPoint:
        """Bottom-right corner of the primary work area with comfy margins."""
        area = self._primary_area()
        width, height = self.window.width(), self.window.height()
        x = area.right() - width - 35
        y = area.bottom() - height - 23
        reference = QPoint(area.center())
        return clamp_position(QPoint(x, y), width, height, reference=reference)

    def _restore_position(self, saved_position: Any) -> QPoint:
        if isinstance(saved_position, Mapping):
            x = saved_position.get("x")
            y = saved_position.get("y")
            valid = (
                isinstance(x, (int, float))
                and isinstance(y, (int, float))
                and not isinstance(x, bool)
                and not isinstance(y, bool)
            )
            if valid:
                point = QPoint(int(x), int(y))
                width, height = self.window.width(), self.window.height()
                reference = point + QPoint(width // 2, height // 2)
                if QApplication.screenAt(reference) is not None:
                    return clamp_position(point, width, height, reference=reference)
        return self._default_position()

    def _move_window_to(self, x: int, y: int) -> None:
        self.window.move(int(x), int(y))

    def _position_bubble(self) -> None:
        """Keep the bubble centred above (or below, near the top) the cat."""
        if not self.bubble.isVisible():
            return
        pet = self.window.frameGeometry()
        area = self._area_for_point(pet.center())
        bubble_w, bubble_h = self.bubble.width(), self.bubble.height()

        above_y = pet.top() - bubble_h + 10
        tail_up = above_y < area.top() + 2
        y = pet.bottom() - 8 if tail_up else above_y
        x = pet.center().x() - bubble_w // 2

        min_x = area.left() + 2
        max_x = max(min_x, area.right() - bubble_w - 1)
        x = max(min_x, min(max_x, x))
        y = max(area.top(), min(area.bottom() - bubble_h + 1, y))
        if y < area.top():
            y = area.top()
        self.bubble.set_tail_up(tail_up)
        self.bubble.move(int(x), int(y))

    def _position_panel(self) -> None:
        """Place the statistics card beside the cat and fully on-screen."""
        pet = self.window.frameGeometry()
        area = self._area_for_point(pet.center())
        panel_w, panel_h = self.panel.width(), self.panel.height()
        gap, margin = 14, 8

        x = pet.right() + gap
        if x + panel_w - 1 > area.right() - margin:
            x = pet.left() - gap - panel_w
        x = max(area.left() + margin, min(area.right() - panel_w + 1 - margin, x))
        y = pet.center().y() - panel_h // 2
        y = max(area.top() + margin, min(area.bottom() - panel_h + 1 - margin, y))
        if panel_w + 2 * margin > area.width():
            x = area.left()
        self.panel.move(int(x), int(y))

    # ------------------------------------------------------------------
    # Panel snapshots
    # ------------------------------------------------------------------
    def _snapshot(self) -> dict[str, Any]:
        condition = self.stats.condition
        condition_label = condition.label
        if (
            self._sad_mode
            and not self.stats.is_sleeping
            and condition in (PetCondition.CONTENT, PetCondition.HAPPY)
        ):
            condition_label = PetCondition.SAD.label
        return {
            "hunger": round(self.stats.hunger, 2),
            "happiness": round(self.stats.happiness, 2),
            "energy": round(self.stats.energy, 2),
            "state_label": self.window.animation_label,
            "condition_label": condition_label,
            "total_interactions": self.stats.total_interactions,
            "feeding_count": self.stats.feeding_count,
            "playing_count": self.stats.playing_count,
        }

    def _refresh_panel(self) -> None:
        self.panel.update_snapshot(self._snapshot())

    def _on_animation_changed(self, _state: str) -> None:
        self._refresh_panel()

    # ------------------------------------------------------------------
    # Public window / panel access
    # ------------------------------------------------------------------
    def show_pet(self) -> None:
        """Show the desktop pet window."""
        self.window.show()
        self.window.raise_()

    def show_statistics(self) -> None:
        """Open (or bring forward) the statistics card without blocking the pet."""
        self._refresh_panel()
        if not self.panel.isVisible():
            self._position_panel()
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    # ------------------------------------------------------------------
    # Right-click menu
    # ------------------------------------------------------------------
    def _build_context_menu(self) -> tuple[QMenu, dict[str, QAction]]:
        """Create the right-click menu and return it with an action-ID map."""
        menu = QMenu(self.window)
        menu.setStyleSheet(_MENU_STYLE)

        actions: dict[str, QAction] = {}
        actions["feed"] = menu.addAction("Feed Cat")
        actions["play"] = menu.addAction("Play With Cat")
        sleep_label = "Wake Cat Up" if self.stats.is_sleeping else "Let Cat Sleep"
        actions["sleep"] = menu.addAction(sleep_label)
        actions["statistics"] = menu.addAction("Show Statistics")
        auto_action = menu.addAction("Toggle Autonomous Movement")
        auto_action.setCheckable(True)
        auto_action.setChecked(self.autonomous_enabled)
        actions["autonomous"] = auto_action
        menu.addSeparator()
        actions["reset"] = menu.addAction("Reset Pet")
        actions["exit"] = menu.addAction("Exit Application")
        return menu, actions

    def _show_context_menu(self, global_pos: QPoint) -> None:
        if self._shutting_down:
            return
        menu, actions = self._build_context_menu()
        selected: QAction | None = menu.exec(global_pos)
        menu.deleteLater()
        if selected is None:
            return
        for action_id, action in actions.items():
            if selected is action:
                self._handle_menu_action(action_id)
                return

    def _handle_menu_action(self, action_id: str) -> None:
        """Dispatch a chosen context-menu action by its stable ID."""
        handlers: dict[str, Any] = {
            "feed": self.feed_cat,
            "play": self.play_with_cat,
            "sleep": self.toggle_sleep,
            "statistics": self.show_statistics,
            "autonomous": self.toggle_autonomous,
            "reset": self.reset_pet,
            "exit": self.exit_application,
        }
        handler = handlers.get(action_id)
        if handler is not None:
            handler()

    # ------------------------------------------------------------------
    # Menu / public actions
    # ------------------------------------------------------------------
    def feed_cat(self) -> None:
        """Feed the cat: hunger drops, happiness rises, eating animation plays."""
        if self._shutting_down:
            return
        self._ensure_awake_for_interaction()
        self.stats.apply_feed()
        self._update_sad_mode()
        self._play_reaction(AnimationState.EATING)
        self._show_message("feed")
        self._refresh_panel()

    def play_with_cat(self) -> None:
        """Play with the cat: happiness rises, energy drops, playing animation plays."""
        if self._shutting_down:
            return
        self._ensure_awake_for_interaction()
        self.stats.apply_play()
        self._update_sad_mode()
        self._play_reaction(AnimationState.PLAYING)
        self._show_message("play")
        self._refresh_panel()

    def toggle_sleep(self) -> None:
        """Put the cat to sleep, or wake it if it is already asleep."""
        if self._shutting_down:
            return
        self.stats.register_interaction()
        if self.stats.is_sleeping:
            self._wake_up(announce=True)
        else:
            self._enter_sleep(manual=True, announce=True)
        self._refresh_panel()

    def set_autonomous(self, enabled: bool, *, announce: bool = True) -> None:
        """Change and apply the user's autonomous-movement preference."""
        if self._shutting_down:
            return
        enabled = bool(enabled)
        changed = enabled != self.autonomous_enabled
        self.autonomous_enabled = enabled
        if changed:
            self.movement.set_enabled(enabled)
        if announce:
            self._show_message("autonomous_on" if enabled else "autonomous_off")
        self._refresh_panel()
        if changed:
            self.save_state()

    def toggle_autonomous(self) -> None:
        """Flip autonomous movement on or off."""
        self.set_autonomous(not self.autonomous_enabled)

    def reset_pet(self) -> None:
        """Restore a brand-new pet: default stats, counters, position and preferences."""
        if self._shutting_down:
            return
        self.stats.reset()
        self._sad_mode = False
        self._auto_sleeping = False
        self._reaction_state = None
        self.autonomous_enabled = True

        self.movement.set_interrupted(True)
        self.movement.set_enabled(True)
        self.window.set_sad(False)
        self.window.play_animation(AnimationState.IDLE)
        self.window.move(self._default_position())
        self._sync_movement_interruption()

        self._show_message("reset")
        self._refresh_panel()
        self.save_state()

    def _ensure_awake_for_interaction(self) -> None:
        """Interacting with a sleeping cat wakes it up first."""
        if self.stats.is_sleeping:
            self._wake_up(announce=False)

    # ------------------------------------------------------------------
    # Mouse interaction handlers
    # ------------------------------------------------------------------
    def _on_left_clicked(self) -> None:
        if self._shutting_down or self._dragging:
            return
        self._ensure_awake_for_interaction()
        self.stats.apply_petting()
        self._update_sad_mode()
        self._play_reaction(AnimationState.HAPPY)
        self._show_message("happy")
        self._refresh_panel()

    def _on_double_clicked(self) -> None:
        if self._shutting_down or self._dragging:
            return
        self._ensure_awake_for_interaction()
        self.stats.apply_petting(special=True)
        self._update_sad_mode()
        self._play_reaction(AnimationState.PLAYING)
        self._show_message("funny")
        self._refresh_panel()

    def _on_drag_started(self) -> None:
        if self._shutting_down:
            return
        self._dragging = True
        self._sync_movement_interruption()

    def _on_drag_finished(self) -> None:
        if self._shutting_down:
            return
        self._dragging = False
        self._sync_movement_interruption()
        self.save_state()

    # ------------------------------------------------------------------
    # Animation / movement coordination
    # ------------------------------------------------------------------
    def _sync_movement_interruption(self) -> None:
        interrupted = (
            self._dragging
            or self.stats.is_sleeping
            or self._reaction_state is not None
        )
        self.movement.set_interrupted(interrupted)

    def _play_reaction(self, state: AnimationState) -> None:
        """Play a one-shot animation and pause autonomous movement meanwhile."""
        if self.stats.is_sleeping or self._shutting_down:
            return
        self._reaction_state = state
        self.movement.set_interrupted(True)
        self.window.play_animation(state)
        self._refresh_panel()

    def _on_animation_finished(self, state_value: str) -> None:
        try:
            finished = AnimationState(state_value)
        except ValueError:
            return
        if finished is not self._reaction_state:
            return

        self._reaction_state = None
        if self.stats.is_sleeping:
            self._sync_movement_interruption()
            return

        self.window.play_animation(AnimationState.IDLE)
        if (
            not self._dragging
            and self.stats.energy <= config.AUTO_SLEEP_THRESHOLD
        ):
            self._enter_sleep(manual=False, announce=True)
            return
        self._sync_movement_interruption()
        self._refresh_panel()

    def _on_walk_started(self) -> None:
        if (
            self._shutting_down
            or self._dragging
            or self.stats.is_sleeping
            or self._reaction_state is not None
        ):
            return
        if self.window.animation_state == AnimationState.IDLE:
            self.window.play_animation(AnimationState.WALKING)

    def _on_walk_stopped(self) -> None:
        if self.window.animation_state != AnimationState.WALKING:
            return
        if self._reaction_state is not None or self.stats.is_sleeping:
            return  # the caller is about to play a reaction/sleeping animation
        self.window.play_animation(AnimationState.IDLE)

    def _on_direction_changed(self, direction: int) -> None:
        self.window.set_facing(direction)

    def _on_window_moved(self) -> None:
        if self.bubble.isVisible():
            self._position_bubble()

    def _on_window_close_requested(self) -> None:
        """Alt+F4 / window-manager close behaves like Exit Application."""
        if not self._shutting_down:
            self.exit_application()

    # ------------------------------------------------------------------
    # Sleep / wake / mood
    # ------------------------------------------------------------------
    def _enter_sleep(self, *, manual: bool, announce: bool = True) -> None:
        self.stats.start_sleep()
        self._auto_sleeping = not manual
        self._reaction_state = None
        self.movement.set_interrupted(True)
        self.window.play_animation(AnimationState.SLEEPING)
        if announce:
            self._show_message("sleeping")
        self._refresh_panel()

    def _wake_up(self, *, announce: bool = True) -> None:
        if not self.stats.is_sleeping:
            return
        self.stats.wake_up()
        self._auto_sleeping = False
        self._reaction_state = None
        self.window.play_animation(AnimationState.IDLE)
        self._update_sad_mode()
        if announce:
            self._show_message("wake")
        self._sync_movement_interruption()
        self._refresh_panel()

    def _update_sad_mode(self) -> bool:
        """Apply sad-mode hysteresis; return True when sad mode was just entered."""
        entered = False
        if not self._sad_mode and self.stats.happiness <= config.SAD_THRESHOLD:
            self._sad_mode = True
            entered = True
        elif self._sad_mode and self.stats.happiness >= config.SAD_RECOVERY_THRESHOLD:
            self._sad_mode = False
        self.window.set_sad(self._sad_mode)
        return entered

    # ------------------------------------------------------------------
    # Simulation timer
    # ------------------------------------------------------------------
    def _on_stats_tick(self) -> None:
        if self._shutting_down:
            return
        dt = self._stats_elapsed.restart() / 1000.0
        if dt <= 0.0:
            return
        dt = min(dt, 5.0)  # don't dump minutes of decay after a laptop sleep
        previous_hunger = self.stats.hunger
        previous_energy = self.stats.energy
        walking = (
            self.window.animation_state == AnimationState.WALKING
            and not self._dragging
        )
        self.stats.tick(dt, walking=walking)

        if self.stats.is_sleeping:
            if self._auto_sleeping and self.stats.energy >= config.STATS_MAX:
                self._wake_up(announce=True)
            else:
                self._refresh_panel()
            return

        if self._update_sad_mode():
            self._show_message("sad")

        if (
            not self._dragging
            and self._reaction_state is None
            and self.stats.energy <= config.AUTO_SLEEP_THRESHOLD
        ):
            self._enter_sleep(manual=False, announce=True)
            return

        if (
            self.stats.hunger >= config.HUNGER_THRESHOLD
            and previous_hunger < config.HUNGER_THRESHOLD
        ):
            self._show_message("hungry")
            if (
                not self._dragging
                and self._reaction_state is None
                and self.window.animation_state
                in (AnimationState.IDLE, AnimationState.WALKING)
            ):
                self._play_reaction(AnimationState.ANGRY)
        elif (
            self.stats.energy <= config.LOW_ENERGY_THRESHOLD
            and previous_energy > config.LOW_ENERGY_THRESHOLD
        ):
            self._show_message("sleepy")

        self._refresh_panel()

    # ------------------------------------------------------------------
    # Speech bubbles & idle chatter
    # ------------------------------------------------------------------
    def _pick_message(self, category: str) -> str:
        pool = config.SPEECH_MESSAGES.get(category) or config.SPEECH_MESSAGES["idle"]
        last = self._last_message_by_category.get(category)
        choices = [message for message in pool if message != last] or list(pool)
        choice = self._rng.choice(choices)
        self._last_message_by_category[category] = choice
        return choice

    def _show_message(
        self,
        category: str,
        *,
        text: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        message = text or self._pick_message(category)
        self._last_message = message
        self.bubble.show_message(message, duration_ms)
        self._position_bubble()

    def _schedule_chatter(self, *, initial: bool = False) -> None:
        if self._shutting_down:
            return
        if initial:
            delay = self._rng.uniform(7000, 11000)
        else:
            delay = self._rng.uniform(
                config.MIN_CHATTER_DELAY_MS, config.MAX_CHATTER_DELAY_MS
            )
        self._chatter_timer.start(int(delay))

    def _on_chatter_timer(self) -> None:
        if self._shutting_down:
            return
        self._chatter()
        self._schedule_chatter()

    def _chatter(self) -> None:
        """Occasionally say something appropriate to the cat's current mood."""
        if self._dragging or self._reaction_state is not None:
            return
        if self.stats.is_sleeping:
            if self._rng.random() < 0.75:
                self._show_message("sleeping")
            return

        if self.stats.hunger >= config.HUNGER_THRESHOLD:
            self._show_message("hungry")
        elif self.stats.energy <= config.LOW_ENERGY_THRESHOLD:
            self._show_message("sleepy")
        elif self._sad_mode:
            self._show_message("sad")
        elif (
            self.stats.happiness >= config.HAPPY_THRESHOLD
            and self._rng.random() < 0.45
            and self.window.animation_state != AnimationState.WALKING
        ):
            self._play_reaction(AnimationState.HAPPY)
            self._show_message("happy")
        else:
            self._show_message("idle")

    # ------------------------------------------------------------------
    # Persistence & shutdown
    # ------------------------------------------------------------------
    def build_save_data(self) -> dict[str, Any]:
        """Assemble the JSON-serializable snapshot written to disk."""
        position = self.window.pos()
        data: dict[str, Any] = self.stats.as_dict()
        data["position"] = {"x": int(position.x()), "y": int(position.y())}
        data["autonomous_enabled"] = bool(self.autonomous_enabled)
        return data

    def save_state(self) -> bool:
        """Persist the pet's state now; returns True when the write succeeded."""
        return self.storage.save(self.build_save_data())

    def _on_auto_save(self) -> None:
        if not self._shutting_down:
            self.save_state()

    def shutdown(self) -> None:
        """Save data, stop all timers and close every window (idempotent)."""
        if self._shutting_down:
            return
        self._shutting_down = True
        self.save_state()

        self._stats_timer.stop()
        self._auto_save_timer.stop()
        self._chatter_timer.stop()
        self.movement.shutdown()

        self.window.shutdown()
        self.bubble.shutdown()
        self.bubble.close()
        self.panel.close()
        self.window.close()

    def exit_application(self) -> None:
        """Save, close windows and ask Qt to leave the event loop."""
        self.shutdown()
        app = QCoreApplication.instance()
        if app is not None:
            app.quit()

