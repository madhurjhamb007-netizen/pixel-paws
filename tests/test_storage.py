"""Tests for JSON persistence, validation and recovery (no Qt required)."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import pytest

import config
from storage import PetStorage


@pytest.fixture
def data_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "pet_data.json"


@pytest.fixture
def storage(data_path: Path) -> PetStorage:
    return PetStorage(data_path)


def _valid_payload() -> dict:
    return {
        "hunger": 35.5,
        "happiness": 68.25,
        "energy": 91.0,
        "position": {"x": 420, "y": -120},
        "total_interactions": 17,
        "feeding_count": 6,
        "playing_count": 5,
        "autonomous_enabled": False,
    }


class TestDefaults:
    def test_default_data_matches_expected_schema(self, storage: PetStorage):
        data = storage.default_data()
        assert set(data) == set(config.DEFAULT_SAVED_STATE)
        assert data["hunger"] == 25.0
        assert data["happiness"] == 75.0
        assert data["energy"] == 80.0
        assert data["position"] == {"x": None, "y": None}
        assert data["total_interactions"] == 0
        assert data["feeding_count"] == 0
        assert data["playing_count"] == 0
        assert data["autonomous_enabled"] is True

    def test_default_data_returns_fresh_copy(self, storage: PetStorage):
        first = storage.default_data()
        first["hunger"] = 99.0
        first["position"]["x"] = 123
        second = storage.default_data()
        assert second["hunger"] == 25.0
        assert second["position"]["x"] is None

    def test_missing_file_returns_defaults_without_creating_it(self, storage: PetStorage, data_path: Path):
        loaded = storage.load()
        assert loaded == storage.default_data()
        assert not data_path.exists()
        assert not data_path.parent.exists()


class TestSaveAndLoad:
    def test_save_then_load_round_trip(self, storage: PetStorage, data_path: Path):
        payload = _valid_payload()
        assert storage.save(payload) is True
        assert data_path.is_file()
        assert storage.load() == payload

    def test_saved_file_is_pretty_json_with_newline(self, storage: PetStorage, data_path: Path):
        storage.save(_valid_payload())
        text = data_path.read_text(encoding="utf-8")
        assert text.endswith("\n")
        assert "\n  " in text
        assert json.loads(text) == _valid_payload()

    def test_save_removes_temporary_file(self, storage: PetStorage, data_path: Path):
        storage.save(_valid_payload())
        assert not data_path.with_name(data_path.name + ".tmp").exists()
        assert [p.name for p in data_path.parent.iterdir()] == ["pet_data.json"]

    def test_save_creates_parent_directories(self, storage: PetStorage, data_path: Path):
        assert not data_path.parent.exists()
        assert storage.save(_valid_payload()) is True
        assert data_path.parent.is_dir()

    def test_save_overwrites_previous_data(self, storage: PetStorage, data_path: Path):
        storage.save(_valid_payload())
        updated = _valid_payload()
        updated["hunger"] = 12.0
        updated["feeding_count"] = 9
        assert storage.save(updated) is True
        assert storage.load()["hunger"] == 12.0
        assert storage.load()["feeding_count"] == 9

    def test_save_sanitizes_before_writing(self, storage: PetStorage, data_path: Path):
        assert storage.save({"hunger": 500, "unknown": "ignored", "position": {"x": 1, "y": 2}}) is True
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        assert raw["hunger"] == 100.0
        assert set(raw) == set(config.DEFAULT_SAVED_STATE)
        assert "unknown" not in raw

    def test_load_ignores_extra_keys_and_fills_missing_fields(self, storage: PetStorage, data_path: Path):
        data_path.parent.mkdir(parents=True)
        data_path.write_text(
            json.dumps({"hunger": 15, "extra": True, "total_interactions": 4}),
            encoding="utf-8",
        )
        loaded = storage.load()
        assert loaded["hunger"] == 15.0
        assert loaded["total_interactions"] == 4
        assert "extra" not in loaded
        assert loaded["energy"] == config.DEFAULT_ENERGY
        assert loaded["autonomous_enabled"] is True

    def test_load_accepts_negative_and_fractional_positions(self, storage: PetStorage, data_path: Path):
        payload = storage.default_data()
        payload["position"] = {"x": -1920.4, "y": 33.6}
        storage.save(payload)
        loaded = storage.load()
        assert loaded["position"] == {"x": -1920, "y": 34}


class TestSanitize:
    def test_non_mapping_returns_defaults(self, storage: PetStorage):
        for raw in (None, [], ["hunger", 5], "text", 42, True):
            assert storage.sanitize(raw) == storage.default_data()

    def test_out_of_range_meters_are_clamped(self, storage: PetStorage):
        data = storage.sanitize({"hunger": 999, "happiness": -999, "energy": 100.0001})
        assert data["hunger"] == 100.0
        assert data["happiness"] == 0.0
        assert data["energy"] == 100.0

    def test_invalid_meter_values_fall_back_to_defaults(self, storage: PetStorage):
        data = storage.sanitize(
            {
                "hunger": "oops",
                "happiness": True,
                "energy": float("nan"),
            }
        )
        assert data["hunger"] == config.DEFAULT_HUNGER
        assert data["happiness"] == config.DEFAULT_HAPPINESS
        assert data["energy"] == config.DEFAULT_ENERGY

    def test_numeric_strings_and_floats_are_accepted(self, storage: PetStorage):
        data = storage.sanitize({"hunger": "42.5", "happiness": 12.9, "energy": "  70  "})
        assert data["hunger"] == 42.5
        assert data["happiness"] == 12.9
        assert data["energy"] == 70.0

    def test_non_finite_values_are_rejected(self, storage: PetStorage):
        data = storage.sanitize({"hunger": float("inf"), "happiness": "-inf", "energy": "nan"})
        assert data["hunger"] == config.DEFAULT_HUNGER
        assert data["happiness"] == config.DEFAULT_HAPPINESS
        assert data["energy"] == config.DEFAULT_ENERGY

    def test_counter_validation(self, storage: PetStorage):
        data = storage.sanitize(
            {
                "total_interactions": -4,
                "feeding_count": "oops",
                "playing_count": 3.9,
            }
        )
        assert data["total_interactions"] == 0
        assert data["feeding_count"] == 0
        assert data["playing_count"] == 3

        data = storage.sanitize(
            {
                "total_interactions": True,
                "feeding_count": float("inf"),
                "playing_count": "6",
            }
        )
        assert data["total_interactions"] == 0
        assert data["feeding_count"] == 0
        assert data["playing_count"] == 6

    def test_autonomous_flag_validation(self, storage: PetStorage):
        assert storage.sanitize({"autonomous_enabled": False})["autonomous_enabled"] is False
        assert storage.sanitize({"autonomous_enabled": True})["autonomous_enabled"] is True
        assert storage.sanitize({"autonomous_enabled": 0})["autonomous_enabled"] is False
        assert storage.sanitize({"autonomous_enabled": 1})["autonomous_enabled"] is True
        # Ambiguous values fall back to the default (True).
        for bad in ("false", "", 2, -1, None, [], {}):
            assert storage.sanitize({"autonomous_enabled": bad})["autonomous_enabled"] is True

    def test_position_validation(self, storage: PetStorage):
        assert storage.sanitize({"position": {"x": 10, "y": 20}})["position"] == {"x": 10, "y": 20}
        assert storage.sanitize({"position": [11.6, -22.2]})["position"] == {"x": 12, "y": -22}

        invalid_positions = [
            {"x": 10},
            {"y": 10},
            {"x": "10", "y": 20},
            {"x": True, "y": 20},
            {"x": 10, "y": None},
            [1],
            [1, 2, 3],
            "10,20",
            None,
            {"x": 10**9, "y": 0},
            {"x": 0, "y": -10**9},
            {"x": float("nan"), "y": 0},
            {"x": 0, "y": float("nan")},
            {"x": float("inf"), "y": 0},
            {"x": 0, "y": float("-inf")},
        ]
        for bad in invalid_positions:
            assert storage.sanitize({"position": bad})["position"] == {"x": None, "y": None}, bad

    def test_position_limit_boundaries_are_inclusive(self, storage: PetStorage):
        limit = config.POSITION_LIMIT
        assert storage.sanitize({"position": {"x": limit, "y": -limit}})["position"] == {
            "x": limit,
            "y": -limit,
        }
        assert storage.sanitize({"position": {"x": limit + 1, "y": 0}})["position"] == {
            "x": None,
            "y": None,
        }

    def test_sanitize_does_not_mutate_input(self, storage: PetStorage):
        raw = {"hunger": 500, "position": {"x": 1, "y": 2}, "unknown": {"a": 1}}
        snapshot = copy.deepcopy(raw)
        storage.sanitize(raw)
        assert raw == snapshot

    def test_result_always_has_exact_schema_keys(self, storage: PetStorage):
        data = storage.sanitize({"hunger": 10})
        assert list(data) == list(config.DEFAULT_SAVED_STATE)


class TestCorruptionRecovery:
    def test_invalid_json_is_moved_aside_and_defaults_returned(self, storage: PetStorage, data_path: Path):
        data_path.parent.mkdir(parents=True)
        data_path.write_text("{ this is not json", encoding="utf-8")

        loaded = storage.load()
        assert loaded == storage.default_data()
        assert not data_path.exists()
        backups = list(data_path.parent.glob("pet_data.corrupt-*.json"))
        assert len(backups) == 1
        assert backups[0].read_text(encoding="utf-8") == "{ this is not json"

    def test_non_object_json_is_moved_aside(self, storage: PetStorage, data_path: Path):
        for content in ("[]", "[1, 2, 3]", '"just a string"', "42", "null"):
            data_path.parent.mkdir(parents=True, exist_ok=True)
            data_path.write_text(content, encoding="utf-8")
            assert storage.load() == storage.default_data()
            assert not data_path.exists()

        backups = list(data_path.parent.glob("pet_data.corrupt-*.json"))
        assert len(backups) == 5

    def test_multiple_corruptions_get_unique_backup_names(self, storage: PetStorage, data_path: Path):
        data_path.parent.mkdir(parents=True)
        for text in ("broken one", "broken two"):
            data_path.write_text(text, encoding="utf-8")
            storage.load()
        backups = sorted(data_path.parent.glob("pet_data.corrupt-*.json"))
        assert len(backups) == 2
        assert {backup.read_text(encoding="utf-8") for backup in backups} == {"broken one", "broken two"}

    def test_corrupted_file_is_replaced_after_next_save(self, storage: PetStorage, data_path: Path):
        data_path.parent.mkdir(parents=True)
        data_path.write_text("not json at all", encoding="utf-8")
        storage.load()
        payload = storage.default_data()
        payload["hunger"] = 12.0
        assert storage.save(payload) is True
        assert storage.load() == payload
        assert len(list(data_path.parent.glob("pet_data.corrupt-*.json"))) == 1

    def test_empty_file_is_treated_as_corrupt(self, storage: PetStorage, data_path: Path):
        data_path.parent.mkdir(parents=True)
        data_path.write_text("", encoding="utf-8")
        assert storage.load() == storage.default_data()
        assert len(list(data_path.parent.glob("pet_data.corrupt-*.json"))) == 1

    def test_unreadable_path_returns_defaults(self, data_path: Path):
        # A directory where the JSON file is expected cannot be read as a file.
        data_path.mkdir(parents=True)
        storage = PetStorage(data_path)
        assert storage.load() == storage.default_data()
        assert data_path.exists()  # directory left alone


class TestSaveFailures:
    def test_replace_failure_returns_false_and_cleans_up(self, storage: PetStorage, data_path: Path, monkeypatch):
        storage.save(_valid_payload())
        original = data_path.read_text(encoding="utf-8")

        def failing_replace(src, dst):
            raise OSError("disk full (simulated)")

        monkeypatch.setattr(os, "replace", failing_replace)
        updated = _valid_payload()
        updated["hunger"] = 1.0
        assert storage.save(updated) is False
        assert data_path.read_text(encoding="utf-8") == original
        assert not data_path.with_name(data_path.name + ".tmp").exists()

    def test_unwritable_parent_returns_false(self, tmp_path: Path, data_path: Path):
        # Occupy the parent path with a regular file so mkdir/open must fail.
        data_path.parent.write_text("I am a file, not a directory", encoding="utf-8")
        storage = PetStorage(data_path)
        assert storage.save(_valid_payload()) is False
        assert not data_path.exists()

    def test_save_failure_is_not_raised(self, tmp_path: Path):
        storage = PetStorage(tmp_path)  # path is itself a directory
        assert storage.save(_valid_payload()) is False
