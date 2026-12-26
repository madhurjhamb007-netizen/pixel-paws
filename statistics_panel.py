"""A compact, custom-painted statistics card for Pixel Paws.

The panel is a separate frameless tool window.  It never owns pet state:
``PetController`` pushes a read-only snapshot into :meth:`update_snapshot`
whenever statistics, animation state or counters change.  Closing the panel
only hides it; the desktop pet keeps running.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

import config
from window_effects import clear_native_window_frame

# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
_OUTLINE = QColor("#3B2418")
_CARD = QColor("#FFF7E8")
_CARD_SHADOW = QColor(40, 24, 15, 62)
_MUTED = QColor("#8C6A52")
_PILL = QColor("#3B2418")
_PILL_LABEL = QColor("#FFD08A")
_CREAM = QColor("#FFF7E8")
_DIVIDER = QColor("#E4CFB2")
_TILE = QColor("#FFEDD2")
_TILE_SHADOW = QColor("#E4CDAE")
_TILE_LABEL = QColor("#765540")
_WARN = QColor("#D24E37")
_BAR_BG = QColor("#E8D4B6")
_BAR_FRAME = QColor("#F4E7D3")
_ACCENT_ORANGE = QColor("#F59B3D")
_ACCENT_PINK = QColor("#F2647E")
_ACCENT_TEAL = QColor("#3FBBC0")
_CLOSE_BG = QColor("#FFEACB")
_CLOSE_HOVER = QColor("#F2647E")

# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
PANEL_WIDTH = 348
PANEL_HEIGHT = 424
_CARD_X = 6
_CARD_Y = 6
_CARD_W = 336
_CARD_H = 408
_SHADOW = 4
_CONTENT_X = 26
_CONTENT_W = 296
_CONTENT_RIGHT = _CONTENT_X + _CONTENT_W  # 322
_CLOSE_RECT = QRect(298, 22, 28, 28)
_DIVIDER_TOP_Y = 70
_DIVIDER_BOTTOM_Y = 291
_STATE_PILL = QRect(_CONTENT_X, 82, _CONTENT_W, 38)
_BARS_TOP = 134
_BAR_ROW_STEP = 52
_BAR_HEIGHT = 18
_TILES_TOP = 306
_TILES_HEIGHT = 88
_TILES_GAP = 8

_STAT_ROWS: tuple[tuple[str, str, QColor, str], ...] = (
    ("hunger", "Hunger", _ACCENT_ORANGE, "high"),
    ("happiness", "Happiness", _ACCENT_PINK, "low"),
    ("energy", "Energy", _ACCENT_TEAL, "low"),
)


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return _clamp(number) if math.isfinite(number) else default


def _safe_count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _font(
    point_size: float,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    spacing: float = 0.0,
) -> QFont:
    font = QFont("Segoe UI")
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


class StatisticsPanel(QWidget):
    """Frameless warm-palette card showing meters and lifetime counters."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(PANEL_WIDTH, PANEL_HEIGHT)
        self.setWindowTitle(f"{config.APP_NAME} - Pet Statistics")
        self.setMouseTracking(True)

        self._snapshot: dict[str, Any] = {
            "hunger": config.DEFAULT_HUNGER,
            "happiness": config.DEFAULT_HAPPINESS,
            "energy": config.DEFAULT_ENERGY,
            "state_label": "Idle",
            "condition_label": "Content",
            "total_interactions": 0,
            "feeding_count": 0,
            "playing_count": 0,
        }
        self._hover_close = False
        self._dragging = False
        self._drag_offset = QPoint()

        # Fonts are reused each paint.
        self._font_title = _font(17.0, QFont.Weight.Bold)
        self._font_subtitle = _font(7.5, QFont.Weight.Bold, spacing=1.2)
        self._font_pill_label = _font(7.5, QFont.Weight.Bold, spacing=1.0)
        self._font_pill_value = _font(10.5, QFont.Weight.Bold)
        self._font_label = _font(10.5, QFont.Weight.DemiBold)
        self._font_value = _font(10.0, QFont.Weight.DemiBold)
        self._font_number = _font(20.0, QFont.Weight.Bold)
        self._font_tile_label = _font(7.5, QFont.Weight.DemiBold)
        clear_native_window_frame(self)

    # ------------------------------------------------------------------
    # Data feed
    # ------------------------------------------------------------------
    @property
    def snapshot(self) -> dict[str, Any]:
        """Return a copy of the most recently displayed snapshot."""
        return dict(self._snapshot)

    def update_snapshot(self, snapshot: Mapping[str, Any]) -> None:
        """Replace the displayed values with a validated copy of *snapshot*."""
        if not isinstance(snapshot, Mapping):
            return
        previous = self._snapshot
        self._snapshot = {
            "hunger": _safe_float(snapshot.get("hunger"), previous["hunger"]),
            "happiness": _safe_float(snapshot.get("happiness"), previous["happiness"]),
            "energy": _safe_float(snapshot.get("energy"), previous["energy"]),
            "state_label": str(snapshot.get("state_label") or previous["state_label"]),
            "condition_label": str(
                snapshot.get("condition_label") or previous["condition_label"]
            ),
            "total_interactions": _safe_count(
                snapshot.get("total_interactions", previous["total_interactions"])
            ),
            "feeding_count": _safe_count(
                snapshot.get("feeding_count", previous["feeding_count"])
            ),
            "playing_count": _safe_count(
                snapshot.get("playing_count", previous["playing_count"])
            ),
        }
        if self.isVisible():
            self.update()

    def _state_text(self) -> str:
        state = self._snapshot["state_label"] or "Idle"
        condition = self._snapshot["condition_label"] or "Content"
        if condition.lower() == state.lower():
            return state
        return f"{state} · {condition}"

    # ------------------------------------------------------------------
    # Window behaviour
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        """Closing only hides the panel; the application keeps running."""
        event.accept()
        self.closed.emit()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self._set_hover_close(False)
        super().hideEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        if _CLOSE_RECT.contains(pos):
            self.close()
            event.accept()
            return
        self._dragging = True
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(self._clamped_position(target, event.globalPosition().toPoint()))
            event.accept()
            return
        self._set_hover_close(_CLOSE_RECT.contains(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            hovering = _CLOSE_RECT.contains(event.position().toPoint())
            self._set_hover_close(hovering)
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if hovering
                else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self._dragging:
            self._set_hover_close(False)
        super().leaveEvent(event)

    def _set_hover_close(self, hover: bool) -> None:
        if hover == self._hover_close:
            return
        self._hover_close = hover
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def _clamped_position(self, pos: QPoint, reference: QPoint) -> QPoint:
        """Keep at least the card fully inside the active screen while dragging."""
        screen = QApplication.screenAt(reference) or QApplication.primaryScreen()
        if screen is None:
            return pos
        area = screen.availableGeometry()
        x = max(area.left(), min(area.right() - self.width() + 1, pos.x()))
        y = max(area.top(), min(area.bottom() - self.height() + 1, pos.y()))
        return QPoint(x, y)

    # ------------------------------------------------------------------
    # Painting helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _draw_paw_icon(painter: QPainter, x: int, y: int) -> None:
        """Small orange paw print next to the title."""
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_ACCENT_ORANGE)
        # Four toes.
        painter.drawRoundedRect(QRectF(x + 0, y + 6, 5, 7), 2.5, 2.5)
        painter.drawRoundedRect(QRectF(x + 5, y + 1, 5, 7), 2.5, 2.5)
        painter.drawRoundedRect(QRectF(x + 10, y + 1, 5, 7), 2.5, 2.5)
        painter.drawRoundedRect(QRectF(x + 15, y + 6, 5, 7), 2.5, 2.5)
        # Main pad.
        painter.drawRoundedRect(QRectF(x + 3, y + 10, 14, 10), 5, 5)
        painter.restore()

    @staticmethod
    def _draw_divider(painter: QPainter, y: int) -> None:
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_DIVIDER)
        for x in range(_CONTENT_X, _CONTENT_RIGHT - 2, 8):
            painter.fillRect(QRect(x, y, 4, 2), _DIVIDER)
        painter.restore()

    @staticmethod
    def _draw_close_button(painter: QPainter, hover: bool) -> None:
        rect = QRectF(_CLOSE_RECT)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setBrush(_CLOSE_HOVER if hover else _CLOSE_BG)
        painter.setPen(QPen(_OUTLINE, 2.0))
        painter.drawRoundedRect(rect, 8, 8)
        pen = QPen(_CREAM if hover else _OUTLINE, 2.4)
        pen.setCapStyle(Qt.PenCapStyle.SquareCap)
        painter.setPen(pen)
        left, top = _CLOSE_RECT.left() + 9, _CLOSE_RECT.top() + 9
        right, bottom = _CLOSE_RECT.right() - 8, _CLOSE_RECT.bottom() - 8
        painter.drawLine(left, top, right, bottom)
        painter.drawLine(right, top, left, bottom)
        painter.restore()

    @staticmethod
    def _draw_progress_bar(
        painter: QPainter, x: int, y: int, w: int, h: int, value: float, color: QColor
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        frame = QPainterPath()
        frame.addRoundedRect(QRectF(x, y, w, h), 7, 7)
        painter.fillPath(frame, _BAR_FRAME)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_OUTLINE, 2.0))
        painter.drawPath(frame)

        # Ten chunky segments with a fractional fill on the current segment.
        inner_x = x + 4
        inner_y = y + 4
        inner_w = w - 8
        inner_h = h - 8
        gap = 3
        seg_w = (inner_w - gap * 9) / 10.0
        clamped = _clamp(value)
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(10):
            left = int(round(inner_x + index * (seg_w + gap)))
            right = int(round(inner_x + index * (seg_w + gap) + seg_w))
            segment_w = max(1, right - left)
            painter.setBrush(_BAR_BG)
            painter.drawRoundedRect(QRectF(left, inner_y, segment_w, inner_h), 2.2, 2.2)

            filled = _clamp((clamped - index * 10.0) / 10.0, 0.0, 1.0)
            if filled > 0.0:
                fill_w = max(1, int(round(segment_w * filled)))
                painter.setBrush(color)
                painter.drawRoundedRect(
                    QRectF(left, inner_y, fill_w, inner_h), 2.2, 2.2
                )
                # A small gloss strip keeps the bar lively without gradients.
                if fill_w >= 5:
                    gloss = QColor(255, 255, 255, 70)
                    painter.setBrush(gloss)
                    painter.drawRoundedRect(
                        QRectF(left + 2, inner_y + 1, fill_w - 4, 2), 1.0, 1.0
                    )
        painter.restore()

    @staticmethod
    def _draw_counter_tile(
        painter: QPainter, x: int, y: int, w: int, h: int, count: int, label: str
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # Cookie shadow.
        shadow = QPainterPath()
        shadow.addRoundedRect(QRectF(x + 2, y + 3, w, h), 10, 10)
        painter.fillPath(shadow, _TILE_SHADOW)
        # Tile.
        tile = QPainterPath()
        tile.addRoundedRect(QRectF(x, y, w, h), 10, 10)
        painter.fillPath(tile, _TILE)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_OUTLINE, 2.0))
        painter.drawPath(tile)

        value_text = f"{count:,}"
        number_font = _font(20.0 if len(value_text) <= 4 else 14.0, QFont.Weight.Bold)
        painter.setFont(number_font)
        painter.setPen(_OUTLINE)
        painter.drawText(
            QRect(x, y + 9, w, 34),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            value_text,
        )
        painter.setFont(_font(7.5, QFont.Weight.DemiBold))
        painter.setPen(_TILE_LABEL)
        painter.drawText(
            QRect(x + 2, y + 50, w - 4, 26),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            label,
        )
        painter.restore()

    @staticmethod
    def _tile_widths(total: int) -> list[tuple[int, int]]:
        """Split *total* into three tile widths with two fixed gaps."""
        usable = total - 2 * _TILES_GAP
        first = usable // 3
        second = usable - first * 2
        return [(first, 0), (second, 0), (first, 0)]

    # ------------------------------------------------------------------
    # Paint
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)

        # Card with a soft offset shadow.
        shadow_path = QPainterPath()
        shadow_path.addRoundedRect(
            QRectF(_CARD_X + _SHADOW, _CARD_Y + _SHADOW, _CARD_W, _CARD_H), 18, 18
        )
        painter.fillPath(shadow_path, _CARD_SHADOW)

        card_path = QPainterPath()
        card_path.addRoundedRect(QRectF(_CARD_X, _CARD_Y, _CARD_W, _CARD_H), 18, 18)
        painter.fillPath(card_path, _CARD)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_OUTLINE, 3.0))
        painter.drawPath(card_path)

        # Header.
        self._draw_paw_icon(painter, _CONTENT_X, 23)
        painter.setPen(_OUTLINE)
        painter.setFont(self._font_title)
        painter.drawText(
            QRect(_CONTENT_X + 28, 13, 220, 32),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "Pixel Paws",
        )
        painter.setPen(_MUTED)
        painter.setFont(self._font_subtitle)
        painter.drawText(
            QRect(_CONTENT_X + 29, 43, 200, 18),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "PET STATISTICS",
        )
        self._draw_close_button(painter, self._hover_close)
        self._draw_divider(painter, _DIVIDER_TOP_Y)

        # Current state pill.
        pill_path = QPainterPath()
        pill_path.addRoundedRect(QRectF(_STATE_PILL), 10, 10)
        painter.fillPath(pill_path, _PILL)
        painter.setPen(_PILL_LABEL)
        painter.setFont(self._font_pill_label)
        painter.drawText(
            QRect(_STATE_PILL.left() + 14, _STATE_PILL.top(), 112, _STATE_PILL.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "CURRENT STATE",
        )
        painter.setPen(_CREAM)
        painter.setFont(self._font_pill_value)
        painter.drawText(
            QRect(
                _STATE_PILL.left() + 124,
                _STATE_PILL.top(),
                _STATE_PILL.width() - 138,
                _STATE_PILL.height(),
            ),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            self._state_text(),
        )

        # Three meter rows.
        thresholds = {
            "hunger": (config.HUNGER_THRESHOLD, "high"),
            "happiness": (config.SAD_THRESHOLD, "low"),
            "energy": (config.LOW_ENERGY_THRESHOLD, "low"),
        }
        for row, (key, label, color, _) in enumerate(_STAT_ROWS):
            value = float(self._snapshot[key])
            y = _BARS_TOP + row * _BAR_ROW_STEP
            limit, direction = thresholds[key]
            warning = (value >= limit) if direction == "high" else (value <= limit)

            painter.setFont(self._font_label)
            painter.setPen(_OUTLINE)
            painter.drawText(
                QRect(_CONTENT_X, y, 150, 20),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                label,
            )
            painter.setFont(self._font_value)
            painter.setPen(_WARN if warning else _MUTED)
            painter.drawText(
                QRect(_CONTENT_X + 146, y, 150, 20),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                f"{value:.0f} / 100",
            )
            self._draw_progress_bar(
                painter, _CONTENT_X, y + 21, _CONTENT_W, _BAR_HEIGHT, value, color
            )

        self._draw_divider(painter, _DIVIDER_BOTTOM_Y)

        # Lifetime counters.
        tiles = (
            (self._snapshot["total_interactions"], "Total interactions"),
            (self._snapshot["feeding_count"], "Feeding sessions"),
            (self._snapshot["playing_count"], "Play sessions"),
        )
        widths = self._tile_widths(_CONTENT_W)
        x = _CONTENT_X
        for (count, label), (width, _) in zip(tiles, widths):
            self._draw_counter_tile(
                painter, x, _TILES_TOP, width, _TILES_HEIGHT, count, label
            )
            x += width + _TILES_GAP

        painter.end()
