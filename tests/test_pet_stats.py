"""Tests for the pure-Python virtual pet simulation (no Qt required)."""

from __future__ import annotations

import math

import pytest

import config
from pet_stats import PetCondition, PetStats, clamp


class TestDefaultsAndConstruction:
    def test_brand_new_pet_defaults(self):
        stats = PetStats()
        assert stats.hunger == config.DEFAULT_HUNGER
        assert stats.happiness == config.DEFAULT_HAPPINESS
        assert stats.energy == config.DEFAULT_ENERGY
        assert stats.hunger == 25.0
        assert stats.happiness == 75.0
        assert stats.energy == 80.0
        assert stats.is_sleeping is False
        assert stats.total_interactions == 0
        assert stats.feeding_count == 0
        assert stats.playing_count == 0
        assert stats.condition is PetCondition.CONTENT
        assert stats.is_full is False

    @pytest.mark.parametrize(
        ("value", "expected"),
        [(-100.0, 0.0), (-0.1, 0.0), (0.0, 0.0), (42.5, 42.5), (100.0, 100.0), (150.0, 100.0)],
    )
    def test_clamp(self, value, expected):
        assert clamp(value) == expected

    def test_constructor_clamps_meters_and_counters(self):
        stats = PetStats(hunger=-5, happiness=200, energy=101, total_interactions=-3, feeding_count=-1, playing_count=-9)
        assert stats.hunger == 0.0
        assert stats.happiness == 100.0
        assert stats.energy == 100.0
        assert stats.total_interactions == 0
        assert stats.feeding_count == 0
        assert stats.playing_count == 0

    def test_from_dict_restores_valid_values(self):
        stats = PetStats.from_dict(
            {
                "hunger": 42.5,
                "happiness": 61.2,
                "energy": 77,
                "is_sleeping": True,
                "total_interactions": 12,
                "feeding_count": 4,
                "playing_count": 3,
            }
        )
        assert stats.hunger == 42.5
        assert stats.happiness == 61.2
        assert stats.energy == 77.0
        assert stats.is_sleeping is True
        assert (stats.total_interactions, stats.feeding_count, stats.playing_count) == (12, 4, 3)

    def test_from_dict_handles_bad_values_individually(self):
        stats = PetStats.from_dict(
            {
                "hunger": 999,
                "happiness": -999,
                "energy": "not a number",
                "total_interactions": -5,
                "feeding_count": "oops",
                "playing_count": True,
            }
        )
        # Valid out-of-range numbers are clamped; non-numeric / boolean junk uses defaults.
        assert stats.hunger == 100.0
        assert stats.happiness == 0.0
        assert stats.energy == config.DEFAULT_ENERGY
        assert stats.total_interactions == 0
        assert stats.feeding_count == 0
        assert stats.playing_count == 0
        assert stats.is_sleeping is False

    def test_from_dict_falls_back_for_non_finite_and_wrong_container(self):
        stats = PetStats.from_dict(
            {
                "hunger": float("nan"),
                "happiness": float("inf"),
                "energy": "-inf",
                "total_interactions": "7",
                "feeding_count": 3.9,
                "playing_count": float("nan"),
            }
        )
        assert stats.hunger == config.DEFAULT_HUNGER
        assert stats.happiness == config.DEFAULT_HAPPINESS
        assert stats.energy == config.DEFAULT_ENERGY
        assert stats.total_interactions == 7
        assert stats.feeding_count == 3
        assert stats.playing_count == 0

        fallback = PetStats.from_dict(["not", "a", "mapping"])  # type: ignore[arg-type]
        assert fallback == PetStats()
        assert PetStats.from_dict(None) == PetStats()

    def test_from_dict_rejects_boolean_for_numeric_fields(self):
        stats = PetStats.from_dict(
            {"hunger": True, "energy": False, "total_interactions": True, "is_sleeping": 1}
        )
        assert stats.hunger == config.DEFAULT_HUNGER
        assert stats.energy == config.DEFAULT_ENERGY
        assert stats.total_interactions == 0
        # is_sleeping uses a strict ``is True`` check.
        assert stats.is_sleeping is False


class TestSerialization:
    def test_as_dict_rounds_and_omits_sleep_flag(self):
        stats = PetStats(hunger=12.3456, happiness=78.9012, energy=55.556, is_sleeping=True, total_interactions=3, feeding_count=1, playing_count=2)
        data = stats.as_dict()
        assert data == {
            "hunger": 12.35,
            "happiness": 78.9,
            "energy": 55.56,
            "total_interactions": 3,
            "feeding_count": 1,
            "playing_count": 2,
        }
        assert "is_sleeping" not in data

    def test_to_dict_includes_sleep_flag(self):
        stats = PetStats(is_sleeping=True, feeding_count=2)
        data = stats.to_dict()
        assert data["is_sleeping"] is True
        assert data["feeding_count"] == 2

    def test_dict_round_trip(self):
        original = PetStats(hunger=10.5, happiness=85.25, energy=33.75, total_interactions=9, feeding_count=3, playing_count=6)
        restored = PetStats.from_dict(original.to_dict())
        assert restored == original


class TestTicking:
    def test_awake_decay_rates(self):
        stats = PetStats(hunger=25.0, happiness=75.0, energy=80.0)
        stats.tick(60.0)
        assert stats.hunger == pytest.approx(25.0 + 60.0 / 24.0)
        assert stats.happiness == pytest.approx(75.0 - 60.0 / 30.0)
        assert stats.energy == pytest.approx(80.0 - 60.0 / 36.0)

    def test_walking_costs_extra_energy(self):
        resting = PetStats(hunger=25.0, happiness=75.0, energy=80.0)
        walking = PetStats(hunger=25.0, happiness=75.0, energy=80.0)
        resting.tick(30.0)
        walking.tick(30.0, walking=True)
        assert walking.hunger == resting.hunger
        assert walking.happiness == resting.happiness
        expected_extra = config.WALK_ENERGY_DRAIN_RATE * 30.0
        assert resting.energy - walking.energy == pytest.approx(expected_extra)

    def test_sleeping_restores_energy_and_slows_hunger(self):
        stats = PetStats(hunger=40.0, happiness=60.0, energy=20.0, is_sleeping=True)
        stats.tick(50.0)
        assert stats.energy == pytest.approx(70.0)
        assert stats.hunger == pytest.approx(40.0 + 50.0 * config.HUNGER_RATE * config.SLEEP_HUNGER_MULTIPLIER)
        assert stats.happiness == pytest.approx(60.0)

    def test_awake_ignores_walking_flag_while_sleeping(self):
        resting = PetStats(hunger=20.0, happiness=50.0, energy=30.0, is_sleeping=True)
        flagged = PetStats(hunger=20.0, happiness=50.0, energy=30.0, is_sleeping=True)
        resting.tick(10.0)
        flagged.tick(10.0, walking=True)
        assert flagged.energy == resting.energy
        assert flagged.energy == pytest.approx(40.0)

    @pytest.mark.parametrize("delta", [0.0, -1.0, -0.001, math.nan, math.inf, -math.inf])
    def test_invalid_or_non_positive_delta_is_ignored(self, delta):
        stats = PetStats(hunger=25.0, happiness=75.0, energy=80.0)
        stats.tick(delta)
        assert stats.hunger == 25.0
        assert stats.happiness == 75.0
        assert stats.energy == 80.0

    def test_tick_clamps_at_both_ends(self):
        stats = PetStats(hunger=99.0, happiness=0.5, energy=0.5)
        stats.tick(1000.0)
        assert stats.hunger == 100.0
        assert stats.happiness == 0.0
        assert stats.energy == 0.0

        resting = PetStats(hunger=0.0, happiness=100.0, energy=99.0, is_sleeping=True)
        resting.tick(1000.0)
        assert resting.energy == 100.0
        assert resting.hunger <= 100.0

    def test_energy_never_exceeds_100_while_sleeping(self):
        stats = PetStats(energy=95.0, is_sleeping=True)
        stats.tick(30.0)
        assert stats.energy == 100.0

    def test_auto_sleep_and_wake_thresholds_are_consistent(self):
        assert config.AUTO_SLEEP_THRESHOLD == 10.0
        assert config.STATS_MAX == 100.0
        stats = PetStats(energy=config.AUTO_SLEEP_THRESHOLD - 15.0)
        stats.start_sleep()
        stats.tick(100.0)
        assert stats.energy == 100.0


class TestInteractions:
    def test_feed_reduces_hunger_and_adds_happiness(self):
        stats = PetStats(hunger=60.0, happiness=50.0)
        stats.apply_feed()
        assert stats.hunger == 30.0
        assert stats.happiness == 55.0
        assert stats.feeding_count == 1
        assert stats.total_interactions == 1
        assert stats.playing_count == 0

    def test_feed_clamps_at_zero_and_100(self):
        stats = PetStats(hunger=5.0, happiness=98.0)
        stats.apply_feed()
        assert stats.hunger == 0.0
        assert stats.happiness == 100.0
        assert stats.is_full is True

    def test_play_raises_happiness_and_costs_energy(self):
        stats = PetStats(happiness=40.0, energy=50.0)
        stats.apply_play()
        assert stats.happiness == 55.0
        assert stats.energy == 42.0
        assert stats.playing_count == 1
        assert stats.total_interactions == 1
        assert stats.feeding_count == 0

    def test_play_clamps_happiness_and_energy(self):
        stats = PetStats(happiness=95.0, energy=3.0)
        stats.apply_play()
        assert stats.happiness == 100.0
        assert stats.energy == 0.0

    def test_petting_and_special_petting(self):
        stats = PetStats(happiness=50.0)
        stats.apply_petting()
        assert stats.happiness == 52.0
        assert stats.total_interactions == 1
        stats.apply_petting(special=True)
        assert stats.happiness == 55.0
        assert stats.total_interactions == 2
        # Petting never changes hunger or energy.
        assert stats.hunger == config.DEFAULT_HUNGER
        assert stats.energy == config.DEFAULT_ENERGY
        # No feeding or playing counters are touched by petting.
        assert stats.feeding_count == 0
        assert stats.playing_count == 0

    def test_register_interaction_only_changes_total(self):
        stats = PetStats()
        before = stats.as_dict()
        stats.register_interaction()
        after = stats.as_dict()
        assert after["total_interactions"] == before["total_interactions"] + 1
        for key in ("hunger", "happiness", "energy", "feeding_count", "playing_count"):
            assert after[key] == before[key]

    def test_repeated_interactions_accumulate(self):
        stats = PetStats(hunger=80.0, happiness=10.0, energy=20.0)
        stats.apply_feed()
        stats.apply_feed()
        stats.apply_play()
        stats.apply_petting()
        stats.apply_petting(special=True)
        assert stats.feeding_count == 2
        assert stats.playing_count == 1
        assert stats.total_interactions == 5
        assert stats.hunger == 20.0
        assert stats.happiness == 10.0 + 5.0 + 5.0 + 15.0 + 2.0 + 3.0
        assert stats.energy == 12.0


class TestSleeping:
    def test_start_sleep_and_wake_up(self):
        stats = PetStats(energy=30.0)
        stats.start_sleep()
        assert stats.is_sleeping is True
        assert stats.condition is PetCondition.SLEEPING
        stats.tick(20.0)
        assert stats.energy == pytest.approx(50.0)
        stats.wake_up()
        assert stats.is_sleeping is False
        assert stats.energy == pytest.approx(50.0)

    def test_start_sleep_does_not_reset_other_meters(self):
        stats = PetStats(hunger=45.0, happiness=35.0, energy=10.0)
        stats.start_sleep()
        assert (stats.hunger, stats.happiness, stats.energy) == (45.0, 35.0, 10.0)

    def test_wake_up_when_already_awake_is_harmless(self):
        stats = PetStats(energy=55.0)
        stats.wake_up()
        assert stats.is_sleeping is False
        assert stats.energy == 55.0

    def test_manual_sleep_does_not_count_as_an_interaction_by_itself(self):
        stats = PetStats(total_interactions=4)
        stats.start_sleep()
        assert stats.total_interactions == 4

    def test_reset_clears_sleep_and_every_counter(self):
        stats = PetStats(hunger=90.0, happiness=5.0, energy=3.0, is_sleeping=True, total_interactions=30, feeding_count=8, playing_count=7)
        stats.reset()
        assert stats.is_sleeping is False
        assert stats.hunger == config.DEFAULT_HUNGER
        assert stats.happiness == config.DEFAULT_HAPPINESS
        assert stats.energy == config.DEFAULT_ENERGY
        assert stats.total_interactions == 0
        assert stats.feeding_count == 0
        assert stats.playing_count == 0
        assert stats.condition is PetCondition.CONTENT


class TestConditions:
    def test_content_and_happy_boundaries(self):
        assert PetStats(hunger=0, happiness=31, energy=26).condition is PetCondition.CONTENT
        assert PetStats(hunger=0, happiness=84.99, energy=26).condition is PetCondition.CONTENT
        assert PetStats(hunger=0, happiness=85, energy=26).condition is PetCondition.HAPPY
        assert PetStats(hunger=0, happiness=100, energy=100).condition is PetCondition.HAPPY

    def test_sad_boundary(self):
        assert PetStats(hunger=0, happiness=30, energy=26).condition is PetCondition.SAD
        assert PetStats(hunger=0, happiness=30.01, energy=26).condition is PetCondition.CONTENT

    def test_sleepy_boundary(self):
        assert PetStats(hunger=0, happiness=50, energy=25).condition is PetCondition.SLEEPY
        assert PetStats(hunger=0, happiness=50, energy=25.01).condition is PetCondition.CONTENT

    def test_hungry_boundary(self):
        assert PetStats(hunger=70, happiness=50, energy=80).condition is PetCondition.HUNGRY
        assert PetStats(hunger=69.99, happiness=50, energy=80).condition is PetCondition.CONTENT

    def test_priority_order_sleeping_then_hunger_then_sleepy_then_sad_then_happy(self):
        # Sleeping wins over everything else.
        assert PetStats(hunger=100, happiness=0, energy=0, is_sleeping=True).condition is PetCondition.SLEEPING
        # Hunger wins over sleepy, sad and happy.
        assert PetStats(hunger=70, happiness=0, energy=0).condition is PetCondition.HUNGRY
        # Sleepy wins over sad.
        assert PetStats(hunger=10, happiness=0, energy=25).condition is PetCondition.SLEEPY
        # Sad wins over content.
        assert PetStats(hunger=10, happiness=30, energy=80).condition is PetCondition.SAD
        # Content otherwise.
        assert PetStats(hunger=10, happiness=60, energy=80).condition is PetCondition.CONTENT

    def test_condition_labels(self):
        assert PetCondition.SLEEPING.label == "Sleeping"
        assert PetCondition.HUNGRY.label == "Hungry"
        assert PetCondition.SLEEPY.label == "Sleepy"
        assert PetCondition.SAD.label == "Sad"
        assert PetCondition.HAPPY.label == "Happy"
        assert PetCondition.CONTENT.label == "Content"
