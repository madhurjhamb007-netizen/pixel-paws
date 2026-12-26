"""Shared configuration and constants for Pixel Paws.

This module contains no Qt imports so that the simulation and persistence
layers can be imported and tested without a graphical environment.
"""

from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "Pixel Paws"
APP_VERSION = "1.0.0"
ORGANIZATION_NAME = "Pixel Paws"


def get_resource_dir() -> Path:
    """Return the directory that contains bundled resources such as assets."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def get_app_dir() -> Path:
    """Return the writable application directory (next to the exe when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


RESOURCE_DIR = get_resource_dir()
APP_DIR = get_app_dir()
ASSETS_DIR = RESOURCE_DIR / "assets"
DATA_DIR = APP_DIR / "data"
DEFAULT_DATA_FILE = DATA_DIR / "pet_data.json"

# ---------------------------------------------------------------------------
# Sprite / window geometry
# ---------------------------------------------------------------------------
SPRITE_WIDTH = 36  # logical pixel-art grid width
SPRITE_HEIGHT = 32  # logical pixel-art grid height
PIXEL_SCALE = 5  # one logical pixel becomes 5 screen pixels
PET_WINDOW_WIDTH = SPRITE_WIDTH * PIXEL_SCALE  # 180 px
PET_WINDOW_HEIGHT = SPRITE_HEIGHT * PIXEL_SCALE  # 160 px

# ---------------------------------------------------------------------------
# Simulation tuning (all values per second unless noted otherwise)
# ---------------------------------------------------------------------------
DEFAULT_HUNGER = 25.0
DEFAULT_HAPPINESS = 75.0
DEFAULT_ENERGY = 80.0

HUNGER_RATE = 1.0 / 24.0  # +1 hunger every 24 seconds
HAPPINESS_DECAY_RATE = 1.0 / 30.0  # -1 happiness every 30 seconds
ENERGY_DRAIN_RATE = 1.0 / 36.0  # -1 energy every 36 seconds while awake
WALK_ENERGY_DRAIN_RATE = 0.25  # extra energy cost per second while walking
SLEEP_ENERGY_GAIN_RATE = 1.0  # +1 energy per second while sleeping
SLEEP_HUNGER_MULTIPLIER = 0.5  # hunger grows more slowly during sleep

HUNGER_THRESHOLD = 70.0  # cat starts complaining about food
SAD_THRESHOLD = 30.0  # cat becomes sad
SAD_RECOVERY_THRESHOLD = 45.0  # hysteresis: sad mode ends above this
HAPPY_THRESHOLD = 85.0  # occasional happy reactions
LOW_ENERGY_THRESHOLD = 25.0  # sleepy messages
AUTO_SLEEP_THRESHOLD = 10.0  # cat puts itself to bed

FEED_HUNGER_RELIEF = 30.0
FEED_HAPPINESS_GAIN = 5.0
PLAY_HAPPINESS_GAIN = 15.0
PLAY_ENERGY_COST = 8.0
PET_HAPPINESS_GAIN = 2.0
SPECIAL_HAPPINESS_GAIN = 3.0

STATS_MIN = 0.0
STATS_MAX = 100.0

# ---------------------------------------------------------------------------
# Timers
# ---------------------------------------------------------------------------
STATS_TICK_MS = 1000
AUTO_SAVE_MS = 15000
MIN_WALK_PAUSE_MS = 2500
MAX_WALK_PAUSE_MS = 8000
MIN_WALK_DURATION_SEC = 2.2
MAX_WALK_DURATION_SEC = 5.5
MIN_WALK_SPEED = 22.0  # pixels per second
MAX_WALK_SPEED = 58.0
WALK_TICK_MS = 33
MIN_CHATTER_DELAY_MS = 13000
MAX_CHATTER_DELAY_MS = 27000
BUBBLE_DEFAULT_MS = 3600
BUBBLE_MIN_MS = 2200
BUBBLE_MAX_MS = 5200

# ---------------------------------------------------------------------------
# Persistence defaults
# ---------------------------------------------------------------------------
DEFAULT_SAVED_STATE: dict[str, object] = {
    "hunger": DEFAULT_HUNGER,
    "happiness": DEFAULT_HAPPINESS,
    "energy": DEFAULT_ENERGY,
    "position": {"x": None, "y": None},
    "total_interactions": 0,
    "feeding_count": 0,
    "playing_count": 0,
    "autonomous_enabled": True,
}

# Position values are accepted within this generous range so multi-monitor
# setups with negative coordinates (monitors left/above the primary) work.
POSITION_LIMIT = 100_000

# ---------------------------------------------------------------------------
# Speech bubble messages
# ---------------------------------------------------------------------------
SPEECH_MESSAGES: dict[str, list[str]] = {
    "idle": [
        "Hey! Pay attention to me!",
        "Stop working and pet me!",
        "You're my favourite human!",
        "I'm the boss here.",
        "Where are my treats?",
        "Human, I demand attention!",
        "Meow. Just checking on you.",
        "This desktop is comfy.",
    ],
    "funny": [
        "I'm the boss here.",
        "Human, I demand attention!",
        "404: Treats not found.",
        "I run this desktop now.",
        "Stop working and pet me!",
        "My CPU is 100% cat.",
        "I saw the mouse. I let it live.",
        "Purr-grammer error: too cute!",
    ],
    "happy": [
        "Purrrr... that's the spot!",
        "You're my favourite human!",
        "More pets, please!",
        "Hehe, that tickles!",
        "Best human ever!",
    ],
    "feed": [
        "Nom nom nom!",
        "Treats? For me?!",
        "Best human ever!",
        "I could eat another bowl...",
        "Fishy deliciousness!",
    ],
    "play": [
        "Catch me if you can!",
        "Again! Again!",
        "Best. Day. Ever!",
        "I win! You get zero points!",
        "Playtime is my favourite time!",
    ],
    "angry": [
        "Hmph! Don't poke the cat!",
        "My patience is wearing thin...",
        "Feed me, human!",
        "I'm hungry!",
        "Where are my treats?",
    ],
    "hungry": [
        "I'm hungry!",
        "Where are my treats?",
        "Feed me, human!",
        "My tummy is rumbling...",
        "Is it snack o'clock yet?",
    ],
    "sleepy": [
        "So... sleepy...",
        "Zzz...",
        "Five more minutes...",
        "Nap time...",
        "My batteries are low...",
    ],
    "sleeping": [
        "Zzz...",
        "Dreaming of fish...",
        "Zzz... don't wake me...",
        "Five more minutes...",
    ],
    "wake": [
        "Mrow? I'm awake!",
        "Yaaawn... hello, human!",
        "I wasn't sleeping, I was resting my eyes.",
        "Back to business!",
    ],
    "sad": [
        "Play with me...",
        "I feel a little lonely...",
        "Do you still love me?",
        "A little attention, please?",
    ],
    "reset": [
        "Fresh start! Hi, I'm Pixel!",
        "Hello again, human! Let's be friends.",
        "Reset complete. Still adorable.",
    ],
    "stats": [
        "Here is my little report card!",
        "Look how well you're treating me... right?",
    ],
    "autonomous_on": [
        "Off I go exploring!",
        "The desktop is mine to roam!",
    ],
    "autonomous_off": [
        "Fine, I'll stay right here.",
        "I'll be a lap cat for now.",
    ],
}
