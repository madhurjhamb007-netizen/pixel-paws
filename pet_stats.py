"""Pure-Python virtual pet simulation for Pixel Paws.

Nothing in this module depends on Qt, so the pet's behaviour can be tested
quickly and deterministically without opening any windows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

import config


class PetCondition(str, Enum):
    """Derived mood of the cat, based on its current statistics."""

    SLEEPING = "sleeping"
    HUNGRY = "hungry"
    SLEEPY = "sleepy"
    SAD = "sad"
    HAPPY = "happy"
    CONTENT = "content"

    @property
    def label(self) -> str:
        return self.value.capitalize()


def clamp(value: float, low: float = config.STATS_MIN, high: float = config.STATS_MAX) -> float:
    """Clamp *value* into the inclusive range [low, high]."""
    return max(low, min(high, value))


def _finite_float(value: Any, default: float) -> float:
    """Convert *value* to a finite float, falling back to *default*."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _non_negative_int(value: Any, default: int = 0) -> int:
    """Convert *value* to a non-negative integer, falling back to *default*."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return default
        return max(0, int(value))
    if isinstance(value, str):
        try:
            return max(0, int(float(value)))
        except (TypeError, ValueError, OverflowError):
            return default
    return default


@dataclass
class PetStats:
    """Mutable state of the virtual pet.

    ``hunger`` is deliberately "higher means hungrier" so all three core
    meters use the intuitive 0-100 scale.  Negative values or values above 100
    are never kept: every mutation funnels through :meth:`_clamp_all`.
    """

    hunger: float = config.DEFAULT_HUNGER
    happiness: float = config.DEFAULT_HAPPINESS
    energy: float = config.DEFAULT_ENERGY
    is_sleeping: bool = False
    total_interactions: int = 0
    feeding_count: int = 0
    playing_count: int = 0

    def __post_init__(self) -> None:
        self._clamp_all()

    # ------------------------------------------------------------------
    # Construction / serialization
    # ------------------------------------------------------------------
    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "PetStats":
        """Build validated statistics from a mapping, using defaults on bad data."""
        source: Mapping[str, Any] = data if isinstance(data, Mapping) else {}
        return cls(
            hunger=clamp(_finite_float(source.get("hunger"), config.DEFAULT_HUNGER)),
            happiness=clamp(
                _finite_float(source.get("happiness"), config.DEFAULT_HAPPINESS)
            ),
            energy=clamp(_finite_float(source.get("energy"), config.DEFAULT_ENERGY)),
            is_sleeping=source.get("is_sleeping") is True,
            total_interactions=_non_negative_int(source.get("total_interactions")),
            feeding_count=_non_negative_int(source.get("feeding_count")),
            playing_count=_non_negative_int(source.get("playing_count")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a readable JSON-friendly copy of the statistics."""
        data = self.as_dict()
        data["is_sleeping"] = self.is_sleeping
        return data

    def as_dict(self) -> dict[str, Any]:
        """Return statistics rounded to two decimals for display or saving."""
        return {
            "hunger": round(self.hunger, 2),
            "happiness": round(self.happiness, 2),
            "energy": round(self.energy, 2),
            "total_interactions": self.total_interactions,
            "feeding_count": self.feeding_count,
            "playing_count": self.playing_count,
        }

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    def tick(self, delta_seconds: float, *, walking: bool = False) -> None:
        """Advance the simulation by *delta_seconds*.

        While awake, hunger rises, happiness slowly decays and energy drains.
        Walking adds a small extra energy cost.  While asleep, energy is
        restored and hunger rises at only half speed.  All values are clamped
        to 0-100 after the update.
        """
        dt = float(delta_seconds)
        if not math.isfinite(dt) or dt <= 0.0:
            return

        if self.is_sleeping:
            self.hunger += config.HUNGER_RATE * config.SLEEP_HUNGER_MULTIPLIER * dt
            self.energy += config.SLEEP_ENERGY_GAIN_RATE * dt
        else:
            self.hunger += config.HUNGER_RATE * dt
            self.happiness -= config.HAPPINESS_DECAY_RATE * dt
            drain = config.ENERGY_DRAIN_RATE
            if walking:
                drain += config.WALK_ENERGY_DRAIN_RATE
            self.energy -= drain * dt

        self._clamp_all()

    def apply_feed(self) -> None:
        """Feed the cat: reduce hunger, add a little happiness, update totals."""
        self.hunger -= config.FEED_HUNGER_RELIEF
        self.happiness += config.FEED_HAPPINESS_GAIN
        self.feeding_count += 1
        self.total_interactions += 1
        self._clamp_all()

    def apply_play(self) -> None:
        """Play with the cat: boost happiness, spend some energy."""
        self.happiness += config.PLAY_HAPPINESS_GAIN
        self.energy -= config.PLAY_ENERGY_COST
        self.playing_count += 1
        self.total_interactions += 1
        self._clamp_all()

    def apply_petting(self, *, special: bool = False) -> None:
        """Reward a click (or a special double-click) with a small mood boost."""
        gain = config.SPECIAL_HAPPINESS_GAIN if special else config.PET_HAPPINESS_GAIN
        self.happiness += gain
        self.total_interactions += 1
        self._clamp_all()

    def register_interaction(self) -> None:
        """Record a user interaction that does not change the three meters."""
        self.total_interactions += 1

    def start_sleep(self) -> None:
        """Put the cat to sleep so its energy starts recovering."""
        self.is_sleeping = True
        self._clamp_all()

    def wake_up(self) -> None:
        """Wake the cat up."""
        self.is_sleeping = False
        self._clamp_all()

    def reset(self) -> None:
        """Restore a brand-new pet (all meters, counters and sleep mode)."""
        self.hunger = config.DEFAULT_HUNGER
        self.happiness = config.DEFAULT_HAPPINESS
        self.energy = config.DEFAULT_ENERGY
        self.is_sleeping = False
        self.total_interactions = 0
        self.feeding_count = 0
        self.playing_count = 0
        self._clamp_all()

    # ------------------------------------------------------------------
    # Derived state
    # ------------------------------------------------------------------
    @property
    def condition(self) -> PetCondition:
        """Return the current mood using clear, simple priority rules."""
        if self.is_sleeping:
            return PetCondition.SLEEPING
        if self.hunger >= config.HUNGER_THRESHOLD:
            return PetCondition.HUNGRY
        if self.energy <= config.LOW_ENERGY_THRESHOLD:
            return PetCondition.SLEEPY
        if self.happiness <= config.SAD_THRESHOLD:
            return PetCondition.SAD
        if self.happiness >= config.HAPPY_THRESHOLD:
            return PetCondition.HAPPY
        return PetCondition.CONTENT

    @property
    def is_full(self) -> bool:
        """True when the cat has essentially no hunger left."""
        return self.hunger <= 1.0

    def _clamp_all(self) -> None:
        """Keep every meter inside 0-100 and every counter non-negative."""
        self.hunger = clamp(self.hunger)
        self.happiness = clamp(self.happiness)
        self.energy = clamp(self.energy)
        self.total_interactions = max(0, int(self.total_interactions))
        self.feeding_count = max(0, int(self.feeding_count))
        self.playing_count = max(0, int(self.playing_count))
