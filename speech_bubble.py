"""A click-through, always-on-top pixel-style speech bubble window."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

import config
from window_effects import clear_native_window_frame

_BG = QColor("#FFF7E6")
_BG_TOP = QColor("#FFFCF4")
_OUTLINE = QColor("#3B2418")
_SHADOW = QColor(40, 24, 15, 58)
_TEXT = QColor("#3B2418")

_MARGIN = 2
_SHADOW_OFFSET = 3
_TAIL_HEIGHT = 9
_TAIL_HALF_WIDTH = 7
_PAD_X = 13
_PAD_Y = 8
_MAX_TEXT_WIDTH = 236
_MIN_BODY_WIDTH = 88
_CORNER_RADIUS = 11


class SpeechBubbleWindow(QWidget):
    """Top-level, non-interactive bubble that auto-hides after a delay."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setWindowTitle("Pixel Paws Speech Bubble")

        self._font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        self._text = ""
        self._text_width = 0
        self._text_height = 0
        self._body_width = _MIN_BODY_WIDTH
        self._body_height = 30
        self._tail_up = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        clear_native_window_frame(self)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @property
    def text(self) -> str:
        return self._text

    @property
    def tail_up(self) -> bool:
        """True when the bubble sits below the cat (tail points upward)."""
        return self._tail_up

    def set_tail_up(self, tail_up: bool) -> None:
        tail_up = bool(tail_up)
        if tail_up != self._tail_up:
            self._tail_up = tail_up
            self.update()

    def show_message(
        self,
        text: str,
        duration_ms: int | None = None,
        *,
        tail_up: bool = False,
    ) -> None:
        """Show *text* in the bubble and start the auto-hide timer."""
        cleaned = " ".join(str(text).split())
        if not cleaned:
            return
        self._tail_up = bool(tail_up)
        self._text = cleaned
        self._recalculate_size()
        self.setFixedSize(
            self._body_width + 2 * _MARGIN + _SHADOW_OFFSET,
            self._body_height + _TAIL_HEIGHT + _SHADOW_OFFSET + _MARGIN + 2,
        )
        if duration_ms is None:
            duration_ms = 2700 + len(cleaned) * 28
        duration_ms = max(
            config.BUBBLE_MIN_MS, min(config.BUBBLE_MAX_MS, int(duration_ms))
        )
        self._hide_timer.start(duration_ms)
        self.show()
        self.raise_()
        self.update()

    def dismiss(self) -> None:
        """Hide immediately and cancel the pending auto-hide timer."""
        self._hide_timer.stop()
        self.hide()

    def shutdown(self) -> None:
        self.dismiss()

    # ------------------------------------------------------------------
    # Layout / painting
    # ------------------------------------------------------------------
    def _recalculate_size(self) -> None:
        metrics = QFontMetrics(self._font)
        natural_width = metrics.horizontalAdvance(self._text)
        if natural_width <= _MAX_TEXT_WIDTH and "\n" not in self._text:
            self._text_width = max(1, natural_width + 2)
            self._text_height = metrics.height()
        else:
            self._text_width = _MAX_TEXT_WIDTH
            flags = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft)
            bounds = metrics.boundingRect(
                QRect(0, 0, _MAX_TEXT_WIDTH, 2000), flags, self._text
            )
            self._text_height = max(metrics.height(), bounds.height())
        self._body_width = max(
            _MIN_BODY_WIDTH, min(_MAX_TEXT_WIDTH, self._text_width) + 2 * _PAD_X
        )
        self._body_height = self._text_height + 2 * _PAD_Y

    def _body_top(self) -> float:
        """Top edge of the bubble body (shifted down when the tail points up)."""
        return float(_MARGIN + (_TAIL_HEIGHT if self._tail_up else 0))

    def _bubble_path(self) -> QPainterPath:
        top = self._body_top()
        body = QPainterPath()
        body.addRoundedRect(
            QRectF(_MARGIN, top, self._body_width, self._body_height),
            _CORNER_RADIUS,
            _CORNER_RADIUS,
        )
        center_x = _MARGIN + self._body_width / 2.0
        tail = QPainterPath()
        if self._tail_up:
            # Base sits a few pixels inside the top edge; apex points upward.
            tail.addPolygon(
                QPolygonF(
                    [
                        QPointF(center_x - _TAIL_HALF_WIDTH, top + 4.0),
                        QPointF(center_x + _TAIL_HALF_WIDTH, top + 4.0),
                        QPointF(center_x, top - _TAIL_HEIGHT),
                    ]
                )
            )
        else:
            bottom = top + self._body_height
            tail.addPolygon(
                QPolygonF(
                    [
                        QPointF(center_x - _TAIL_HALF_WIDTH, bottom - 4.0),
                        QPointF(center_x + _TAIL_HALF_WIDTH, bottom - 4.0),
                        QPointF(center_x, bottom + _TAIL_HEIGHT),
                    ]
                )
            )
        tail.closeSubpath()
        return body.united(tail)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming convention
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        shape = self._bubble_path()

        # Offset pixel shadow.
        painter.save()
        painter.translate(_SHADOW_OFFSET, _SHADOW_OFFSET)
        painter.fillPath(shape, _SHADOW)
        painter.restore()

        # Cream body with a chunky dark outline.
        painter.fillPath(shape, _BG)
        pen = QPen(
            _OUTLINE,
            3.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.SquareCap,
            Qt.PenJoinStyle.MiterJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)

        # Soft highlight strip just inside the top edge.
        body_top = self._body_top()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_BG_TOP)
        painter.drawRoundedRect(
            QRectF(_MARGIN + 9, body_top + 4, self._body_width - 18, 3), 1.5, 1.5
        )

        # Message text.
        painter.setPen(_TEXT)
        painter.setFont(self._font)
        flags = int(Qt.AlignmentFlag.AlignLeft) | int(Qt.AlignmentFlag.AlignVCenter)
        if self._text_width >= _MAX_TEXT_WIDTH or "\n" in self._text:
            flags |= int(Qt.TextFlag.TextWordWrap)
        text_rect = QRect(
            _MARGIN + _PAD_X,
            int(body_top) + _PAD_Y,
            self._body_width - 2 * _PAD_X,
            self._body_height - 2 * _PAD_Y,
        )
        painter.drawText(text_rect, flags, self._text)
        painter.end()
