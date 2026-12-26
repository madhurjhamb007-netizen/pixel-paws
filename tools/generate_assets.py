"""Bake Pixel Paws sprite frames into ``assets/``.

Usage (from the project root)::

    python tools/generate_assets.py

The script uses the same procedural pixel-art renderer that powers the live
fallback, so generated files and fallback visuals are identical.  Runtime
frames are transparent PNGs (``frame_00.png`` ...); ``preview.gif`` files and
``assets/preview.png`` are human-friendly previews created with Pillow when
it is installed.  Pillow is optional: without it, PNG frames are still made.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Rendering is purely raster-based, so no real display is needed.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

import config  # noqa: E402
from animations import ANIMATION_SPECS, AnimationState, SpriteLibrary  # noqa: E402
from pixel_art import PixelCatRenderer  # noqa: E402

PREVIEW_BACKGROUND = (247, 232, 208)
KEY_FRAMES: dict[AnimationState, int] = {
    AnimationState.IDLE: 0,
    AnimationState.WALKING: 1,
    AnimationState.SLEEPING: 3,
    AnimationState.EATING: 3,
    AnimationState.HAPPY: 2,
    AnimationState.ANGRY: 0,
    AnimationState.PLAYING: 2,
}


def _write_previews(renderer: PixelCatRenderer) -> bool:
    """Create animated GIF previews and a contact sheet using Pillow."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("Pillow not installed - skipping GIF previews (PNG frames are complete).")
        return False

    assets_dir = ROOT / "assets"
    size = (config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT)

    for state, spec in ANIMATION_SPECS.items():
        gif_frames: list[Image.Image] = []
        for index in range(spec.frame_count):
            canvas = Image.new("RGB", size, PREVIEW_BACKGROUND)
            # Render on an opaque background so GIF frames need no alpha tricks.
            qimage = renderer.render_image(
                state.value, index, scale=config.PIXEL_SCALE
            ).convertToFormat(QImage.Format.Format_RGBA8888)
            raw = bytes(qimage.constBits())
            sprite = Image.frombytes("RGBA", size, raw, "raw", "RGBA", qimage.bytesPerLine())
            canvas.paste(sprite, (0, 0), sprite)
            gif_frames.append(canvas)
        gif_frames[0].save(
            assets_dir / state.value / "preview.gif",
            save_all=True,
            append_images=gif_frames[1:],
            duration=spec.frame_duration_ms,
            loop=0,
            optimize=False,
        )

    # Contact sheet: one representative frame per state.
    cell_w, cell_h, gap, label_h = size[0], size[1], 12, 26
    cols = 4
    rows = 2
    sheet = Image.new(
        "RGB",
        (cols * cell_w + (cols + 1) * gap, rows * (cell_h + label_h) + (rows + 1) * gap),
        (255, 246, 233),
    )
    draw = ImageDraw.Draw(sheet)
    for i, (state, spec) in enumerate(ANIMATION_SPECS.items()):
        col, row = i % cols, i // cols
        x = gap + col * (cell_w + gap)
        y = gap + row * (cell_h + label_h + gap)
        qimage = renderer.render_image(
            state.value, KEY_FRAMES[state], scale=config.PIXEL_SCALE
        ).convertToFormat(QImage.Format.Format_RGBA8888)
        raw = bytes(qimage.constBits())
        sprite = Image.frombytes("RGBA", size, raw, "raw", "RGBA", qimage.bytesPerLine())
        cell = Image.new("RGB", size, PREVIEW_BACKGROUND)
        cell.paste(sprite, (0, 0), sprite)
        sheet.paste(cell, (x, y + label_h))
        draw.rectangle([x, y, x + cell_w - 1, y + label_h + cell_h - 1], outline=(59, 36, 24), width=2)
        draw.text((x + 8, y + 6), f"{state.label}  ({spec.frame_count} frames)", fill=(59, 36, 24))
    sheet.save(assets_dir / "preview.png")
    return True


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    renderer = PixelCatRenderer()
    total_frames = 0

    for state, spec in ANIMATION_SPECS.items():
        state_dir = config.ASSETS_DIR / state.value
        state_dir.mkdir(parents=True, exist_ok=True)
        for old in state_dir.glob("frame_*.png"):
            old.unlink()
        for index in range(spec.frame_count):
            image = renderer.render_image(state.value, index, scale=config.PIXEL_SCALE)
            path = state_dir / f"frame_{index:02d}.png"
            if not image.save(str(path), "PNG"):
                print(f"ERROR: could not write {path}", file=sys.stderr)
                return 1
            total_frames += 1
        print(f"{state.label:<9} -> {spec.frame_count} frames ({spec.frame_duration_ms} ms each)")

    previews = _write_previews(renderer)
    library = SpriteLibrary(renderer, config.ASSETS_DIR)
    print(f"Wrote {total_frames} PNG frames into {config.ASSETS_DIR}")
    print(f"Loaded back {len(library.loaded_states)}/{len(ANIMATION_SPECS)} states from disk")
    if previews:
        print("Wrote preview.gif for every state and assets/preview.png")
    _ = app  # keep the QGuiApplication alive until rendering is done
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
