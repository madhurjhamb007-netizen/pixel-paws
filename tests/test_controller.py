"""Integration tests for PetController (running on Qt's offscreen platform)."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import config
from animations import AnimationState
from pet import PetController
from pet_stats import PetCondition, PetStats
from storage import PetStorage


class StubRng:
    """Deterministic replacement for the controller's ``random.Random``."""

    def __init__(self, random_value: float = 0.5, choice_index: int = 0) -> None:
        self.random_value = random_value
        self.choice_index = choice_index

    def random(self) -> float:
        return self.random_value

    def uniform(self, low: float, high: float) -> float:
        return (low + high) / 2.0

    def choice(self, sequence):
        return sequence[self.choice_index % len(sequence)]


def _primary_area() -> QRect:
    return QApplication.primaryScreen().availableGeometry()


@pytest.fixture
def make_controller(qapp, tmp_path):
    created: list[PetController] = []
    counter = {"n": 0}

    def _make(saved: dict | None = None, storage: PetStorage | None = None) -> PetController:
        if storage is None:
            counter["n"] += 1
            storage = PetStorage(tmp_path / f"case{counter['n']}" / "data" / "pet_data.json")
        if saved is not None:
            assert storage.save(saved) is True
        controller = PetController(storage=storage)
        created.append(controller)
        return controller

    yield _make

    for controller in created:
        if not controller._shutting_down:
            controller.shutdown()
    qapp.processEvents()


def _finish_reaction(controller: PetController) -> None:
    """Pretend the current one-shot animation reached its last frame."""
    reaction = controller._reaction_state
    assert reaction is not None
    controller._on_animation_finished(reaction.value)


# ---------------------------------------------------------------------------
# Startup and loading
# ---------------------------------------------------------------------------
class TestStartup:
    def test_fresh_start_defaults_and_hidden_windows(self, make_controller, qapp):
        controller = make_controller()
        stats = controller.stats

        assert (stats.hunger, stats.happiness, stats.energy) == (25.0, 75.0, 80.0)
        assert stats.is_sleeping is False
        assert stats.condition is PetCondition.CONTENT
        assert stats.total_interactions == 0
        assert controller.autonomous_enabled is True

        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.window.animator.is_running is True
        assert controller.window.isVisible() is False
        assert controller.bubble.isVisible() is False
        assert controller.panel.isVisible() is False
        assert controller.last_message == ""

        assert controller._stats_timer.isActive()
        assert controller._stats_timer.interval() == config.STATS_TICK_MS == 1000
        assert controller._auto_save_timer.isActive()
        assert controller._auto_save_timer.interval() == config.AUTO_SAVE_MS == 15000
        assert controller._chatter_timer.isActive()
        assert controller._chatter_timer.isSingleShot()
        assert 7000 <= controller._chatter_timer.interval() <= 11000

        assert controller.movement.enabled is True
        assert controller.movement._decision_timer.isActive()

        # Pet starts inside the primary work area.
        area = _primary_area()
        geo = controller.window.frameGeometry()
        assert area.contains(geo), (area, geo)

        controller.show_pet()
        qapp.processEvents()
        assert controller.window.isVisible() is True
        assert controller.window.pos() == controller._default_position()

    def test_loads_saved_stats_counters_position_and_preference(self, make_controller):
        area = _primary_area()
        saved = {
            "hunger": 55.5,
            "happiness": 62.0,
            "energy": 71.25,
            "position": {"x": area.left() + 35, "y": area.top() + 45},
            "total_interactions": 11,
            "feeding_count": 4,
            "playing_count": 3,
            "autonomous_enabled": False,
        }
        controller = make_controller(saved)
        stats = controller.stats
        assert (stats.hunger, stats.happiness, stats.energy) == (55.5, 62.0, 71.25)
        assert (stats.total_interactions, stats.feeding_count, stats.playing_count) == (11, 4, 3)
        assert stats.is_sleeping is False
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.autonomous_enabled is False
        assert controller.movement.enabled is False
        assert controller.movement._decision_timer.isActive() is False
        assert controller.window.pos() == QPoint(area.left() + 35, area.top() + 45)
        assert controller.panel.snapshot["total_interactions"] == 11
        assert controller.panel.snapshot["state_label"] == "Idle"
        assert controller.panel.snapshot["condition_label"] == "Content"

    def test_out_of_screen_saved_position_falls_back_to_default(self, make_controller):
        controller = make_controller({"position": {"x": 99_000, "y": 99_000}})
        assert controller.window.pos() == controller._default_position()
        assert _primary_area().contains(controller.window.frameGeometry())

    def test_saved_position_is_clamped_into_work_area(self, make_controller):
        area = _primary_area()
        # The pet's top-left is slightly off-screen but its centre is still on-screen,
        # so the controller keeps the region and clamps the window fully inside.
        start = QPoint(area.left() - 20, area.top() - 20)
        controller = make_controller({"position": {"x": start.x(), "y": start.y()}})
        geo = controller.window.frameGeometry()
        assert area.contains(geo), (area, geo)


# ---------------------------------------------------------------------------
# Feed / play / click actions
# ---------------------------------------------------------------------------
class TestPettingActions:
    def test_feed_action_updates_stats_animation_bubble_and_panel(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 60.0
        controller.stats.happiness = 50.0

        controller.feed_cat()

        stats = controller.stats
        assert stats.hunger == 30.0
        assert stats.happiness == 55.0
        assert stats.feeding_count == 1
        assert stats.total_interactions == 1
        assert stats.energy == 80.0

        assert controller.window.animation_state is AnimationState.EATING
        assert controller.window.animator.is_running is True
        assert controller.window.animator.frame_index == 0
        assert controller.movement.interrupted is True
        assert controller.movement.walking is False
        assert controller.bubble.isVisible() is True
        assert controller.last_message in config.SPEECH_MESSAGES["feed"]
        assert controller.bubble.text == controller.last_message

        snapshot = controller.panel.snapshot
        assert snapshot["state_label"] == "Eating"
        assert snapshot["hunger"] == 30.0
        assert snapshot["happiness"] == 55.0
        assert snapshot["feeding_count"] == 1
        assert snapshot["total_interactions"] == 1

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller._reaction_state is None
        assert controller.movement.interrupted is False
        assert controller.movement.walking is False
        assert controller.movement._decision_timer.isActive()
        assert controller.panel.snapshot["state_label"] == "Idle"
        # The speech bubble stays until its own timer expires.
        assert controller.bubble.isVisible() is True
        assert controller.bubble.text in config.SPEECH_MESSAGES["feed"]

        # A duplicate/late finish signal for the old animation is ignored.
        hunger_before = stats.hunger
        controller._on_animation_finished("eating")
        assert controller.window.animation_state is AnimationState.IDLE
        assert stats.hunger == hunger_before

    def test_play_action_updates_stats_animation_bubble_and_panel(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.happiness = 80.0
        controller.stats.energy = 50.0

        controller.play_with_cat()

        stats = controller.stats
        assert stats.happiness == 95.0
        assert stats.energy == 42.0
        assert stats.playing_count == 1
        assert stats.total_interactions == 1
        assert controller.window.animation_state is AnimationState.PLAYING
        assert controller.movement.interrupted is True
        assert controller.last_message in config.SPEECH_MESSAGES["play"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Playing"
        assert controller.panel.snapshot["playing_count"] == 1
        assert controller.panel.snapshot["energy"] == 42.0

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()

    def test_left_click_happy_reaction(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.happiness = 60.0

        controller.window.leftClicked.emit()

        stats = controller.stats
        assert stats.happiness == 62.0
        assert stats.total_interactions == 1
        assert stats.feeding_count == 0
        assert stats.playing_count == 0
        assert controller.window.animation_state is AnimationState.HAPPY
        assert controller.window.animator.frame_index == 0
        assert controller._reaction_state is AnimationState.HAPPY
        assert controller.movement.interrupted is True
        assert controller.last_message in config.SPEECH_MESSAGES["happy"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Happy"
        assert controller.panel.snapshot["total_interactions"] == 1

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()

    def test_double_click_special_reaction(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.happiness = 60.0

        controller.window.doubleClicked.emit()

        stats = controller.stats
        assert stats.happiness == 63.0
        assert stats.total_interactions == 1
        assert controller.window.animation_state is AnimationState.PLAYING
        assert controller._reaction_state is AnimationState.PLAYING
        assert controller.movement.interrupted is True
        assert controller.last_message in config.SPEECH_MESSAGES["funny"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Playing"
        assert controller.panel.snapshot["total_interactions"] == 1

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False

    def test_click_during_another_reaction_switches_reaction(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.feed_cat()
        assert controller.window.animation_state is AnimationState.EATING

        controller.window.leftClicked.emit()
        assert controller.window.animation_state is AnimationState.HAPPY
        assert controller._reaction_state is AnimationState.HAPPY
        assert controller.stats.feeding_count == 1
        assert controller.stats.total_interactions == 2
        # A late signal for the replaced state must not end the new reaction.
        controller._on_animation_finished("eating")
        assert controller._reaction_state is AnimationState.HAPPY
        assert controller.window.animation_state is AnimationState.HAPPY
        assert controller.movement.interrupted is True

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False

    def test_interactions_are_ignored_after_shutdown(self, make_controller):
        controller = make_controller()
        controller.shutdown()
        controller.window.leftClicked.emit()
        controller.window.doubleClicked.emit()
        controller.feed_cat()
        controller.play_with_cat()
        controller.toggle_sleep()
        controller._on_stats_tick()
        assert controller.stats == PetStats()
        assert controller._last_message == ""


# ---------------------------------------------------------------------------
# Sleeping and waking
# ---------------------------------------------------------------------------
class TestSleeping:
    def test_manual_toggle_sleep_and_wake(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.energy = 40.0
        controller.stats.hunger = 20.0
        controller.stats.happiness = 70.0

        controller.toggle_sleep()

        stats = controller.stats
        assert stats.is_sleeping is True
        assert stats.total_interactions == 1
        assert controller.window.animation_state is AnimationState.SLEEPING
        assert controller.window.animator.is_running is True
        assert controller.window.animator._timer.interval() == 450
        assert controller.movement.interrupted is True
        assert controller.movement._decision_timer.isActive() is False
        assert controller.last_message in config.SPEECH_MESSAGES["sleeping"]
        assert controller.bubble.isVisible() is True
        assert controller.bubble.text == controller.last_message
        snapshot = controller.panel.snapshot
        assert snapshot["state_label"] == "Sleeping"
        assert snapshot["condition_label"] == "Sleeping"
        assert snapshot["total_interactions"] == 1

        QTest.qWait(25)
        controller._on_stats_tick()
        assert stats.is_sleeping is True
        assert stats.energy > 40.0
        assert stats.energy - 40.0 < 0.2  # roughly 1 energy per second
        assert stats.hunger > 20.0
        assert stats.hunger - 20.0 < 0.01  # half the normal hunger rate
        assert stats.happiness == 70.0
        assert controller.window.animation_state is AnimationState.SLEEPING
        # No new bubble is generated by the sleep tick itself.
        assert controller.bubble.text in config.SPEECH_MESSAGES["sleeping"]

        controller.toggle_sleep()
        assert stats.is_sleeping is False
        assert stats.total_interactions == 2
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()
        assert controller.last_message in config.SPEECH_MESSAGES["wake"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Idle"
        assert controller.panel.snapshot["condition_label"] == "Content"

    def test_manual_sleep_stays_asleep_even_at_full_energy(self, make_controller, qapp):
        controller = make_controller()
        controller.toggle_sleep()
        controller.stats.energy = 100.0
        QTest.qWait(20)
        controller._on_stats_tick()
        assert controller.stats.is_sleeping is True
        assert controller._auto_sleeping is False
        assert controller.window.animation_state is AnimationState.SLEEPING

    def test_auto_sleep_on_low_energy_and_auto_wake_at_full_energy(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        stats = controller.stats
        stats.energy = 9.5
        stats.hunger = 20.0
        stats.happiness = 70.0

        QTest.qWait(25)
        controller._on_stats_tick()

        assert stats.is_sleeping is True
        assert controller._auto_sleeping is True
        assert stats.energy < 9.5
        assert controller.window.animation_state is AnimationState.SLEEPING
        assert controller.movement.interrupted is True
        assert controller.movement._decision_timer.isActive() is False
        assert controller.last_message in config.SPEECH_MESSAGES["sleeping"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Sleeping"

        # Just below full: still sleeping after one tick.
        stats.energy = 99.5
        QTest.qWait(25)
        controller._on_stats_tick()
        assert stats.is_sleeping is True
        assert controller.window.animation_state is AnimationState.SLEEPING

        # Reaching 100 energy wakes the cat automatically, announces it and
        # resumes the autonomous-movement schedule.
        stats.energy = 99.99
        QTest.qWait(30)
        controller._on_stats_tick()
        assert stats.energy == 100.0
        assert stats.is_sleeping is False
        assert controller._auto_sleeping is False
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()
        assert controller.last_message in config.SPEECH_MESSAGES["wake"]
        assert controller.bubble.text == controller.last_message
        assert controller.panel.snapshot["state_label"] == "Idle"

    def test_auto_sleep_stops_an_ongoing_walk(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.movement._start_walk()
        assert controller.window.animation_state is AnimationState.WALKING
        assert controller.movement.walking is True
        controller.stats.energy = 9.8
        controller.stats.hunger = 20.0
        controller.stats.happiness = 70.0

        QTest.qWait(20)
        controller._on_stats_tick()

        assert controller.stats.is_sleeping is True
        assert controller.movement.walking is False
        assert controller.movement.interrupted is True
        assert controller.window.animation_state is AnimationState.SLEEPING
        assert controller.bubble.text in config.SPEECH_MESSAGES["sleeping"]

    def test_play_that_drains_energy_triggers_sleep_after_animation(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.energy = 17.0

        controller.play_with_cat()
        assert controller.stats.energy == 9.0
        assert controller.stats.is_sleeping is False
        assert controller.window.animation_state is AnimationState.PLAYING

        _finish_reaction(controller)
        assert controller.stats.is_sleeping is True
        assert controller._auto_sleeping is True
        assert controller.window.animation_state is AnimationState.SLEEPING
        assert controller.movement.interrupted is True
        assert controller.last_message in config.SPEECH_MESSAGES["sleeping"]
        assert controller.panel.snapshot["state_label"] == "Sleeping"

    def test_feeding_a_sleeping_cat_wakes_it_first(self, make_controller, qapp):
        controller = make_controller()
        controller.toggle_sleep()
        assert controller.stats.is_sleeping is True
        assert controller.stats.total_interactions == 1

        controller.feed_cat()

        stats = controller.stats
        assert stats.is_sleeping is False
        assert controller._auto_sleeping is False
        assert stats.hunger == 0.0
        assert stats.happiness == 80.0
        assert stats.feeding_count == 1
        assert stats.total_interactions == 2
        assert controller.window.animation_state is AnimationState.EATING
        assert controller._reaction_state is AnimationState.EATING
        assert controller.last_message in config.SPEECH_MESSAGES["feed"]
        assert controller.panel.snapshot["state_label"] == "Eating"

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()

    def test_clicking_a_sleeping_cat_wakes_it_and_pets_it(self, make_controller, qapp):
        controller = make_controller()
        controller.toggle_sleep()
        controller.window.leftClicked.emit()
        assert controller.stats.is_sleeping is False
        assert controller.stats.happiness == 77.0
        assert controller.stats.total_interactions == 2
        assert controller.window.animation_state is AnimationState.HAPPY
        assert controller.last_message in config.SPEECH_MESSAGES["happy"]
        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False

    def test_manual_sleep_interrupts_an_ongoing_walk(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.movement._start_walk()
        assert controller.window.animation_state is AnimationState.WALKING

        controller.toggle_sleep()

        assert controller.movement.walking is False
        assert controller.movement.interrupted is True
        assert controller.window.animation_state is AnimationState.SLEEPING
        assert controller.stats.is_sleeping is True


# ---------------------------------------------------------------------------
# Simulation ticks, moods and automatic reactions
# ---------------------------------------------------------------------------
class TestSimulationTicks:
    def test_awake_tick_advances_stats_and_panel(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        stats = controller.stats
        stats.hunger = 30.0
        stats.happiness = 70.0
        stats.energy = 70.0

        QTest.qWait(40)
        controller._on_stats_tick()

        assert stats.hunger > 30.0
        assert stats.happiness < 70.0
        assert stats.energy < 70.0
        assert stats.is_sleeping is False
        snapshot = controller.panel.snapshot
        assert snapshot["hunger"] == round(stats.hunger, 2)
        assert snapshot["happiness"] == round(stats.happiness, 2)
        assert snapshot["energy"] == round(stats.energy, 2)
        assert snapshot["state_label"] == "Idle"
        assert controller.bubble.isVisible() is False

    def test_hunger_crossing_triggers_bubble_and_angry_reaction(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = config.HUNGER_THRESHOLD - 0.001
        controller.stats.happiness = 60.0
        controller.stats.energy = 80.0

        QTest.qWait(40)
        controller._on_stats_tick()

        assert controller.stats.hunger >= config.HUNGER_THRESHOLD
        assert controller.last_message in config.SPEECH_MESSAGES["hungry"]
        assert controller.bubble.text == controller.last_message
        assert controller.window.animation_state is AnimationState.ANGRY
        assert controller._reaction_state is AnimationState.ANGRY
        assert controller.movement.interrupted is True
        assert controller.panel.snapshot["state_label"] == "Angry"
        assert controller.panel.snapshot["condition_label"] == "Hungry"

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False
        # Already-hungry ticks do not re-trigger the reaction.
        QTest.qWait(15)
        controller._on_stats_tick()
        assert controller._reaction_state is None
        assert controller.window.animation_state is AnimationState.IDLE

    def test_low_energy_crossing_shows_sleepy_message(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 20.0
        controller.stats.happiness = 70.0
        controller.stats.energy = 25.001

        QTest.qWait(50)
        controller._on_stats_tick()

        assert controller.stats.energy <= config.LOW_ENERGY_THRESHOLD
        assert controller.stats.energy > config.AUTO_SLEEP_THRESHOLD
        assert controller.stats.is_sleeping is False
        assert controller.last_message in config.SPEECH_MESSAGES["sleepy"]
        assert controller.bubble.text == controller.last_message
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller._reaction_state is None
        assert controller.panel.snapshot["condition_label"] == "Sleepy"

    def test_sad_mode_uses_hysteresis_and_controls_tear_overlay(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        stats = controller.stats
        stats.hunger = 20.0
        stats.energy = 80.0
        stats.happiness = 30.0  # exactly on the sad boundary

        QTest.qWait(20)
        controller._on_stats_tick()
        assert stats.happiness < config.SAD_THRESHOLD
        assert controller._sad_mode is True
        assert controller.window._sad is True
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.last_message in config.SPEECH_MESSAGES["sad"]
        assert controller.panel.snapshot["condition_label"] == "Sad"
        first_sad_message = controller.last_message

        # Recovering a little is not enough: sad mode holds until 45.
        stats.happiness = 40.0
        QTest.qWait(20)
        controller._on_stats_tick()
        assert controller._sad_mode is True
        assert controller.window._sad is True
        assert controller.panel.snapshot["condition_label"] == "Sad"
        assert controller.last_message == first_sad_message

        # Crossing the recovery threshold clears sad mode and the tear.
        stats.happiness = 46.0
        QTest.qWait(20)
        controller._on_stats_tick()
        assert controller._sad_mode is False
        assert controller.window._sad is False
        assert controller.panel.snapshot["condition_label"] == "Content"

    def test_feeding_above_recovery_threshold_can_clear_sad_mode(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 40.0
        controller.stats.happiness = 42.0
        # Force the sad flag on with a tick below 30 first.
        controller.stats.happiness = 29.0
        QTest.qWait(15)
        controller._on_stats_tick()
        assert controller._sad_mode is True
        controller.stats.hunger = 40.0
        controller.stats.happiness = 42.0  # feeding adds +5 -> 47 >= 45
        controller.feed_cat()
        assert controller._sad_mode is False
        assert controller.window._sad is False
        assert controller.stats.happiness == 47.0
        assert controller.window.animation_state is AnimationState.EATING


# ---------------------------------------------------------------------------
# Autonomous movement coordination
# ---------------------------------------------------------------------------
class TestMovementCoordination:
    def test_walk_signals_drive_walking_animation_and_facing(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()

        controller.movement._start_walk()
        assert controller.movement.walking is True
        assert controller.window.animation_state is AnimationState.WALKING
        assert controller.panel.snapshot["state_label"] == "Walking"

        controller.movement._set_direction(-1)
        assert controller.window._facing == -1
        controller.movement._set_direction(1)
        assert controller.window._facing == 1

        controller.movement._finish_walk()
        controller.movement._schedule_next()  # what _walk_tick does after a walk expires
        assert controller.movement.walking is False
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement._decision_timer.isActive()
        assert controller.panel.snapshot["state_label"] == "Idle"

    def test_toggle_autonomous_stops_walking_and_persists_preference(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.movement._start_walk()
        assert controller.window.animation_state is AnimationState.WALKING

        controller.toggle_autonomous()

        assert controller.autonomous_enabled is False
        assert controller.movement.enabled is False
        assert controller.movement.walking is False
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive() is False
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.last_message in config.SPEECH_MESSAGES["autonomous_off"]
        assert controller.panel.snapshot["total_interactions"] == 0
        saved = controller.storage.load()
        assert saved["autonomous_enabled"] is False

        controller.toggle_autonomous()
        assert controller.autonomous_enabled is True
        assert controller.movement.enabled is True
        assert controller.movement._decision_timer.isActive()
        assert controller.last_message in config.SPEECH_MESSAGES["autonomous_on"]
        assert controller.storage.load()["autonomous_enabled"] is True

    def test_drag_pauses_movement_and_suppresses_click_reactions(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.movement._start_walk()
        assert controller.window.animation_state is AnimationState.WALKING

        controller.window.dragStarted.emit()
        assert controller._dragging is True
        assert controller.movement.walking is False
        assert controller.movement.interrupted is True
        assert controller.movement._decision_timer.isActive() is False
        assert controller.window.animation_state is AnimationState.IDLE

        # Click signals arriving mid-drag are ignored.
        controller.window.leftClicked.emit()
        controller.window.doubleClicked.emit()
        assert controller.stats.total_interactions == 0
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.bubble.isVisible() is False

        controller.window.dragFinished.emit()
        assert controller._dragging is False
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()
        assert controller.storage.path.is_file()

    def test_drag_does_not_override_active_reaction_interruption(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.feed_cat()
        assert controller._reaction_state is AnimationState.EATING
        controller.window.dragStarted.emit()
        assert controller._dragging is True
        controller.window.dragFinished.emit()
        assert controller._dragging is False
        assert controller.movement.interrupted is True  # reaction still running
        assert controller.movement._decision_timer.isActive() is False
        _finish_reaction(controller)
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()

    def test_reset_pet_restores_defaults_position_and_autonomy(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        area = _primary_area()
        controller.feed_cat()
        _finish_reaction(controller)
        controller.play_with_cat()
        _finish_reaction(controller)
        controller.toggle_autonomous()  # now off
        controller.toggle_sleep()
        controller.stats.energy = 3.0
        controller.stats.happiness = 5.0
        controller.window.move(area.left() + 10, area.top() + 10)
        qapp.processEvents()
        assert controller.stats != PetStats()
        assert controller.autonomous_enabled is False

        controller.reset_pet()

        assert controller.stats == PetStats()
        assert controller.stats.condition is PetCondition.CONTENT
        assert controller.autonomous_enabled is True
        assert controller.movement.enabled is True
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive()
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.window.animator.is_running is True
        assert controller.window._sad is False
        assert controller.window.pos() == controller._default_position()
        assert controller.last_message in config.SPEECH_MESSAGES["reset"]
        assert controller.bubble.text == controller.last_message
        snapshot = controller.panel.snapshot
        assert snapshot["hunger"] == 25.0
        assert snapshot["happiness"] == 75.0
        assert snapshot["energy"] == 80.0
        assert snapshot["state_label"] == "Idle"
        assert snapshot["condition_label"] == "Content"
        assert snapshot["total_interactions"] == 0
        assert snapshot["feeding_count"] == 0
        assert snapshot["playing_count"] == 0
        saved = controller.storage.load()
        assert saved["hunger"] == 25.0
        assert saved["happiness"] == 75.0
        assert saved["energy"] == 80.0
        assert saved["total_interactions"] == 0
        assert saved["autonomous_enabled"] is True
        assert saved["position"] == {
            "x": controller.window.pos().x(),
            "y": controller.window.pos().y(),
        }


# ---------------------------------------------------------------------------
# Speech bubbles and chatter
# ---------------------------------------------------------------------------
class TestSpeechAndChatter:
    def test_chatter_sleeping(self, make_controller):
        controller = make_controller()
        controller.toggle_sleep()
        assert controller.stats.is_sleeping is True

        controller.bubble.dismiss()
        controller._last_message = ""
        controller._rng = StubRng(random_value=0.1)
        controller._chatter()
        assert controller.last_message in config.SPEECH_MESSAGES["sleeping"]
        assert controller.bubble.isVisible() is True
        assert controller.bubble.text == controller.last_message

        controller.bubble.dismiss()
        controller._last_message = ""
        controller._rng = StubRng(random_value=0.9)
        controller._chatter()
        assert controller.last_message == ""
        assert controller.bubble.isVisible() is False

    def test_chatter_context_priorities(self, make_controller):
        controller = make_controller()
        controller._rng = StubRng(random_value=0.9)
        stats = controller.stats
        stats.hunger = 20.0
        stats.energy = 70.0
        stats.happiness = 60.0

        stats.hunger = config.HUNGER_THRESHOLD
        stats.energy = 10.0  # sleepy low as well: hunger wins
        controller._chatter()
        assert controller.last_message in config.SPEECH_MESSAGES["hungry"]
        assert controller._reaction_state is None

        stats.hunger = 20.0
        stats.energy = config.LOW_ENERGY_THRESHOLD
        stats.happiness = 10.0  # very sad as well: low energy wins over sad
        controller._chatter()
        assert controller.last_message in config.SPEECH_MESSAGES["sleepy"]

        stats.energy = 70.0
        stats.happiness = config.SAD_THRESHOLD
        controller._update_sad_mode()
        controller._chatter()
        assert controller.last_message in config.SPEECH_MESSAGES["sad"]

        controller._rng = StubRng(random_value=0.9)  # no random happy reaction
        controller._sad_mode = False
        controller.window.set_sad(False)
        stats.happiness = config.HAPPY_THRESHOLD
        controller._chatter()
        assert controller.last_message in config.SPEECH_MESSAGES["idle"]

    def test_chatter_happy_reaction_when_idle(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 20.0
        controller.stats.energy = 70.0
        controller.stats.happiness = 90.0
        controller._rng = StubRng(random_value=0.1)

        controller._chatter()

        assert controller.last_message in config.SPEECH_MESSAGES["happy"]
        assert controller.bubble.text == controller.last_message
        assert controller.window.animation_state is AnimationState.HAPPY
        assert controller._reaction_state is AnimationState.HAPPY
        assert controller.movement.interrupted is True
        assert controller.panel.snapshot["state_label"] == "Happy"

        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE
        assert controller.movement.interrupted is False

    def test_chatter_does_not_interrupt_walking_cat_for_happy_reaction(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 20.0
        controller.stats.energy = 70.0
        controller.stats.happiness = 90.0
        controller._rng = StubRng(random_value=0.1)
        controller.movement._start_walk()
        assert controller.window.animation_state is AnimationState.WALKING

        controller._chatter()

        assert controller.window.animation_state is AnimationState.WALKING
        assert controller._reaction_state is None
        assert controller.movement.walking is True
        assert controller.last_message in config.SPEECH_MESSAGES["idle"]
        assert controller.bubble.text == controller.last_message

    def test_chatter_is_silent_during_reaction_or_drag(self, make_controller):
        controller = make_controller()
        controller._rng = StubRng(random_value=0.9)
        controller.stats.hunger = 20.0
        controller.stats.energy = 70.0
        controller.stats.happiness = 60.0

        controller.feed_cat()
        feed_message = controller.last_message
        controller._chatter()
        assert controller.last_message == feed_message
        assert controller.bubble.text == feed_message
        _finish_reaction(controller)

        controller.bubble.dismiss()
        controller._last_message = ""
        controller._dragging = True
        controller._chatter()
        assert controller.last_message == ""
        assert controller.bubble.isVisible() is False
        controller._dragging = False

    def test_chatter_timer_reschedules_and_speaks(self, make_controller):
        controller = make_controller()
        initial_interval = controller._chatter_timer.interval()
        assert 7000 <= initial_interval <= 11000
        controller._rng = StubRng(random_value=0.9)
        controller.stats.hunger = 20.0
        controller.stats.energy = 70.0
        controller.stats.happiness = 60.0

        controller._on_chatter_timer()

        assert controller.last_message in config.SPEECH_MESSAGES["idle"]
        assert controller.bubble.isVisible() is True
        assert controller._chatter_timer.isActive()
        expected_next = int((config.MIN_CHATTER_DELAY_MS + config.MAX_CHATTER_DELAY_MS) / 2)
        assert controller._chatter_timer.interval() == expected_next

    def test_speech_bubble_repositions_with_pet_and_stays_on_screen(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        area = _primary_area()

        # Near the top-left corner: no room above, so the bubble flips below and
        # its tail points upward.
        controller.window.move(area.topLeft())
        qapp.processEvents()
        controller.window.leftClicked.emit()
        bubble = controller.bubble
        assert bubble.isVisible() is True
        assert bubble.tail_up is True
        geo = bubble.frameGeometry()
        assert geo.left() >= area.left()
        assert geo.top() >= area.top()
        assert geo.right() <= area.right()
        assert geo.bottom() <= area.bottom()
        pet_geo = controller.window.frameGeometry()
        # Bubble sits below the pet's top, overlapping it slightly via the tail.
        assert geo.top() >= pet_geo.bottom() - 12
        _finish_reaction(controller)

        # Near the bottom-right corner: plenty of room above -> normal tail down.
        target = QPoint(
            area.right() - controller.window.width() + 1,
            area.bottom() - controller.window.height() + 1,
        )
        controller.window.move(target)
        qapp.processEvents()
        assert bubble.isVisible() is True
        assert bubble.tail_up is False
        geo = bubble.frameGeometry()
        assert geo.left() >= area.left()
        assert geo.top() >= area.top()
        assert geo.right() <= area.right()
        assert geo.bottom() <= area.bottom()
        assert geo.top() < controller.window.frameGeometry().top()


# ---------------------------------------------------------------------------
# Panel, menus, persistence and shutdown
# ---------------------------------------------------------------------------
class TestPanelAndMenu:
    def test_show_statistics_is_current_and_closing_it_does_not_stop_pet(self, make_controller, qapp, tmp_path):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        area = _primary_area()

        controller.show_statistics()
        qapp.processEvents()
        assert controller.panel.isVisible() is True
        geo = controller.panel.frameGeometry()
        assert area.contains(geo), (area, geo)
        assert controller.panel.snapshot["state_label"] == "Idle"
        assert controller.panel.snapshot["condition_label"] == "Content"
        assert controller.panel.snapshot["hunger"] == 25.0
        assert controller.panel.snapshot["happiness"] == 75.0
        assert controller.panel.snapshot["energy"] == 80.0
        assert controller.panel.snapshot["total_interactions"] == 0

        # Actions update the visible panel immediately.
        controller.feed_cat()
        snapshot = controller.panel.snapshot
        assert snapshot["state_label"] == "Eating"
        assert snapshot["feeding_count"] == 1
        assert snapshot["total_interactions"] == 1
        assert snapshot["hunger"] == 0.0
        assert controller.panel.isVisible() is True

        closed: list[int] = []
        controller.panel.closed.connect(lambda: closed.append(1))
        controller.panel.close()
        qapp.processEvents()
        assert controller.panel.isVisible() is False
        assert closed == [1]
        assert controller._shutting_down is False
        assert controller.window.isVisible() is True
        assert controller._stats_timer.isActive()
        assert controller._auto_save_timer.isActive()
        _finish_reaction(controller)
        assert controller.window.animation_state is AnimationState.IDLE

        # It can be opened again and shows fresh data.
        controller.show_statistics()
        qapp.processEvents()
        assert controller.panel.isVisible() is True
        assert controller.panel.snapshot["state_label"] == "Idle"
        assert controller.panel.snapshot["feeding_count"] == 1

    def test_context_menu_structure_and_dispatch(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()

        menu, actions = controller._build_context_menu()
        labels = [action.text() for action in menu.actions() if not action.isSeparator()]
        assert labels == [
            "Feed Cat",
            "Play With Cat",
            "Let Cat Sleep",
            "Show Statistics",
            "Toggle Autonomous Movement",
            "Reset Pet",
            "Exit Application",
        ]
        assert list(actions) == ["feed", "play", "sleep", "statistics", "autonomous", "reset", "exit"]
        assert actions["autonomous"].isCheckable() is True
        assert actions["autonomous"].isChecked() is True
        separators = [action for action in menu.actions() if action.isSeparator()]
        assert len(separators) == 1
        menu.deleteLater()

        controller.toggle_sleep()
        wait_menu, wait_actions = controller._build_context_menu()
        assert wait_actions["sleep"].text() == "Wake Cat Up"
        wait_menu.deleteLater()

        controller._handle_menu_action("statistics")
        qapp.processEvents()
        assert controller.panel.isVisible() is True
        controller._handle_menu_action("unknown-action")  # ignored
        assert controller.stats.is_sleeping is True
        controller._handle_menu_action("sleep")
        assert controller.stats.is_sleeping is False
        controller._handle_menu_action("autonomous")
        assert controller.autonomous_enabled is False
        menu2, actions2 = controller._build_context_menu()
        assert actions2["autonomous"].isChecked() is False
        menu2.deleteLater()


class TestPersistenceAndShutdown:
    def test_auto_save_timer_and_manual_save(self, make_controller, qapp):
        controller = make_controller()
        assert controller._auto_save_timer.isActive()
        assert controller._auto_save_timer.interval() == 15_000
        controller.stats.hunger = 42.5
        controller.stats.happiness = 51.25
        controller.stats.feeding_count = 3
        controller.stats.total_interactions = 7

        controller._on_auto_save()

        saved = controller.storage.load()
        assert saved == controller.build_save_data()
        assert saved["hunger"] == 42.5
        assert saved["happiness"] == 51.25
        assert saved["feeding_count"] == 3
        assert saved["total_interactions"] == 7
        assert saved["position"] == {
            "x": controller.window.pos().x(),
            "y": controller.window.pos().y(),
        }

    def test_state_round_trip_between_sessions(self, make_controller, qapp):
        area = _primary_area()
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.set_autonomous(False)  # persists immediately
        target = QPoint(area.left() + 20, area.top() + 30)
        controller.window.move(target)
        qapp.processEvents()
        controller.feed_cat()
        controller.window.leftClicked.emit()
        controller.toggle_sleep()

        expected = controller.build_save_data()
        assert expected["position"] == {"x": target.x(), "y": target.y()}
        assert expected["autonomous_enabled"] is False
        assert "is_sleeping" not in expected
        assert controller.save_state() is True

        raw = json.loads(controller.storage.path.read_text(encoding="utf-8"))
        assert set(raw) == set(config.DEFAULT_SAVED_STATE)
        assert raw == expected

        restored = make_controller(storage=controller.storage)
        assert restored.stats.is_sleeping is False
        assert restored.stats.as_dict() == controller.stats.as_dict()
        assert restored.stats.condition is not PetCondition.SLEEPING
        assert restored.autonomous_enabled is False
        assert restored.movement.enabled is False
        assert restored.window.pos() == target
        assert restored.window.animation_state is AnimationState.IDLE
        assert restored.window.animator.is_running is True
        assert restored.bubble.isVisible() is False
        assert restored.panel.isVisible() is False
        assert restored.panel.snapshot["total_interactions"] == controller.stats.total_interactions
        assert restored.panel.snapshot["feeding_count"] == controller.stats.feeding_count
        assert restored.panel.snapshot["playing_count"] == controller.stats.playing_count

    def test_shutdown_saves_stops_timers_and_closes_windows(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        controller.show_statistics()
        qapp.processEvents()
        controller.window.leftClicked.emit()
        _finish_reaction(controller)
        controller._on_chatter_timer()  # ensure the bubble is visible
        qapp.processEvents()
        controller.stats.hunger = 44.0
        controller.stats.total_interactions = 5
        controller.stats.feeding_count = 2
        controller.stats.playing_count = 1
        qapp.processEvents()
        expected = controller.build_save_data()

        controller.shutdown()

        assert controller._shutting_down is True
        assert controller.bubble.isVisible() is False
        assert controller.panel.isVisible() is False
        assert controller.window.isVisible() is False
        assert controller._stats_timer.isActive() is False
        assert controller._auto_save_timer.isActive() is False
        assert controller._chatter_timer.isActive() is False
        assert controller.movement._decision_timer.isActive() is False
        assert controller.movement._walk_timer.isActive() is False
        assert controller.movement.walking is False
        assert controller.window.animator.is_running is False
        assert controller.storage.path.is_file()
        assert controller.storage.load() == expected

        # Idempotent: calling shutdown again is safe and changes nothing.
        controller.shutdown()
        assert controller.storage.load() == expected

    def test_exit_application_saves_and_stops(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.window.leftClicked.emit()
        _finish_reaction(controller)
        expected = controller.build_save_data()

        controller.exit_application()

        assert controller._shutting_down is True
        assert controller.window.isVisible() is False
        assert controller.bubble.isVisible() is False
        assert controller._stats_timer.isActive() is False
        assert controller._auto_save_timer.isActive() is False
        assert controller.storage.path.is_file()
        assert controller.storage.load() == expected
        # Calling it again is harmless.
        controller.exit_application()

    def test_closing_pet_window_requests_clean_exit(self, make_controller, qapp):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.stats.hunger = 33.0
        qapp.processEvents()

        controller.window.close()
        qapp.processEvents()

        assert controller._shutting_down is True
        assert controller.window.isVisible() is False
        assert controller._stats_timer.isActive() is False
        assert controller._auto_save_timer.isActive() is False
        assert controller.storage.path.is_file()
        assert controller.storage.load()["hunger"] == 33.0

    def test_autonomous_off_preference_is_remembered_without_restarting_timers(
        self, make_controller, qapp
    ):
        controller = make_controller()
        controller.show_pet()
        qapp.processEvents()
        controller.set_autonomous(False, announce=False)
        assert controller.autonomous_enabled is False
        assert controller.movement.enabled is False
        assert controller.last_message == ""
        # Feeding still works with autonomous movement disabled and does not
        # accidentally resume the movement scheduler.
        controller.feed_cat()
        assert controller.movement.interrupted is True
        _finish_reaction(controller)
        assert controller.movement.interrupted is False
        assert controller.movement._decision_timer.isActive() is False
        assert controller.storage.load()["autonomous_enabled"] is False
