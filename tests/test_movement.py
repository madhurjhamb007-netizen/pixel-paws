"""Tests for the autonomous horizontal movement controller."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect

import config
from movement import MovementController


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class StubRng:
    """Deterministic RNG returning the midpoint of every range."""

    def __init__(self, random_value: float = 0.5) -> None:
        self.random_value = random_value

    def uniform(self, low: float, high: float) -> float:
        return (low + high) / 2.0

    def random(self) -> float:
        return self.random_value


class FakeDesktop:
    """Mutable stand-in for the pet window and its screen work area."""

    def __init__(self, pos: tuple[int, int] = (100, 100), bounds: tuple[int, int, int, int] = (0, 0, 800, 600)) -> None:
        self.pos = QPoint(*pos)
        self.bounds = QRect(*bounds)
        self.moves: list[tuple[int, int]] = []

    def get_position(self) -> QPoint:
        return QPoint(self.pos)

    def get_bounds(self) -> QRect:
        return QRect(self.bounds)

    def move_to(self, x: int, y: int) -> None:
        self.moves.append((x, y))
        self.pos = QPoint(x, y)


@pytest.fixture
def factory(qapp):
    created: list[MovementController] = []

    def make(
        desktop: FakeDesktop | None = None,
        *,
        enabled: bool = True,
        direction: int = 1,
        rng: StubRng | None = None,
        clock: FakeClock | None = None,
    ) -> tuple[MovementController, FakeDesktop, FakeClock]:
        desktop = desktop or FakeDesktop()
        clock = clock or FakeClock()
        controller = MovementController(
            desktop.get_position,
            desktop.get_bounds,
            desktop.move_to,
            enabled=enabled,
            direction=direction,
            rng=rng or StubRng(),
            clock=clock,
            parent=qapp,
        )
        created.append(controller)
        return controller, desktop, clock

    yield make
    for controller in created:
        controller.shutdown()


def _begin(controller: MovementController, clock: FakeClock) -> None:
    """Start a walk and synchronise the controller's clock baseline."""
    clock.advance(10.0)  # the decision timer should have fired by now
    controller._start_walk()


class TestScheduling:
    def test_enabled_controller_schedules_initial_pause(self, factory):
        controller, desktop, _clock = factory()
        assert controller.enabled is True
        assert controller.direction == 1
        assert controller.walking is False
        assert controller.interrupted is False
        assert controller._decision_timer.isActive()
        assert controller._decision_timer.isSingleShot()
        # StubRng picks the midpoint of the comfortable 1.5-3.2 s startup pause.
        assert controller._decision_timer.interval() == int((1500 + 3200) / 2)
        assert not desktop.moves

    def test_disabled_controller_does_not_schedule(self, factory):
        controller, _desktop, _clock = factory(enabled=False)
        assert controller.enabled is False
        assert not controller._decision_timer.isActive()
        controller._start_walk()
        assert controller.walking is False

    def test_direction_argument_sets_initial_heading(self, factory):
        right, _d1, _c1 = factory(direction=1)
        left, _d2, _c2 = factory(direction=-1)
        assert right.direction == 1
        assert left.direction == -1

    def test_next_pause_uses_configured_range(self, factory):
        controller, _desktop, clock = factory()
        _begin(controller, clock)
        controller._finish_walk()
        controller._schedule_next()
        expected = int((config.MIN_WALK_PAUSE_MS + config.MAX_WALK_PAUSE_MS) / 2)
        assert controller._decision_timer.isActive()
        assert controller._decision_timer.interval() == expected


class TestStartingAndStopping:
    def test_start_walk_configures_speed_duration_and_timers(self, factory):
        controller, _desktop, clock = factory()
        started: list[bool] = []
        direction_events: list[int] = []
        controller.walkStarted.connect(lambda: started.append(True))
        controller.directionChanged.connect(direction_events.append)

        _begin(controller, clock)
        controller._start_walk()

        assert controller.walking is True
        assert controller.speed == pytest.approx((config.MIN_WALK_SPEED + config.MAX_WALK_SPEED) / 2)
        assert controller._speed == pytest.approx(40.0)
        assert controller._walk_remaining == pytest.approx((config.MIN_WALK_DURATION_SEC + config.MAX_WALK_DURATION_SEC) / 2)
        assert controller._walk_timer.isActive()
        assert controller._walk_timer.interval() == config.WALK_TICK_MS
        assert not controller._decision_timer.isActive()
        assert started == [True]
        # Direction was already right and inside bounds, so no change signal.
        assert direction_events == []

    def test_speed_property_is_zero_when_not_walking(self, factory):
        controller, _desktop, clock = factory()
        assert controller.speed == 0.0
        _begin(controller, clock)
        assert controller.speed > 0.0
        controller._finish_walk()
        assert controller.speed == 0.0

    def test_reverses_at_right_boundary(self, factory):
        desktop = FakeDesktop((218, 100), (0, 0, 400, 300))  # max_x = 220
        controller, desktop, clock = factory(desktop)
        _begin(controller, clock)
        controller._speed = 40.0  # 40 px/s * 0.125 s = 5 px exactly
        controller._walk_remaining = 10.0
        controller._last_tick_time = clock.now
        flips: list[int] = []
        controller.directionChanged.connect(flips.append)

        clock.advance(0.125)
        controller._walk_tick()

        assert (desktop.pos.x(), desktop.pos.y()) == (220, 100)
        assert controller.direction == -1
        assert flips == [-1]
        assert controller.walking is True

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 215  # walked back inward on the next tick

    def test_reverses_at_left_boundary(self, factory):
        desktop = FakeDesktop((2, 100), (0, 0, 400, 300))
        controller, desktop, clock = factory(desktop, direction=-1)
        _begin(controller, clock)
        controller._speed = 40.0
        controller._walk_remaining = 10.0
        controller._last_tick_time = clock.now
        flips: list[int] = []
        controller.directionChanged.connect(flips.append)

        clock.advance(0.125)
        controller._walk_tick()

        assert desktop.pos.x() == 0
        assert controller.direction == 1
        assert flips == [1]

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 5

    def test_start_walk_moves_away_from_an_edge(self, factory):
        desktop = FakeDesktop((0, 100), (0, 0, 400, 300))
        controller, _desktop, clock = factory(desktop, direction=-1)
        controller._start_walk()
        assert controller.direction == 1

        controller._finish_walk()
        desktop.pos = QPoint(220, 100)  # max_x at the right edge
        controller._set_direction(1)
        controller._start_walk()
        assert controller.direction == -1

    def test_walk_expiry_stops_and_schedules_next_pause(self, factory):
        controller, desktop, clock = factory()
        _begin(controller, clock)
        stopped: list[bool] = []
        controller.walkStopped.connect(lambda: stopped.append(True))
        controller._speed = 40.0
        controller._walk_remaining = 0.1
        controller._last_tick_time = clock.now

        clock.advance(0.125)
        controller._walk_tick()

        assert controller.walking is False
        assert controller.speed == 0.0
        assert stopped == [True]
        assert not controller._walk_timer.isActive()
        assert controller._decision_timer.isActive()
        assert controller._decision_timer.interval() == int(
            (config.MIN_WALK_PAUSE_MS + config.MAX_WALK_PAUSE_MS) / 2
        )
        assert desktop.moves == []


class TestMovementMath:
    def _walking(self, factory, *, pos=(100, 100), bounds=(0, 0, 800, 600), direction=1):
        desktop = FakeDesktop(pos, bounds)
        controller, desktop, clock = factory(desktop, direction=direction)
        _begin(controller, clock)
        controller._speed = 40.0
        controller._walk_remaining = 100.0
        controller._last_tick_time = clock.now
        return controller, desktop, clock

    def test_constant_speed_walk_to_the_right(self, factory):
        controller, desktop, clock = self._walking(factory)
        clock.advance(0.125)  # 40 px/s * 0.125 s = 5 px exactly
        controller._walk_tick()
        assert desktop.pos == QPoint(105, 100)
        assert desktop.moves == [(105, 100)]

    def test_fractional_pixels_accumulate_to_the_right(self, factory):
        controller, desktop, clock = self._walking(factory)
        controller._speed = 6.0  # 6 px/s * 0.125 s = 0.75 px per tick
        controller._last_tick_time = clock.now

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 100
        assert desktop.moves == []
        assert controller._fractional_dx == pytest.approx(0.75)

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 101  # 1.5 px accumulated -> 1 px moved, 0.5 kept
        assert controller._fractional_dx == pytest.approx(0.5)

    def test_negative_fractional_pixels_accumulate_to_the_left(self, factory):
        controller, desktop, clock = self._walking(factory, direction=-1)
        controller._speed = 12.0  # 12 px/s * 0.125 s = 1.5 px per tick

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 99
        assert controller._fractional_dx == pytest.approx(-0.5)

        clock.advance(0.125)
        controller._walk_tick()
        assert desktop.pos.x() == 97
        assert controller._fractional_dx == pytest.approx(0.0)

    def test_delta_time_is_capped_to_avoid_jumps_after_stalls(self, factory):
        controller, desktop, clock = self._walking(factory)
        controller._speed = 40.0
        clock.advance(30.0)  # e.g. the machine was suspended
        controller._walk_tick()
        assert desktop.pos.x() == 100 + int(40.0 * 0.25)
        assert controller._walk_remaining == pytest.approx(100.0 - 0.25)

    def test_zero_or_negative_delta_does_nothing(self, factory):
        controller, desktop, clock = self._walking(factory)
        controller._walk_tick()  # no clock advance
        assert desktop.moves == []
        clock.advance(-5.0)
        controller._walk_tick()
        assert desktop.moves == []

    def test_y_position_is_clamped_into_work_area(self, factory):
        controller, desktop, clock = self._walking(factory, pos=(100, 1000))
        clock.advance(0.125)
        controller._walk_tick()
        # bounds height 600, pet height 160 -> max_y = 599 - 160 + 1 = 440
        assert desktop.pos == QPoint(105, 440)

    def test_no_motion_when_work_area_is_narrower_than_pet(self, factory):
        desktop = FakeDesktop((0, 50), (0, 0, 100, 300))
        controller, desktop, clock = factory(desktop)
        clock.advance(10.0)
        controller._start_walk()
        assert controller.walking is False
        assert controller._decision_timer.isActive()
        assert desktop.moves == []


class TestInterruptionAndPreference:
    def test_interrupt_stops_walk_and_resume_reschedules(self, factory):
        controller, _desktop, clock = factory()
        _begin(controller, clock)
        stopped: list[bool] = []
        controller.walkStopped.connect(lambda: stopped.append(True))

        controller.set_interrupted(True)
        assert controller.interrupted is True
        assert controller.walking is False
        assert not controller._walk_timer.isActive()
        assert not controller._decision_timer.isActive()
        assert stopped == [True]

        # Calling again is a no-op (no duplicate signal).
        controller.set_interrupted(True)
        assert stopped == [True]

        controller.set_interrupted(False)
        assert controller.interrupted is False
        assert controller._decision_timer.isActive()

    def test_interrupt_before_walk_prevents_starting(self, factory):
        controller, _desktop, clock = factory()
        controller.set_interrupted(True)
        assert not controller._decision_timer.isActive()
        clock.advance(10.0)
        controller._start_walk()
        assert controller.walking is False

    def test_disabling_preference_stops_walk_and_clears_timers(self, factory):
        controller, _desktop, clock = factory()
        _begin(controller, clock)
        stopped: list[bool] = []
        controller.walkStopped.connect(lambda: stopped.append(True))

        controller.set_enabled(False)
        assert controller.enabled is False
        assert controller.walking is False
        assert controller.speed == 0.0
        assert stopped == [True]
        assert not controller._walk_timer.isActive()
        assert not controller._decision_timer.isActive()

        controller.set_enabled(True)
        assert controller.enabled is True
        assert controller._decision_timer.isActive()

    def test_enabling_while_interrupted_waits_for_resume(self, factory):
        controller, _desktop, _clock = factory(enabled=False)
        controller.set_interrupted(True)
        controller.set_enabled(True)
        assert not controller._decision_timer.isActive()
        controller.set_interrupted(False)
        assert controller._decision_timer.isActive()

    def test_disabling_while_interrupted_stays_quiet(self, factory):
        controller, _desktop, _clock = factory()
        controller.set_interrupted(True)
        controller.set_enabled(False)
        controller.set_enabled(True)
        assert not controller._decision_timer.isActive()

    def test_shutdown_stops_all_timers(self, factory):
        controller, _desktop, clock = factory()
        _begin(controller, clock)
        controller.shutdown()
        assert controller.walking is False
        assert not controller._walk_timer.isActive()
        assert not controller._decision_timer.isActive()
