"""Procedural pixel-art renderer for Pixel, the orange Pixel Paws cat.

Every frame is composed from chunky grid-aligned "pixels" in a 36x32 logical
canvas.  The same renderer is used at runtime as a fallback and by
``tools/generate_assets.py`` to bake PNG frames into ``assets/``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

import config

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
ColorLike = str | tuple[int, int, int, int] | QColor

OUTLINE = "#3B2418"
ORANGE = "#F59B3D"
ORANGE_LIGHT = "#FFC05C"
ORANGE_DARK = "#D97A24"
CREAM = "#FFE9C5"
CREAM_LIGHT = "#FFF6E4"
PINK = "#F58EA0"
PINK_DARK = "#DD6C83"
BLUSH = "#F5A38B"
EYE = "#2B1B15"
WHITE = "#FFFFFF"
EYE_GLINT = "#8A5B3D"
SHADOW: tuple[int, int, int, int] = (40, 24, 15, 48)
HEART = "#F2647E"
HEART_LIGHT = "#FFD7DE"
HEART_SHADE = "#D64C69"
GOLD = "#FFD24C"
GOLD_LIGHT = "#FFF2B5"
RED = "#ED5347"
TEAR_BLUE = "#79CFF2"
TEAR_LIGHT = "#D7F3FF"
KIBBLE = "#A65E2E"
KIBBLE_DARK = "#7B421F"
KIBBLE_LIGHT = "#C98248"
BOWL_RED = "#E7604C"
BOWL_LIGHT = "#FF8D75"
BOWL_CREAM = "#FFE9C5"
TEAL = "#48C0C5"
TEAL_DARK = "#2B979D"
TEAL_LIGHT = "#9BE8E4"
ZZZ_BLUE = "#8FD9FF"
ZZZ_LIGHT = "#D9F4FF"

_COLOR_CACHE: dict[object, QColor] = {}


def qcolor(value: ColorLike) -> QColor:
    """Return a cached QColor for a hex string, RGBA tuple or QColor."""
    if isinstance(value, QColor):
        return QColor(value)
    cached = _COLOR_CACHE.get(value)
    if cached is not None:
        return cached
    if isinstance(value, tuple):
        color = QColor(*value)
    else:
        color = QColor(value)
    _COLOR_CACHE[value] = color
    return color


# ---------------------------------------------------------------------------
# Low-level pixel drawing primitives (all coordinates are logical pixels)
# ---------------------------------------------------------------------------
_ROUND_CACHE: dict[tuple[int, int, int], tuple[int, ...]] = {}


def _corner_insets(width: int, height: int, radius: int) -> tuple[int, ...]:
    """Row-by-row horizontal inset for a pixel rounded rectangle."""
    key = (width, height, radius)
    cached = _ROUND_CACHE.get(key)
    if cached is not None:
        return cached
    r = max(0, min(radius, width // 2, height // 2))
    if r == 0:
        result = (0,) * height
    else:
        # A quarter-circle is sampled with cell centres; R is slightly reduced
        # so corners look chunky rather than bloated at small pixel radii.
        cx = r - 0.5
        big_r = (r - 0.25) ** 2
        top: list[int] = []
        for row in range(r):
            dy = cx - row
            inset = 0
            if dy * dy < big_r:
                max_dx = math.sqrt(big_r - dy * dy)
                while inset < r and (cx - inset) > max_dx:
                    inset += 1
            top.append(inset)
        result = tuple(top + [0] * (height - 2 * r) + list(reversed(top)))
    _ROUND_CACHE[key] = result
    return result


def _px(p: QPainter, x: int, y: int, w: int, h: int, color: ColorLike) -> None:
    p.fillRect(QRect(int(x), int(y), int(w), int(h)), qcolor(color))


def _round_rect(
    p: QPainter, x: int, y: int, w: int, h: int, r: int, color: ColorLike
) -> None:
    """Fill a pixel-art rounded rectangle."""
    color_obj = qcolor(color)
    insets = _corner_insets(w, h, r)
    for row, inset in enumerate(insets):
        p.fillRect(QRect(x + inset, y + row, w - 2 * inset, 1), color_obj)


def _ellipse(
    p: QPainter, cx: float, cy: float, rx: float, ry: float, color: ColorLike
) -> None:
    """Fill an ellipse sampled on the logical pixel grid."""
    color_obj = qcolor(color)
    x0 = math.floor(cx - rx - 1)
    x1 = math.ceil(cx + rx + 1)
    y0 = math.floor(cy - ry - 1)
    y1 = math.ceil(cy + ry + 1)
    for y in range(y0, y1 + 1):
        spans: list[tuple[int, int]] = []
        start: int | None = None
        for x in range(x0, x1 + 1):
            nx = (x + 0.5 - cx) / rx
            ny = (y + 0.5 - cy) / ry
            inside = nx * nx + ny * ny <= 1.0
            if inside and start is None:
                start = x
            elif not inside and start is not None:
                spans.append((start, x - 1))
                start = None
        if start is not None:
            spans.append((start, x1))
        for a, b in spans:
            p.fillRect(QRect(a, y, b - a + 1, 1), color_obj)


def _spans(
    p: QPainter,
    rows: dict[int, tuple[int, int]],
    color: ColorLike,
    *,
    ox: int = 0,
    oy: int = 0,
    mirror: bool = False,
) -> None:
    """Draw horizontal spans ``{row: (x1, x2)}`` inclusive; optionally mirrored."""
    color_obj = qcolor(color)
    canvas_w = config.SPRITE_WIDTH
    for row, (x1, x2) in rows.items():
        if mirror:
            x1, x2 = canvas_w - 1 - x2, canvas_w - 1 - x1
        p.fillRect(QRect(x1 + ox, row + oy, x2 - x1 + 1, 1), color_obj)


def _mirror_spans(rows: dict[int, tuple[int, int]]) -> dict[int, tuple[int, int]]:
    canvas_w = config.SPRITE_WIDTH
    return {row: (canvas_w - 1 - x2, canvas_w - 1 - x1) for row, (x1, x2) in rows.items()}


def _bitmap(
    p: QPainter,
    rows: Sequence[str],
    x: int,
    y: int,
    fill: ColorLike,
    *,
    outline: ColorLike | None = None,
    shade: ColorLike | None = None,
    highlight: ColorLike | None = None,
) -> None:
    """Draw a character bitmap (``#`` = filled, anything else transparent).

    When *outline* is supplied, an 8-neighbour one-pixel outline is drawn first
    and the filled pixels are painted on top.
    """
    w = max(len(row) for row in rows) if rows else 0
    if outline is not None:
        outline_color = qcolor(outline)
        outline_cells: set[tuple[int, int]] = set()
        filled: set[tuple[int, int]] = set()
        for ry, row in enumerate(rows):
            for rx, char in enumerate(row):
                if char == "#":
                    filled.add((rx, ry))
        for rx, ry in filled:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    cell = (rx + dx, ry + dy)
                    if cell not in filled:
                        outline_cells.add(cell)
        for rx, ry in outline_cells:
            p.fillRect(QRect(x + rx, y + ry, 1, 1), outline_color)
        fill_color = qcolor(fill)
        for rx, ry in filled:
            p.fillRect(QRect(x + rx, y + ry, 1, 1), fill_color)
    else:
        fill_color = qcolor(fill)
        for ry, row in enumerate(rows):
            for rx, char in enumerate(row):
                if char == "#":
                    p.fillRect(QRect(x + rx, y + ry, 1, 1), fill_color)

    if shade is not None or highlight is not None:
        # Optional decorative overlays use bitmap letters: 's' = shade,
        # 'h' = highlight.  They are ignored in the main pass above.
        for ry, row in enumerate(rows):
            for rx, char in enumerate(row):
                if char == "s" and shade is not None:
                    p.fillRect(QRect(x + rx, y + ry, 1, 1), qcolor(shade))
                elif char == "h" and highlight is not None:
                    p.fillRect(QRect(x + rx, y + ry, 1, 1), qcolor(highlight))
    _ = w


# ===========================================================================
# The cat
# ===========================================================================
_EAR_OUTLINE: dict[int, tuple[int, int]] = {
    2: (9, 11),
    3: (8, 12),
    4: (7, 13),
    5: (7, 14),
    6: (6, 14),
    7: (6, 15),
    8: (5, 15),
    9: (5, 16),
    10: (5, 16),
}
_EAR_FILL: dict[int, tuple[int, int]] = {
    3: (9, 11),
    4: (8, 12),
    5: (8, 13),
    6: (7, 13),
    7: (7, 14),
    8: (6, 14),
    9: (6, 15),
    10: (6, 15),
}
_EAR_PINK: dict[int, tuple[int, int]] = {
    5: (10, 12),
    6: (9, 12),
    7: (9, 12),
    8: (9, 13),
    9: (10, 13),
}
_MUZZLE: tuple[tuple[int, int, int], ...] = (
    (16, 14, 21),
    (17, 13, 22),
    (18, 12, 23),
    (19, 13, 22),
)
_Z_BIG = ("#####", "...#.", "..#..", ".#...", "#####")
_Z_SMALL = ("###", ".#.", "###")
_HEART = ("#.#", "###", ".#.")  # 3x3 micro heart, scaled up via helper
_HEART_SMALL = (".#.#.", "#####", ".###.", "..#..")
_SPARKLE = ("..#..", "..#..", "##h##", "..#..", "..#..")


def _draw_shadow(p: QPainter, scale: float = 1.0) -> None:
    _ellipse(p, 18.0, 29.2, 10.5 * scale, 1.55, SHADOW)


def _draw_tail(p: QPainter, bob: int, sway: int) -> None:
    oy = bob
    # Outline silhouette (three chunky segments).
    _px(p, 25, 24 + oy, 4, 3, OUTLINE)
    _px(p, 28 + sway, 21 + oy, 3, 5, OUTLINE)
    _px(p, 26 + sway, 20 + oy, 3, 2, OUTLINE)
    # Orange inner stroke.
    _px(p, 26, 25 + oy, 3, 1, ORANGE)
    _px(p, 29 + sway, 22 + oy, 1, 3, ORANGE)
    _px(p, 27 + sway, 20 + oy, 1, 1, ORANGE_DARK)
    _px(p, 28 + sway, 20 + oy, 1, 1, ORANGE_LIGHT)


def _draw_ears(p: QPainter, bob: int, ear_drop: int) -> None:
    oy = bob + ear_drop
    for mirror in (False, True):
        _spans(p, _EAR_OUTLINE, OUTLINE, oy=oy, mirror=mirror)
        _spans(p, _EAR_FILL, ORANGE, oy=oy, mirror=mirror)
        _spans(p, _EAR_PINK, PINK, oy=oy, mirror=mirror)


def _draw_body(p: QPainter, bob: int) -> None:
    oy = bob
    _round_rect(p, 9, 17 + oy, 18, 13, 5, OUTLINE)
    _round_rect(p, 10, 18 + oy, 16, 11, 4, ORANGE)
    # Light catching the left shoulder.
    _px(p, 11, 20 + oy, 2, 3, ORANGE_LIGHT)
    # Cream belly.
    _round_rect(p, 13, 21 + oy, 10, 8, 3, CREAM)
    _round_rect(p, 14, 22 + oy, 4, 4, 2, CREAM_LIGHT)


def _draw_ear_tips(p: QPainter, bob: int, ear_drop: int) -> None:
    """Tiny tufts inside the ears; kept separate for easy tweaking."""
    oy = bob + ear_drop
    _spans(p, {4: (9, 10)}, ORANGE_LIGHT, oy=oy)
    _spans(p, {4: (25, 26)}, ORANGE_LIGHT, oy=oy)


def _draw_head_base(p: QPainter, bob: int) -> None:
    oy = bob
    _round_rect(p, 7, 7 + oy, 22, 14, 4, OUTLINE)
    _round_rect(p, 8, 8 + oy, 20, 12, 3, ORANGE)
    # Top-left shine.
    _px(p, 10, 9 + oy, 2, 1, ORANGE_LIGHT)
    _px(p, 9, 10 + oy, 1, 1, ORANGE_LIGHT)
    # Classic tabby stripes.
    _px(p, 12, 8 + oy, 2, 2, ORANGE_DARK)
    _px(p, 17, 8 + oy, 2, 3, ORANGE_DARK)
    _px(p, 22, 8 + oy, 2, 2, ORANGE_DARK)
    _px(p, 8, 14 + oy, 2, 1, ORANGE_DARK)
    _px(p, 26, 14 + oy, 2, 1, ORANGE_DARK)
    # Muzzle pads.
    for row, x1, x2 in _MUZZLE:
        _px(p, x1, row + oy, x2 - x1 + 1, 1, CREAM)
    # Soft muzzle highlight.
    _px(p, 15, 16 + oy, 5, 1, CREAM_LIGHT)


def _draw_paw(p: QPainter, x: int, y: int) -> None:
    _round_rect(p, x, y, 5, 5, 2, OUTLINE)
    _round_rect(p, x + 1, y + 1, 3, 3, 1, ORANGE)
    _px(p, x + 1, y + 2, 3, 1, CREAM_LIGHT)
    _px(p, x + 1, y + 3, 3, 1, CREAM)
    _px(p, x + 2, y + 3, 1, 1, OUTLINE)


def _draw_eye_open(p: QPainter, x: int, y: int) -> None:
    """A large glossy 4x5 eye with highlights from the top-left."""
    _px(p, x + 1, y, 2, 1, EYE)
    _px(p, x, y + 1, 4, 1, EYE)
    _px(p, x, y + 2, 4, 1, EYE)
    _px(p, x, y + 3, 4, 1, EYE)
    _px(p, x + 1, y + 4, 2, 1, EYE)
    _px(p, x + 1, y + 1, 1, 2, WHITE)
    _px(p, x + 2, y + 3, 1, 1, EYE_GLINT)


def _draw_eye_arc(p: QPainter, x: int, y: int, *, upward: bool) -> None:
    """Closed eye arc: happy ``^`` when upward, sleepy ``v`` otherwise."""
    if upward:
        _px(p, x, y + 3, 1, 1, OUTLINE)
        _px(p, x + 3, y + 3, 1, 1, OUTLINE)
        _px(p, x + 1, y + 2, 2, 1, OUTLINE)
    else:
        _px(p, x, y + 2, 1, 1, OUTLINE)
        _px(p, x + 3, y + 2, 1, 1, OUTLINE)
        _px(p, x + 1, y + 3, 2, 1, OUTLINE)


def _draw_eyes(p: QPainter, style: str, oy: int) -> None:
    y = 12 + oy
    left_x, right_x = 12, 20

    if style == "angry":
        # Slanted eyes: outer corners high, inner corners low.
        _px(p, left_x, y, 1, 1, EYE)
        _px(p, left_x, y + 1, 3, 1, EYE)
        _px(p, left_x, y + 2, 4, 1, EYE)
        _px(p, left_x, y + 3, 4, 1, EYE)
        _px(p, left_x + 1, y + 4, 2, 1, EYE)
        _px(p, left_x + 1, y + 2, 1, 2, WHITE)

        _px(p, right_x + 3, y, 1, 1, EYE)
        _px(p, right_x + 1, y + 1, 3, 1, EYE)
        _px(p, right_x, y + 2, 4, 1, EYE)
        _px(p, right_x, y + 3, 4, 1, EYE)
        _px(p, right_x + 1, y + 4, 2, 1, EYE)
        _px(p, right_x + 2, y + 2, 1, 2, WHITE)

        # Sharp eyebrows angled down toward the nose.
        _px(p, left_x - 1, y - 2, 3, 1, OUTLINE)
        _px(p, left_x + 2, y - 1, 2, 1, OUTLINE)
        _px(p, right_x + 2, y - 2, 3, 1, OUTLINE)
        _px(p, right_x, y - 1, 2, 1, OUTLINE)
        return

    if style == "happy":
        _draw_eye_arc(p, left_x, y, upward=True)
        _draw_eye_arc(p, right_x, y, upward=True)
        return

    if style in ("blink", "sleep"):
        _draw_eye_arc(p, left_x, y, upward=False)
        _draw_eye_arc(p, right_x, y, upward=False)
        return

    # Normal and sad share the big glossy eyes; sad adds worried brows.
    _draw_eye_open(p, left_x, y)
    _draw_eye_open(p, right_x, y)
    if style == "sad":
        _px(p, left_x, y - 2, 2, 1, OUTLINE)
        _px(p, left_x + 2, y - 3, 2, 1, OUTLINE)
        _px(p, right_x + 2, y - 2, 2, 1, OUTLINE)
        _px(p, right_x, y - 3, 2, 1, OUTLINE)


def _draw_nose_mouth(p: QPainter, style: str, oy: int) -> None:
    # Nose: two pixels, the left one catching a highlight.
    _px(p, 17, 17 + oy, 1, 1, "#FFC3CE")
    _px(p, 18, 17 + oy, 1, 1, PINK_DARK)

    if style == "open":
        _px(p, 16, 18 + oy, 4, 2, OUTLINE)
        _px(p, 17, 19 + oy, 2, 1, PINK)
    elif style == "sleep":
        _px(p, 17, 18 + oy, 2, 1, OUTLINE)
    elif style == "frown":
        _px(p, 17, 18 + oy, 2, 1, OUTLINE)
        _px(p, 16, 19 + oy, 1, 1, OUTLINE)
        _px(p, 19, 19 + oy, 1, 1, OUTLINE)
    else:  # "smile" - a tiny cat mouth
        _px(p, 16, 18 + oy, 1, 1, OUTLINE)
        _px(p, 19, 18 + oy, 1, 1, OUTLINE)
        _px(p, 17, 19 + oy, 2, 1, OUTLINE)


def _draw_blush(p: QPainter, oy: int) -> None:
    _px(p, 9, 16 + oy, 2, 2, BLUSH)
    _px(p, 25, 16 + oy, 2, 2, BLUSH)


def _draw_face(p: QPainter, bob: int, eyes: str, mouth: str, blush: bool = True) -> None:
    _draw_head_base(p, bob)
    if blush:
        _draw_blush(p, bob)
    _draw_eyes(p, eyes, bob)
    _draw_nose_mouth(p, mouth, bob)


def _draw_cat(
    p: QPainter,
    *,
    bob: int = 0,
    sx: int = 0,
    tail: int = 0,
    ear_drop: int = 0,
    eyes: str = "normal",
    mouth: str = "smile",
    left_lift: int = 0,
    right_lift: int = 0,
    left_dx: int = 0,
    right_dx: int = 0,
    shadow_scale: float = 1.0,
    blush: bool = True,
) -> None:
    """Draw the whole sitting cat (minus props) with the requested pose."""
    _draw_shadow(p, shadow_scale)
    p.save()
    p.translate(sx, 0)
    _draw_tail(p, bob, tail)
    _draw_ears(p, bob, ear_drop)
    _draw_ear_tips(p, bob, ear_drop)
    _draw_body(p, bob)
    _draw_face(p, bob, eyes, mouth, blush)
    _draw_paw(p, 12 + left_dx, 25 + bob - left_lift)
    _draw_paw(p, 19 + right_dx, 25 + bob - right_lift)
    p.restore()


# ---------------------------------------------------------------------------
# Props and floating effects
# ---------------------------------------------------------------------------
def _draw_heart(p: QPainter, x: int, y: int) -> None:
    for ry, row in enumerate(_HEART_SMALL):
        for rx, char in enumerate(row):
            if char == "#":
                _px(p, x + rx, y + ry, 1, 1, HEART)
    _px(p, x + 1, y + 1, 1, 1, HEART_LIGHT)
    _px(p, x + 3, y + 1, 1, 1, HEART_SHADE)


def _draw_sparkle(p: QPainter, x: int, y: int) -> None:
    _px(p, x + 2, y, 1, 1, GOLD)
    _px(p, x + 1, y + 1, 1, 1, GOLD)
    _px(p, x + 2, y + 1, 1, 1, OUTLINE)
    _px(p, x + 3, y + 1, 1, 1, GOLD)
    _px(p, x, y + 2, 1, 1, GOLD)
    _px(p, x + 1, y + 2, 1, 1, OUTLINE)
    _px(p, x + 2, y + 2, 1, 1, GOLD_LIGHT)
    _px(p, x + 3, y + 2, 1, 1, OUTLINE)
    _px(p, x + 4, y + 2, 1, 1, GOLD)
    _px(p, x + 1, y + 3, 1, 1, GOLD)
    _px(p, x + 2, y + 3, 1, 1, OUTLINE)
    _px(p, x + 3, y + 3, 1, 1, GOLD)
    _px(p, x + 2, y + 4, 1, 1, GOLD)


def _draw_food_bowl(p: QPainter, x: int, y: int, level: int) -> None:
    """An 11x6 coral pet bowl with a kibble mound; *level* is 0 (empty) to 3.

    ``(x, y)`` is the top-left of the rim.  The bowl is 11 pixels wide so it
    leaves a one-pixel transparent margin at the right edge of the 36px grid
    when placed at ``x = 24``.
    """
    # Bowl body (drawn first so the rim can overlap it).
    _round_rect(p, x + 1, y + 1, 9, 5, 2, OUTLINE)
    _round_rect(p, x + 2, y + 2, 7, 3, 1, BOWL_RED)
    _px(p, x + 3, y + 3, 5, 1, BOWL_LIGHT)
    _px(p, x + 3, y + 4, 1, 1, BOWL_CREAM)
    _px(p, x + 5, y + 4, 1, 1, BOWL_CREAM)
    _px(p, x + 7, y + 4, 1, 1, BOWL_CREAM)
    # Chunky rim.
    _round_rect(p, x, y, 11, 3, 1, OUTLINE)
    _px(p, x + 1, y + 1, 9, 1, BOWL_LIGHT)
    _px(p, x + 1, y + 1, 3, 1, BOWL_CREAM)

    # Kibble heaped above the rim, shrinking as Pixel eats.
    if level >= 3:
        _px(p, x + 4, y - 4, 3, 1, KIBBLE_LIGHT)
        _px(p, x + 2, y - 3, 7, 1, KIBBLE)
        _px(p, x + 1, y - 2, 9, 1, KIBBLE)
        _px(p, x + 1, y - 1, 9, 1, KIBBLE_DARK)
        _px(p, x + 3, y - 3, 1, 1, KIBBLE_DARK)
        _px(p, x + 6, y - 3, 2, 1, KIBBLE_LIGHT)
        _px(p, x + 2, y - 2, 2, 1, KIBBLE_LIGHT)
        _px(p, x + 6, y - 2, 1, 1, KIBBLE_DARK)
        _px(p, x + 4, y - 1, 2, 1, KIBBLE)
        _px(p, x + 8, y - 1, 1, 1, KIBBLE_LIGHT)
    elif level == 2:
        _px(p, x + 4, y - 3, 3, 1, KIBBLE_LIGHT)
        _px(p, x + 2, y - 2, 7, 1, KIBBLE)
        _px(p, x + 3, y - 1, 6, 1, KIBBLE_DARK)
        _px(p, x + 3, y - 2, 2, 1, KIBBLE_LIGHT)
        _px(p, x + 6, y - 2, 1, 1, KIBBLE_DARK)
        _px(p, x + 5, y - 1, 2, 1, KIBBLE)
    elif level == 1:
        _px(p, x + 4, y - 2, 3, 1, KIBBLE_LIGHT)
        _px(p, x + 3, y - 1, 5, 1, KIBBLE)
        _px(p, x + 3, y - 1, 1, 1, KIBBLE_DARK)
        _px(p, x + 6, y - 1, 1, 1, KIBBLE_DARK)


def _draw_yarn(p: QPainter, x: int, y: int, phase: int) -> None:
    """A 7x7 teal ball of yarn with a simple two-frame spinning pattern."""
    _round_rect(p, x, y, 7, 7, 3, OUTLINE)
    _round_rect(p, x + 1, y + 1, 5, 5, 2, TEAL)
    # Glossy highlight.
    _px(p, x + 2, y + 2, 2, 1, TEAL_LIGHT)
    _px(p, x + 1, y + 3, 1, 1, TEAL_LIGHT)
    if phase % 2 == 0:
        _px(p, x + 4, y + 2, 1, 1, TEAL_DARK)
        _px(p, x + 3, y + 3, 2, 1, TEAL_DARK)
        _px(p, x + 2, y + 4, 2, 1, TEAL_DARK)
        _px(p, x + 4, y + 4, 1, 1, TEAL_LIGHT)
        _px(p, x + 4, y + 5, 1, 1, TEAL_DARK)
    else:
        _px(p, x + 2, y + 2, 1, 1, TEAL_DARK)
        _px(p, x + 3, y + 3, 2, 1, TEAL_DARK)
        _px(p, x + 4, y + 4, 1, 1, TEAL_DARK)
        _px(p, x + 3, y + 4, 1, 1, TEAL_LIGHT)
        _px(p, x + 2, y + 5, 1, 1, TEAL_DARK)


def _draw_zzz(p: QPainter, big: bool, x: int, y: int) -> None:
    rows = _Z_BIG if big else _Z_SMALL
    _bitmap(p, rows, x, y, ZZZ_BLUE, outline=OUTLINE)


def _draw_anger_mark(p: QPainter, x: int, y: int) -> None:
    _bitmap(p, (".#.", "###", ".#."), x, y, RED, outline=OUTLINE)
    _px(p, x + 1, y + 1, 1, 1, "#FFB09E")


def _draw_crumbs(p: QPainter, points: Sequence[tuple[int, int]]) -> None:
    for i, (x, y) in enumerate(points):
        color = KIBBLE_LIGHT if i % 2 == 0 else KIBBLE
        _px(p, x, y, 1, 1, color)


# ---------------------------------------------------------------------------
# Animation frame composition
# ---------------------------------------------------------------------------
def _render_idle(p: QPainter, f: int) -> None:
    bob = (0, -1, -1, 0, 0, 0)[f]
    sway = (0, 1, 1, 0, -1, -1)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=sway,
        eyes="blink" if f == 3 else "normal",
        mouth="smile",
        shadow_scale=1.0 if bob == 0 else 0.965,
    )


def _render_walking(p: QPainter, f: int) -> None:
    bob = (0, -1, 0, 0, -1, 0)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=(-1, 0, 1, 1, 0, -1)[f],
        eyes="normal",
        mouth="smile",
        left_lift=(1, 2, 1, 0, 0, 0)[f],
        right_lift=(0, 0, 0, 1, 2, 1)[f],
        left_dx=(1, 1, 0, 0, 0, 0)[f],
        right_dx=(0, 0, 0, 1, 1, 0)[f],
        shadow_scale=0.95 if bob else 1.0,
    )


def _render_sleeping(p: QPainter, f: int) -> None:
    bob = (1, 1, 1, 2, 2, 1)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=0,
        ear_drop=1,
        eyes="sleep",
        mouth="sleep",
        blush=False,
    )
    if f == 1:
        _draw_zzz(p, False, 30, 11)
    elif f == 2:
        _draw_zzz(p, False, 30, 8)
    elif f == 3:
        _draw_zzz(p, True, 29, 5)
    elif f == 4:
        _draw_zzz(p, True, 29, 3)
    elif f == 5:
        _draw_zzz(p, True, 29, 1)


_EATING_CRUMBS: dict[int, tuple[tuple[int, int], ...]] = {
    2: ((21, 19),),
    3: ((22, 21), (20, 20)),
    4: ((22, 22),),
    5: ((20, 23),),
}


def _render_eating(p: QPainter, f: int) -> None:
    bob = (0, 0, 1, 1, 1, 0, 0, -1)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=(0, 1, 1, 0, -1, -1, 0, 0)[f],
        eyes="normal" if f == 0 else "happy",
        mouth=("smile", "open", "smile", "open", "smile", "open", "open", "smile")[f],
        shadow_scale=0.96 if bob < 0 else 1.0,
    )
    _draw_crumbs(p, _EATING_CRUMBS.get(f, ()))
    _draw_food_bowl(p, 24, 25, level=(3, 3, 2, 2, 1, 1, 0, 0)[f])
    if f == 6:
        _draw_sparkle(p, 1, 7)
    elif f == 7:
        _draw_heart(p, 1, 4)


def _render_happy(p: QPainter, f: int) -> None:
    bob = (0, -1, -2, -1, 0, -1)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=(0, 1, 1, 0, -1, -1)[f],
        eyes="happy",
        mouth="open",
        shadow_scale=(1.0, 0.95, 0.86, 0.94, 1.0, 0.95)[f],
    )
    hearts: tuple[tuple[tuple[int, int], ...], ...] = (
        ((1, 4),),
        ((0, 1), (31, 6)),
        ((1, 0), (30, 2)),
        ((31, 1),),
        ((2, 3),),
        ((31, 5),),
    )
    for hx, hy in hearts[f]:
        _draw_heart(p, hx, hy)
    sparkles: dict[int, tuple[tuple[int, int], ...]] = {
        1: ((31, 9),),
        3: ((0, 8),),
        4: ((31, 7),),
    }
    for sx_, sy_ in sparkles.get(f, ()):
        _draw_sparkle(p, sx_, sy_)


def _render_angry(p: QPainter, f: int) -> None:
    _draw_cat(
        p,
        bob=0,
        sx=(0, 1, 0, -1, 0, 0)[f],
        tail=(1, -1, 1, -1, 0, 1)[f],
        ear_drop=2,
        eyes="angry",
        mouth="frown",
    )
    _draw_anger_mark(p, 31, (4, 3, 4, 5, 4, 3)[f])


_BALL_POS: tuple[tuple[int, int], ...] = (
    (28, 25),
    (29, 23),
    (29, 20),
    (29, 23),
    (28, 25),
    (29, 24),
)


def _render_playing(p: QPainter, f: int) -> None:
    bob = (0, -1, -1, 0, 0, -1)[f]
    _draw_cat(
        p,
        bob=bob,
        tail=(-1, 0, 1, 1, 0, -1)[f],
        eyes=("normal", "normal", "happy", "normal", "normal", "happy")[f],
        mouth="open",
        left_lift=(0, 0, 0, 0, 1, 0)[f],
        right_lift=(2, 1, 0, 1, 2, 1)[f],
        right_dx=(1, 1, 0, 0, 1, 1)[f],
        shadow_scale=(1.0, 0.96, 0.92, 1.0, 0.98, 0.96)[f],
    )
    bx, by = _BALL_POS[f]
    _draw_yarn(p, bx, by, phase=f)
    if f == 2:
        _draw_sparkle(p, 0, 7)


_RENDERERS = {
    "idle": _render_idle,
    "walking": _render_walking,
    "sleeping": _render_sleeping,
    "eating": _render_eating,
    "happy": _render_happy,
    "angry": _render_angry,
    "playing": _render_playing,
}

# Frame counts mirror ANIMATION_SPECS in animations.py.  Duplicated here so
# the drawing module stays free of imports from animations.py (no cycle).
_FRAME_COUNTS = {
    "idle": 6,
    "walking": 6,
    "sleeping": 6,
    "eating": 8,
    "happy": 6,
    "angry": 6,
    "playing": 6,
}


def _state_name(state: object) -> str:
    if hasattr(state, "value"):
        return str(getattr(state, "value"))
    return str(state)


def render_frame(painter: QPainter, state: object, frame_index: int) -> None:
    """Draw one logical frame onto *painter* (already scaled to logical grid)."""
    name = _state_name(state)
    renderer = _RENDERERS.get(name, _render_idle)
    count = _FRAME_COUNTS.get(name, 6)
    painter.setPen(Qt.PenStyle.NoPen)
    renderer(painter, int(frame_index) % count)


class PixelCatRenderer:
    """Stateless renderer used by the live widget and the asset generator."""

    def paint_frame(
        self,
        painter: QPainter,
        state: object,
        frame_index: int,
        target_rect: QRectF | QRect | None = None,
        facing: int = 1,
    ) -> None:
        """Paint one crisp, optionally mirrored frame into *target_rect*."""
        rect = target_rect or QRectF(
            0, 0, config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT
        )
        rect = QRectF(rect)
        if rect.width() <= 0 or rect.height() <= 0:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width() / config.SPRITE_WIDTH, rect.height() / config.SPRITE_HEIGHT)
        if facing < 0:
            painter.translate(config.SPRITE_WIDTH, 0)
            painter.scale(-1, 1)
        render_frame(painter, state, frame_index)
        painter.restore()

    def paint_tear(
        self,
        painter: QPainter,
        target_rect: QRectF | QRect | None = None,
        facing: int = 1,
    ) -> None:
        """Overlay a small glistening tear on the cat's right cheek."""
        rect = QRectF(
            target_rect
            or QRect(0, 0, config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT)
        )
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.translate(rect.x(), rect.y())
        painter.scale(rect.width() / config.SPRITE_WIDTH, rect.height() / config.SPRITE_HEIGHT)
        if facing < 0:
            painter.translate(config.SPRITE_WIDTH, 0)
            painter.scale(-1, 1)
        _px(painter, 25, 17, 1, 1, TEAR_LIGHT)
        _px(painter, 24, 18, 1, 1, TEAR_LIGHT)
        _px(painter, 25, 18, 1, 1, TEAR_BLUE)
        _px(painter, 24, 19, 1, 1, TEAR_BLUE)
        _px(painter, 25, 19, 1, 2, TEAR_BLUE)
        _px(painter, 24, 20, 1, 1, TEAR_BLUE)
        painter.restore()

    def render_image(
        self,
        state: object,
        frame_index: int,
        scale: int = config.PIXEL_SCALE,
        facing: int = 1,
        background: QColor | None = None,
    ) -> QImage:
        """Render a frame into a new ARGB QImage (used for assets/tests)."""
        scale = max(1, int(scale))
        image = QImage(
            config.SPRITE_WIDTH * scale,
            config.SPRITE_HEIGHT * scale,
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        if background is not None:
            painter.fillRect(image.rect(), background)
        self.paint_frame(
            painter,
            state,
            frame_index,
            QRectF(0, 0, image.width(), image.height()),
            facing=facing,
        )
        painter.end()
        return image

