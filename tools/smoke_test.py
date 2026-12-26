"""Scripted end-to-end smoke test for Pixel Paws.

Usage (from the project root)::

    python tools/smoke_test.py

The script drives the real Qt event loop for about seven seconds using a
temporary data file, so it never touches ``data/pet_data.json``.  It verifies
startup, feeding/playing/petting reactions, speech bubbles, the statistics
panel, sleeping/waking, autonomous walking, preference persistence, graceful
exit and the saved JSON.

By default Qt's ``offscreen`` platform is used.  Set ``QT_QPA_PLATFORM=windows``
before running if you want to watch the cat on your actual desktop.
"""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import config  # noqa: E402
from animations import AnimationState  # noqa: E402
from main import create_application  # noqa: E402
from pet import PetController  # noqa: E402
from storage import PetStorage  # noqa: E402


class SmokeFailure(AssertionError):
    """Raised when a smoke-test expectation is not met."""


def check(condition: object, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


class SmokeRunner:
    """Timeline of scripted checks executed through QTimer callbacks."""

    def __init__(self, app: QApplication, controller: PetController, storage: PetStorage) -> None:
        self.app = app
        self.controller = controller
        self.storage = storage
        self.failures: list[str] = []
        self.finished = False
        self.walk_start_pos = None
        self.movement_observed = False
        self.expected_save: dict | None = None
        self._hard_timeout = QTimer()
        self._hard_timeout.setSingleShot(True)
        self._hard_timeout.timeout.connect(self._on_timeout)

    # ------------------------------------------------------------------
    # Harness
    # ------------------------------------------------------------------
    def start(self) -> None:
        self._hard_timeout.start(14_000)
        # (delay from start in ms, step function)
        timeline = [
            (40, self.step_startup),
            (300, self.step_feed),
            (1800, self.step_finish_eating_and_play),
            (3000, self.step_finish_playing_show_panel_and_click),
            (4100, self.step_happy_done_and_sleep),
            (4900, self.step_wake_and_close_panel),
            (5300, self.step_start_walk),
            (6400, self.step_finish_walk),
            (6550, self.step_toggle_autonomy),
            (6800, self.step_exit),
        ]
        for delay_ms, step in timeline:
            QTimer.singleShot(delay_ms, self._guard(step))

    def _guard(self, step):
        def run() -> None:
            if self.finished:
                return
            try:
                step()
            except Exception as exc:  # noqa: BLE001 - report every failure
                self.failures.append(f"{step.__name__}: {exc}")
                traceback.print_exc()
                self._abort()

        return run

    def _abort(self) -> None:
        if self.finished:
            return
        self.finished = True
        self._hard_timeout.stop()
        try:
            self.controller.shutdown()
        except Exception:  # noqa: BLE001 - best effort during failure
            traceback.print_exc()
        self.app.quit()

    def _on_timeout(self) -> None:
        if self.finished:
            return
        self.failures.append("Timed out waiting for the scripted timeline")
        self._abort()

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------
    def step_startup(self) -> None:
        c = self.controller
        area = QApplication.primaryScreen().availableGeometry()
        check(c.window.isVisible(), "pet window should be visible")
        check(area.contains(c.window.frameGeometry()), "pet should start inside the work area")
        check(c.window.animation_state is AnimationState.IDLE, "pet should start idle")
        check(c.window.animator.is_running, "idle animation timer should be running")
        check(not c.bubble.isVisible(), "speech bubble should start hidden")
        check(not c.panel.isVisible(), "statistics panel should start hidden")
        check(c._stats_timer.isActive() and c._auto_save_timer.isActive(), "core timers should run")

    def step_feed(self) -> None:
        c = self.controller
        c.feed_cat()
        check(c.window.animation_state is AnimationState.EATING, "feeding should play Eating")
        check(c.stats.feeding_count == 1, "feeding count should increment")
        check(c.last_message in config.SPEECH_MESSAGES["feed"], "feed bubble category mismatch")
        check(c.bubble.isVisible(), "feed bubble should be visible")
        check(c.bubble.text == c.last_message, "bubble should show the chosen message")
        check(c.movement.interrupted, "movement should pause during a reaction")
        check(c.panel.snapshot["state_label"] == "Eating", "panel should follow animation state")

    def step_finish_eating_and_play(self) -> None:
        c = self.controller
        check(c.window.animation_state is AnimationState.IDLE, "Eating should finish before playing")
        check(c.window.animator.is_running, "idle animation should resume after Eating")
        check(not c.movement.interrupted, "movement pause should end with the reaction")
        check(c.panel.snapshot["state_label"] == "Idle", "panel should report Idle")
        check(c.panel.snapshot["feeding_count"] == 1, "panel should show one feeding")

        c.play_with_cat()
        check(c.window.animation_state is AnimationState.PLAYING, "playing should play Playing")
        check(c.stats.playing_count == 1, "playing count should increment")
        check(c.last_message in config.SPEECH_MESSAGES["play"], "play bubble category mismatch")
        check(c.stats.energy < 75.0, "playing should cost energy")
        check(c.movement.interrupted, "movement should pause while playing")

    def step_finish_playing_show_panel_and_click(self) -> None:
        c = self.controller
        check(c.window.animation_state is AnimationState.IDLE, "Playing should finish")
        check(c.bubble.isVisible(), "speech bubble should auto-hide only after its delay")
        check(not c.movement.interrupted, "movement should resume after Playing")

        c.show_statistics()
        self.app.processEvents()
        check(c.panel.isVisible(), "statistics panel should open")
        check(c.panel.snapshot["playing_count"] == 1, "panel should show one play session")
        check(c.panel.snapshot["total_interactions"] >= 2, "panel should count interactions")
        check(c.panel.snapshot["state_label"] == "Idle", "panel should show Idle after playing")

        total_before = c.stats.total_interactions
        c.window.leftClicked.emit()
        check(c.window.animation_state is AnimationState.HAPPY, "left click should play Happy")
        check(c.stats.total_interactions == total_before + 1, "left click should count once")
        check(c.last_message in config.SPEECH_MESSAGES["happy"], "happy bubble mismatch")
        check(c.panel.snapshot["state_label"] == "Happy", "visible panel should refresh at once")

    def step_happy_done_and_sleep(self) -> None:
        c = self.controller
        check(c.window.animation_state is AnimationState.IDLE, "Happy should finish")
        check(c.panel.isVisible(), "statistics panel should still be open")
        check(c.panel.snapshot["state_label"] == "Idle", "panel should return to Idle")

        c.toggle_sleep()
        check(c.stats.is_sleeping, "cat should be asleep")
        check(c.window.animation_state is AnimationState.SLEEPING, "sleeping animation should play")
        check(c.last_message in config.SPEECH_MESSAGES["sleeping"], "sleep bubble mismatch")
        check(c.movement.interrupted, "movement should pause during sleep")
        check(c.panel.snapshot["state_label"] == "Sleeping", "panel should report Sleeping")

    def step_wake_and_close_panel(self) -> None:
        c = self.controller
        check(c.stats.is_sleeping, "manual sleep should persist until woken")
        c.toggle_sleep()
        check(not c.stats.is_sleeping, "second toggle should wake the cat")
        check(c.window.animation_state is AnimationState.IDLE, "cat should return to Idle on waking")
        check(c.last_message in config.SPEECH_MESSAGES["wake"], "wake bubble mismatch")
        check(not c.movement.interrupted, "movement should resume after waking")

        c.panel.close()
        self.app.processEvents()
        check(not c.panel.isVisible(), "closing the panel should only hide it")
        check(not c._shutting_down, "closing statistics must not stop the pet")
        check(c.window.isVisible(), "pet window should remain visible")
        check(c._stats_timer.isActive(), "simulation should keep running")

    def step_start_walk(self) -> None:
        c = self.controller
        movement = c.movement
        if movement.walking:  # a natural stroll may already be in progress
            movement._finish_walk()
        movement._start_walk()
        check(movement.walking, "autonomous walk should start")
        check(c.window.animation_state is AnimationState.WALKING, "walking animation should play")
        check(c.panel.snapshot["state_label"] == "Walking", "panel snapshot should update")
        self.walk_start_pos = c.window.pos()

    def step_finish_walk(self) -> None:
        c = self.controller
        check(c.movement.walking, "walk should still be active after about a second")
        check(c.window.animation_state is AnimationState.WALKING, "still walking")
        current = c.window.pos()
        moved = (current - self.walk_start_pos).manhattanLength()
        check(moved >= 10, f"expected the cat to move at least 10 px, moved {moved} px")
        self.movement_observed = True

        c.movement._finish_walk()
        c.movement._schedule_next()
        check(not c.movement.walking, "finish_walk should stop the walk")
        check(c.window.animation_state is AnimationState.IDLE, "idle should resume after walking")
        check(c.movement._decision_timer.isActive(), "a pause should be scheduled after walking")

    def step_toggle_autonomy(self) -> None:
        c = self.controller
        c.set_autonomous(False)
        check(c.autonomous_enabled is False, "preference should be off")
        check(c.movement.enabled is False, "movement controller should be disabled")
        check(not c.movement._decision_timer.isActive(), "disabled movement should not schedule")
        check(c.last_message in config.SPEECH_MESSAGES["autonomous_off"], "bubble mismatch")
        check(self.storage.load()["autonomous_enabled"] is False, "preference should save immediately")

    def step_exit(self) -> None:
        c = self.controller
        self.expected_save = c.build_save_data()
        self.finished = True
        self._hard_timeout.stop()
        c.exit_application()
        # app.quit() was requested; verification happens after app.exec() returns.

    # ------------------------------------------------------------------
    # Post-run verification
    # ------------------------------------------------------------------
    def verify(self) -> None:
        c = self.controller
        check(not self.failures, "; ".join(self.failures) or "a step failed")
        check(self.finished, "scripted timeline did not finish")
        check(self.movement_observed, "walking was not observed")
        check(c._shutting_down, "controller should be shut down")
        check(not c.window.isVisible(), "pet window should be hidden after exit")
        check(not c.bubble.isVisible(), "bubble should be hidden after exit")
        check(not c.panel.isVisible(), "panel should be hidden after exit")
        check(not c._stats_timer.isActive(), "stats timer should be stopped")
        check(not c._auto_save_timer.isActive(), "auto-save timer should be stopped")
        check(not c._chatter_timer.isActive(), "chatter timer should be stopped")
        check(not c.window.animator.is_running, "animation timer should be stopped")
        check(self.storage.path.is_file(), "data file should exist after exit")
        saved = self.storage.load()
        check(saved == self.expected_save, "saved file should match final controller data")
        check(saved["feeding_count"] == 1, "feeding count should be persisted")
        check(saved["playing_count"] == 1, "playing count should be persisted")
        check(saved["total_interactions"] >= 3, "interaction total should be persisted")
        check(saved["autonomous_enabled"] is False, "autonomous preference should be persisted")
        check(isinstance(saved["position"], dict) and saved["position"]["x"] is not None, "position should be saved")


def main() -> int:
    app = create_application([sys.argv[0]])
    print(f"Qt platform: {app.platformName()}")
    with tempfile.TemporaryDirectory(prefix="pixel-paws-smoke-") as tmp:
        storage = PetStorage(Path(tmp) / "data" / "pet_data.json")
        controller = PetController(storage=storage)
        runner = SmokeRunner(app, controller, storage)
        controller.show_pet()
        runner.start()
        app.exec()
        try:
            runner.verify()
        except SmokeFailure as exc:
            print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
            return 1
        saved = storage.load()
        print(
            "Final saved state: "
            f"hunger={saved['hunger']}, happiness={saved['happiness']}, energy={saved['energy']}, "
            f"interactions={saved['total_interactions']}, feeds={saved['feeding_count']}, "
            f"plays={saved['playing_count']}, autonomous={saved['autonomous_enabled']}"
        )
        print("SMOKE TEST PASSED")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
