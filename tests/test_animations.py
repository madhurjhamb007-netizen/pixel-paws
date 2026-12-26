"""Tests for animation state timing, one-shot completion and sprite fallback."""

from __future__ import annotations

import shutil

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

import config
from pixel_art import PixelCatRenderer  # noqa: E402
from animations import (  # noqa: E402
    ANIMATION_SPECS,
    AnimationController,
    AnimationSpec,
    AnimationState,
    SpriteLibrary,
    spec_for,
)

EXPECTED_SPECS = {
    AnimationState.IDLE: ("Idle", 6, 220, True),
    AnimationState.WALKING: ("Walking", 6, 115, True),
    AnimationState.SLEEPING: ("Sleeping", 6, 450, True),
    AnimationState.EATING: ("Eating", 8, 165, False),
    AnimationState.HAPPY: ("Happy", 6, 125, False),
    AnimationState.ANGRY: ("Angry", 6, 150, False),
    AnimationState.PLAYING: ("Playing", 6, 140, False),
}


def _render(
    library: SpriteLibrary,
    state: AnimationState,
    frame_index: int = 0,
    facing: int = 1,
    *,
    sad: bool = False,
) -> QImage:
    image = QImage(
        config.PET_WINDOW_WIDTH,
        config.PET_WINDOW_HEIGHT,
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    library.draw(painter, state, frame_index, facing, QRect(0, 0, image.width(), image.height()), sad=sad)
    painter.end()
    return image


def _rgba_bytes(image: QImage) -> bytes:
    # Keep the converted image alive while copying its buffer.
    converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return bytes(converted.constBits())


def _opaque_pixel_count(image: QImage) -> int:
    rgba = _rgba_bytes(image)
    return sum(1 for alpha in rgba[3::4] if alpha > 0)


class TestSpecifications:
    def test_all_seven_states_are_defined_with_expected_timing(self):
        assert len(AnimationState) == 7
        assert set(ANIMATION_SPECS) == set(AnimationState)
        for state, (label, frame_count, duration_ms, loop) in EXPECTED_SPECS.items():
            spec = spec_for(state)
            assert isinstance(spec, AnimationSpec)
            assert spec.state is state
            assert spec.label == label
            assert spec.frame_count == frame_count
            assert spec.frame_duration_ms == duration_ms
            assert spec.loop is loop
            assert spec.duration_ms == frame_count * duration_ms
            assert state.label == label
            assert state.value == state.name.lower()

    def test_enum_construction_from_string(self):
        assert AnimationState("idle") is AnimationState.IDLE
        assert AnimationState("playing") is AnimationState.PLAYING
        with pytest.raises(ValueError):
            AnimationState("dancing")


class TestAnimationController:
    def test_initial_state_is_idle_and_not_running(self, qapp):
        controller = AnimationController()
        assert controller.state is AnimationState.IDLE
        assert controller.frame_index == 0
        assert controller.spec is ANIMATION_SPECS[AnimationState.IDLE]
        assert controller.is_running is False
        controller.stop()

    def test_play_emits_signals_and_advances_looping_animation(self, qapp):
        controller = AnimationController()
        frames: list[int] = []
        states: list[str] = []
        finished: list[str] = []
        controller.frameChanged.connect(lambda: frames.append(controller.frame_index))
        controller.stateChanged.connect(states.append)
        controller.finished.connect(finished.append)

        controller.play(AnimationState.IDLE)
        assert controller.is_running is True
        assert controller.frame_index == 0
        assert states == ["idle"]
        assert frames == [0]

        for _ in range(5):
            controller._advance()
        assert controller.frame_index == 5
        assert controller.is_running is True

        controller._advance()  # wraps around after the 6th frame
        assert controller.frame_index == 0
        assert controller.is_running is True
        assert finished == []

        for _ in range(12):
            controller._advance()
        assert controller.frame_index == 0
        assert finished == []
        controller.stop()
        assert controller.is_running is False

    @pytest.mark.parametrize("state", [AnimationState.EATING, AnimationState.HAPPY, AnimationState.ANGRY, AnimationState.PLAYING])
    def test_one_shot_animations_stop_on_last_frame_and_finish(self, qapp, state):
        controller = AnimationController()
        finished: list[str] = []
        controller.finished.connect(finished.append)

        controller.play(state)
        assert controller.is_running is True
        assert controller.frame_index == 0
        assert controller._timer.interval() == ANIMATION_SPECS[state].frame_duration_ms

        count = ANIMATION_SPECS[state].frame_count
        for expected in range(1, count):
            controller._advance()
            assert controller.frame_index == expected
            assert controller.is_running is True
            assert finished == []

        controller._advance()  # end of sequence
        assert controller.frame_index == count - 1
        assert controller.is_running is False
        assert finished == [state.value]

        # Extra calls do nothing because the timer is stopped.
        controller._advance()
        assert finished == [state.value]

    def test_play_accepts_state_strings_and_ignores_unknown(self, qapp, caplog):
        controller = AnimationController()
        controller.play("walking")
        assert controller.state is AnimationState.WALKING
        assert controller.frame_index == 0
        assert controller._timer.interval() == 115

        frames: list[int] = []
        controller.frameChanged.connect(lambda: frames.append(controller.frame_index))
        with caplog.at_level("WARNING"):
            controller.play("moonwalking")
            controller.play(123)  # type: ignore[arg-type]
        assert controller.state is AnimationState.WALKING
        assert frames == []
        assert "Unknown animation state" in caplog.text
        controller.stop()

    def test_play_restarts_current_state_and_updates_timer_interval(self, qapp):
        controller = AnimationController()
        controller.play(AnimationState.WALKING)
        controller._advance()
        controller._advance()
        assert controller.frame_index == 2

        controller.play(AnimationState.SLEEPING)
        assert controller.state is AnimationState.SLEEPING
        assert controller.frame_index == 0
        assert controller._timer.interval() == 450
        assert controller.is_running is True

        controller.play(AnimationState.SLEEPING)  # restart
        assert controller.frame_index == 0
        controller.stop()

    def test_stop_keeps_state_and_frame(self, qapp):
        controller = AnimationController()
        controller.play(AnimationState.HAPPY)
        controller._advance()
        controller.stop()
        assert controller.is_running is False
        assert controller.state is AnimationState.HAPPY
        assert controller.frame_index == 1


class TestSpriteLibraryFallback:
    def test_missing_assets_do_not_crash_and_fallback_is_used(self, qapp, tmp_path):
        library = SpriteLibrary(assets_dir=tmp_path / "does_not_exist")
        assert library.loaded_states == ()
        assert isinstance(library.renderer, PixelCatRenderer)

        for state, spec in ANIMATION_SPECS.items():
            assert library.has_assets(state) is False
            for frame_index in (0, spec.frame_count - 1):
                image = _render(library, state, frame_index)
                assert image.size().width() == config.PET_WINDOW_WIDTH
                assert image.size().height() == config.PET_WINDOW_HEIGHT
                opaque = _opaque_pixel_count(image)
                assert opaque > 500, f"{state.value} frame {frame_index} rendered empty"
                # The cat is drawn on a transparent background with no backdrop.
                assert image.pixelColor(0, 0).alpha() == 0
                # The bottom-left area outside the cat is transparent as well.
                assert image.pixelColor(1, config.PET_WINDOW_HEIGHT - 2).alpha() == 0

    def test_frame_indices_are_wrapped(self, qapp, tmp_path):
        library = SpriteLibrary(assets_dir=tmp_path / "missing")
        first = _rgba_bytes(_render(library, AnimationState.EATING, 0))
        wrapped = _rgba_bytes(_render(library, AnimationState.EATING, 8))
        assert first == wrapped

    def test_facing_left_mirrors_the_sprite(self, qapp, tmp_path):
        library = SpriteLibrary(assets_dir=tmp_path / "missing")
        right = _render(library, AnimationState.WALKING, 1, 1)
        left = _render(library, AnimationState.WALKING, 1, -1)
        assert _rgba_bytes(right) != _rgba_bytes(left)
        assert _opaque_pixel_count(right) == _opaque_pixel_count(left)
        # Every physical pixel column in a row must be mirrored exactly.
        w, h = right.width(), right.height()
        row = h // 2
        right_row = _rgba_bytes(right)[row * w * 4 : (row + 1) * w * 4]
        left_row = _rgba_bytes(left)[row * w * 4 : (row + 1) * w * 4]
        assert any(right_row[4 * x + 3] > 0 for x in range(w))
        for x in range(w):
            assert right_row[4 * x : 4 * x + 4] == left_row[4 * (w - 1 - x) : 4 * (w - 1 - x) + 4]

    def test_sad_overlay_adds_tear_pixels(self, qapp, tmp_path):
        library = SpriteLibrary(assets_dir=tmp_path / "missing")
        calm = _render(library, AnimationState.IDLE, 0, sad=False)
        sad = _render(library, AnimationState.IDLE, 0, sad=True)
        calm_bytes = _rgba_bytes(calm)
        sad_bytes = _rgba_bytes(sad)
        assert calm_bytes != sad_bytes
        changed = sum(1 for index in range(0, len(calm_bytes), 4) if calm_bytes[index : index + 4] != sad_bytes[index : index + 4])
        # A small tear on the cheek: a handful of 5x5 logical pixels change,
        # not a large repaint of the whole sprite.
        assert 10 <= changed <= 400
        assert changed < (180 * 160) // 20
        # The difference is present in both visual directions.
        left_calm = _rgba_bytes(_render(library, AnimationState.WALKING, 0, -1, sad=False))
        left_sad = _rgba_bytes(_render(library, AnimationState.WALKING, 0, -1, sad=True))
        assert left_calm != left_sad

    def test_corrupt_or_partial_asset_sets_fall_back_per_state(self, qapp, tmp_path):
        assets = tmp_path / "assets"
        idle_dir = assets / "idle"
        shutil.copytree(config.ASSETS_DIR / "idle", idle_dir)
        # Create only a few frames in another directory -> must be ignored.
        (assets / "walking").mkdir()
        shutil.copy(idle_dir / "frame_00.png", assets / "walking" / "frame_00.png")
        # A state with all files present but one corrupt -> must be ignored too.
        happy_dir = assets / "happy"
        happy_dir.mkdir()
        for index in range(6):
            (happy_dir / f"frame_{index:02d}.png").write_bytes(b"not a png")

        library = SpriteLibrary(assets_dir=assets)
        assert library.loaded_states == (AnimationState.IDLE,)
        assert library.has_assets(AnimationState.IDLE) is True
        assert library.has_assets(AnimationState.WALKING) is False
        assert library.has_assets(AnimationState.HAPPY) is False
        # Loaded state and fallback states both draw.
        assert _opaque_pixel_count(_render(library, AnimationState.IDLE)) > 500
        assert _opaque_pixel_count(_render(library, AnimationState.WALKING)) > 500
        assert _opaque_pixel_count(_render(library, AnimationState.HAPPY)) > 500


class TestGeneratedAssets:
    def test_generated_frames_load_from_disk(self, qapp):
        library = SpriteLibrary(assets_dir=config.ASSETS_DIR)
        assert library.loaded_states == tuple(ANIMATION_SPECS)
        for state, spec in ANIMATION_SPECS.items():
            assert library.has_assets(state) is True
            for index in range(spec.frame_count):
                path = config.ASSETS_DIR / state.value / f"frame_{index:02d}.png"
                assert path.is_file(), path

    def test_disk_frames_match_procedural_fallback_pixels(self, qapp, tmp_path):
        baked = SpriteLibrary(assets_dir=config.ASSETS_DIR)
        fallback = SpriteLibrary(assets_dir=tmp_path / "missing")
        for state in ANIMATION_SPECS:
            baked_image = _render(baked, state, 0)
            fallback_image = _render(fallback, state, 0)
            assert _rgba_bytes(baked_image) == _rgba_bytes(fallback_image), state.value
            assert _opaque_pixel_count(baked_image) > 500
