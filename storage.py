"""JSON persistence for Pixel Paws.

The storage layer is deliberately forgiving: a missing, unreadable, partially
filled or corrupted file never prevents the application from starting.  In
those cases sensible defaults are returned and (for corrupted files) the
problem file is moved aside as a timestamped ``.corrupt`` backup.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import config

logger = logging.getLogger(__name__)


def _coerce_meter(value: Any, default: float) -> float:
    """Return a finite, clamped meter value (rejecting booleans and junk)."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(config.STATS_MIN, min(config.STATS_MAX, number))


def _coerce_counter(value: Any, default: int = 0) -> int:
    """Return a non-negative integer count, or *default* when invalid."""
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
            number = float(value)
        except ValueError:
            return default
        if not math.isfinite(number):
            return default
        return max(0, int(number))
    return default


def _coerce_position_axis(value: Any) -> int | None:
    """Return one validated window coordinate, or None when unusable."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    limit = config.POSITION_LIMIT
    if isinstance(value, float):
        if not math.isfinite(value) or abs(value) > limit + 1:
            return None
    elif abs(value) > limit + 1:
        return None
    coordinate = int(round(value))
    if not -limit <= coordinate <= limit:
        return None
    return coordinate


def _coerce_position(value: Any) -> dict[str, int | None]:
    """Validate a saved window position, returning ``{'x': None, 'y': None}`` if bad."""
    x_raw: Any = None
    y_raw: Any = None
    if isinstance(value, Mapping):
        x_raw, y_raw = value.get("x"), value.get("y")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        x_raw, y_raw = value[0], value[1]

    x = _coerce_position_axis(x_raw)
    y = _coerce_position_axis(y_raw)
    if x is None or y is None:
        return {"x": None, "y": None}
    return {"x": x, "y": y}


class PetStorage:
    """Load and save the pet's persistent data as readable JSON."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path) if path is not None else config.DEFAULT_DATA_FILE

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @staticmethod
    def default_data() -> dict[str, Any]:
        """Return a fresh copy of the default persistent state."""
        return copy.deepcopy(config.DEFAULT_SAVED_STATE)

    def sanitize(self, raw: Any) -> dict[str, Any]:
        """Return a complete, validated state dictionary built from *raw*.

        Missing fields receive defaults; out-of-range meters are clamped;
        malformed fields fall back individually.  The result always contains
        exactly the keys listed in :data:`config.DEFAULT_SAVED_STATE`.
        """
        defaults = self.default_data()
        if not isinstance(raw, Mapping):
            return defaults

        autonomous_raw = raw.get("autonomous_enabled", defaults["autonomous_enabled"])
        if isinstance(autonomous_raw, bool):
            autonomous = autonomous_raw
        elif isinstance(autonomous_raw, int) and autonomous_raw in (0, 1):
            autonomous = bool(autonomous_raw)
        else:
            autonomous = bool(defaults["autonomous_enabled"])

        return {
            "hunger": _coerce_meter(raw.get("hunger"), defaults["hunger"]),
            "happiness": _coerce_meter(raw.get("happiness"), defaults["happiness"]),
            "energy": _coerce_meter(raw.get("energy"), defaults["energy"]),
            "position": _coerce_position(raw.get("position")),
            "total_interactions": _coerce_counter(
                raw.get("total_interactions"), defaults["total_interactions"]
            ),
            "feeding_count": _coerce_counter(
                raw.get("feeding_count"), defaults["feeding_count"]
            ),
            "playing_count": _coerce_counter(
                raw.get("playing_count"), defaults["playing_count"]
            ),
            "autonomous_enabled": autonomous,
        }

    def load(self) -> dict[str, Any]:
        """Load pet data from disk.

        * Missing file -> defaults without creating anything yet.
        * Unreadable file -> defaults (logged).
        * Invalid JSON / non-object JSON -> moved aside, then defaults.
        * Partial or out-of-range values -> validated and filled in.
        """
        if not self.path.exists():
            return self.default_data()

        try:
            text = self.path.read_text(encoding="utf-8")
            raw = json.loads(text)
        except FileNotFoundError:
            return self.default_data()
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Pet data file is corrupted: %s", self.path)
            self._move_corrupted_file()
            return self.default_data()
        except OSError as exc:
            logger.warning("Could not read pet data (%s); using defaults.", exc)
            return self.default_data()

        if not isinstance(raw, dict):
            logger.warning("Pet data root is not an object; using defaults.")
            self._move_corrupted_file()
            return self.default_data()

        return self.sanitize(raw)

    def save(self, data: Mapping[str, Any]) -> bool:
        """Validate and atomically write *data* to disk.

        Returns ``True`` on success and ``False`` if the file could not be
        written (the error is logged; the application keeps running).
        """
        payload = self.sanitize(data)
        temp_path = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(temp_path, self.path)
            return True
        except OSError as exc:
            logger.warning("Could not save pet data to %s: %s", self.path, exc)
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _move_corrupted_file(self) -> None:
        """Rename a broken data file so it cannot break the next startup."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}{self.path.suffix}")
        counter = 1
        while backup.exists():
            backup = self.path.with_name(
                f"{self.path.stem}.corrupt-{stamp}-{counter}{self.path.suffix}"
            )
            counter += 1
        try:
            self.path.replace(backup)
            logger.warning("Corrupted pet data moved to %s", backup)
        except OSError as exc:
            logger.warning("Could not move corrupted pet data aside: %s", exc)
