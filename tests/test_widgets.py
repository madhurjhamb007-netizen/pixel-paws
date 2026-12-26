"""Offscreen widget tests for the pet, speech bubble and statistics panel."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import config
from animations import AnimationState, SpriteLibrary
from interactions import PetWindow, clamp_position
from speech_bubble import SpeechBubbleWindow
from statistics_panel import PANEL_HEIGHT, PANEL_WIDTH, StatisticsPanel, _CLOSE_RECT

LEFT = Qt.MouseButton.LeftButton
NO_BUTTON = Qt.MouseButton.NoButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier


def _mouse_event(
    kind: QEvent.Type,
    local: QPoint,
    global_pos: QPoint,
    *,
    button: Qt.MouseButton = LEFT,
    buttons: Qt.MouseButton = LEFT,
) -> QMouseEvent:
    return QMouseEvent(
        kind,
        QPointF(local),
        QPointF(global_pos),
        button,
        buttons,
        NO_MODIFIER,
    )


def _press(window, local: QPoint, global_pos: QPoint) -> None:
    window.mousePressEvent(_mouse_event(QEvent.Type.MouseButtonPress, local, global_pos))


def _move(window, local: QPoint, global_pos: QPoint) -> None:
    window.mouseMoveEvent(
        _mouse_event(QEvent.Type.MouseMove, local, global_pos, button=NO_BUTTON, buttons=LEFT)
    )


def _release(window, local: QPoint, global_pos: QPoint) -> None:
    window.mouseReleaseEvent(
        _mouse_event(QEvent.Type.MouseButtonRelease, local, global_pos, button=LEFT, buttons=NO_BUTTON)
    )


def _double_click_event(window, local: QPoint, global_pos: QPoint) -> None:
    window.mouseDoubleClickEvent(
        _mouse_event(QEvent.Type.MouseButtonDblClick, local, global_pos, button=LEFT, buttons=LEFT)
    )


@pytest.fixture
def pet_window(qapp, tmp_path):
    window = PetWindow(SpriteLibrary(assets_dir=tmp_path / "missing-assets"))
    yield window
    window.shutdown()
    window.close()


@pytest.fixture
def bubble(qapp):
    window = SpeechBubbleWindow()
    yield window
    window.shutdown()
    window.close()


@pytest.fixture
def panel(qapp):
    widget = StatisticsPanel()
    yield widget
    widget.hide()
    widget.close()


class TestClampPosition:
    def test_inside_position_is_unchanged(self, qapp):
        area = QApplication.primaryScreen().availableGeometry()
        pos = QPoint(area.left() + 20, area.top() + 20)
        result = clamp_position(pos, config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT, reference=area.center())
        assert result == pos

    def test_far_off_screen_is_clamped_to_available_geometry(self, qapp):
        area = QApplication.primaryScreen().availableGeometry()
        width, height = config.PET_WINDOW_WIDTH, config.PET_WINDOW_HEIGHT
        reference = area.center()

        too_far_left_top = clamp_position(QPoint(area.left() - 5000, area.top() - 5000), width, height, reference=reference)
        assert too_far_left_top == area.topLeft()

        too_far_right_bottom = clamp_position(QPoint(area.right() + 5000, area.bottom() + 5000), width, height, reference=reference)
        assert too_far_right_bottom == QPoint(area.right() - width + 1, area.bottom() - height + 1)

    def test_no_reference_still_clamps_to_a_screen(self, qapp):
        result = clamp_position(QPoint(50_000, 50_000), 180, 160)
        assert result.x() < 50_000 and result.y() < 50_000


class TestPetWindow:
    def test_window_flags_size_and_transparency(self, pet_window):
        window = pet_window
        flags = window.windowFlags()
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        assert flags & Qt.WindowType.Tool
        assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
        assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        assert window.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        assert window.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert window.width() == config.PET_WINDOW_WIDTH == 180
        assert window.height() == config.PET_WINDOW_HEIGHT == 160
        assert window.windowTitle() == config.APP_NAME

    def test_starts_idle_and_plays_requested_animation(self, pet_window):
        window = pet_window
        assert window.animation_state is AnimationState.IDLE
        assert window.animation_label == "Idle"
        assert window.animator.is_running is False
        window.play_animation(AnimationState.IDLE)
        assert window.animator.is_running is True
        assert window.animator.frame_index == 0

        states: list[str] = []
        finished: list[str] = []
        window.animationChanged.connect(states.append)
        window.animationFinished.connect(finished.append)
        window.play_animation(AnimationState.EATING)
        assert window.animation_state is AnimationState.EATING
        assert window.animation_label == "Eating"
        assert window.animator.frame_index == 0
        assert states == ["eating"]

        for _ in range(7):
            window.animator._advance()
        assert finished == []
        window.animator._advance()  # 8th step ends the one-shot
        assert finished == ["eating"]

        window.shutdown()
        assert window.animator.is_running is False

    def test_facing_and_sad_setters(self, pet_window):
        window = pet_window
        window.set_facing(-1)
        assert window._facing == -1
        window.set_facing(-10)
        assert window._facing == -1  # normalized to -1
        window.set_facing(0)
        assert window._facing == 1
        window.set_sad(True)
        assert window._sad is True
        window.set_sad(False)
        assert window._sad is False

    def test_left_click_emits_single_click_signal(self, pet_window):
        window = pet_window
        window.show()
        local = QPoint(90, 80)
        global_pos = window.frameGeometry().topLeft() + local
        left: list[int] = []
        double: list[int] = []
        window.leftClicked.connect(lambda: left.append(1))
        window.doubleClicked.connect(lambda: double.append(1))

        _press(window, local, global_pos)
        _release(window, local, global_pos)

        assert left == [1]
        assert double == []
        assert window._dragging is False

    def test_double_click_suppresses_the_second_release_click(self, pet_window):
        window = pet_window
        window.show()
        local = QPoint(90, 80)
        global_pos = window.frameGeometry().topLeft() + local
        left: list[int] = []
        double: list[int] = []
        window.leftClicked.connect(lambda: left.append(1))
        window.doubleClicked.connect(lambda: double.append(1))

        # First click.
        _press(window, local, global_pos)
        _release(window, local, global_pos)
        # Second press followed by the double-click event and its release.
        _press(window, local, global_pos)
        _double_click_event(window, local, global_pos)
        _release(window, local, global_pos)

        # Qt delivers the first click before it knows about the double click;
        # the controller treats the pair as a pet + a special reaction.
        assert left == [1]
        assert double == [1]

    def test_drag_moves_window_without_emitting_click(self, pet_window, qapp):
        window = pet_window
        area = QApplication.primaryScreen().availableGeometry()
        window.move(area.left() + 50, area.top() + 50)
        window.show()
        qapp.processEvents()

        events: list[str] = []
        window.dragStarted.connect(lambda: events.append("started"))
        window.dragFinished.connect(lambda: events.append("finished"))
        window.leftClicked.connect(lambda: events.append("clicked"))

        local = QPoint(60, 60)
        start_global = window.frameGeometry().topLeft() + local
        start_top_left = window.frameGeometry().topLeft()

        _press(window, local, start_global)
        moved_local = QPoint(60 + 22, 60 + 14)
        moved_global = start_global + QPoint(22, 14)
        _move(window, moved_local, moved_global)
        assert events == ["started"]
        assert window._dragging is True

        final_local = QPoint(60 + 30, 60 + 20)
        final_global = start_global + QPoint(30, 20)
        _move(window, final_local, final_global)
        _release(window, final_local, final_global)

        assert events == ["started", "finished"]
        assert window.frameGeometry().topLeft() == start_top_left + QPoint(30, 20)
        assert window._dragging is False

    def test_tiny_mouse_jitter_does_not_start_a_drag(self, pet_window):
        window = pet_window
        window.show()
        events: list[str] = []
        window.dragStarted.connect(lambda: events.append("started"))
        window.leftClicked.connect(lambda: events.append("clicked"))
        local = QPoint(60, 60)
        global_pos = window.frameGeometry().topLeft() + local

        _press(window, local, global_pos)
        _move(window, local + QPoint(2, 1), global_pos + QPoint(2, 1))
        _release(window, local + QPoint(2, 1), global_pos + QPoint(2, 1))

        assert events == ["clicked"]

    def test_drag_cannot_leave_the_screen(self, pet_window, qapp):
        window = pet_window
        area = QApplication.primaryScreen().availableGeometry()
        window.move(area.left() + 20, area.top() + 20)
        window.show()
        qapp.processEvents()
        local = QPoint(30, 30)
        start_global = window.frameGeometry().topLeft() + local
        _press(window, local, start_global)
        _move(window, local, start_global + QPoint(10, 10))
        # Try to drag far past the bottom-right corner.
        _move(window, local, QPoint(area.right() + 5000, area.bottom() + 5000))
        _release(window, local, QPoint(area.right() + 5000, area.bottom() + 5000))
        geo = window.frameGeometry()
        assert geo.left() >= area.left()
        assert geo.top() >= area.top()
        assert geo.right() <= area.right()
        assert geo.bottom() <= area.bottom()

    def test_context_menu_event_emits_global_position(self, pet_window):
        window = pet_window
        received: list[QPoint] = []
        window.contextMenuRequested.connect(received.append)
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(10, 10), QPoint(640, 480), NO_MODIFIER)
        window.contextMenuEvent(event)
        assert received == [QPoint(640, 480)]
        assert event.isAccepted()

    def test_close_emits_close_requested(self, pet_window, qapp):
        window = pet_window
        requests: list[int] = []
        window.closeRequested.connect(lambda: requests.append(1))
        window.show()
        qapp.processEvents()
        window.close()
        qapp.processEvents()
        assert requests == [1]
        assert window.isVisible() is False

    def test_paint_event_draws_non_transparent_cat(self, pet_window, qapp):
        window = pet_window
        window.show()
        qapp.processEvents()
        image = window.grab().toImage()
        opaque = sum(
            1
            for y in range(0, image.height(), 4)
            for x in range(0, image.width(), 4)
            if image.pixelColor(x, y).alpha() > 0
        )
        assert opaque > 50
        # A background rectangle would make corners opaque; the sprite does not.
        assert image.pixelColor(0, 0).alpha() == 0


class TestSpeechBubble:
    def test_flags_and_initial_state(self, bubble):
        flags = bubble.windowFlags()
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        assert flags & Qt.WindowType.Tool
        assert flags & Qt.WindowType.WindowTransparentForInput
        assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
        assert bubble.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        assert bubble.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert bubble.isVisible() is False
        assert bubble.text == ""
        assert bubble.tail_up is False

    def test_show_message_normalizes_and_displays_text(self, bubble):
        bubble.show_message("  Hello \n  there,\tfriend!  ")
        assert bubble.text == "Hello there, friend!"
        assert bubble.isVisible() is True
        assert bubble.width() > 60 and bubble.height() > 30
        assert bubble._hide_timer.isActive()

    def test_blank_message_is_ignored(self, bubble):
        bubble.show_message("   \n\t ")
        assert bubble.isVisible() is False
        assert bubble.text == ""
        bubble.show_message("First message")
        bubble.show_message("   ")
        assert bubble.text == "First message"
        assert bubble.isVisible() is True

    def test_long_message_wraps_to_bounded_width(self, bubble):
        bubble.show_message("Hi!")
        short_width, short_height = bubble.width(), bubble.height()
        bubble.show_message(
            "This is a much longer message that should certainly wrap onto several lines "
            "instead of stretching across the whole desktop."
        )
        assert bubble.width() > short_width
        assert bubble.width() < 300
        assert bubble.height() > short_height

    def test_tail_direction_round_trip(self, bubble):
        bubble.show_message("Above you", tail_up=False)
        assert bubble.tail_up is False
        bubble.show_message("Below you", tail_up=True)
        assert bubble.tail_up is True
        bubble.set_tail_up(False)
        assert bubble.tail_up is False
        bubble.set_tail_up(False)  # idempotent

    def test_dismiss_hides_and_stops_timer(self, bubble):
        bubble.show_message("Bye")
        assert bubble.isVisible()
        bubble.dismiss()
        assert bubble.isVisible() is False
        assert bubble._hide_timer.isActive() is False
        bubble.shutdown()  # idempotent

    def test_bubble_hides_automatically_after_duration(self, bubble, monkeypatch):
        monkeypatch.setattr(config, "BUBBLE_MIN_MS", 15)
        monkeypatch.setattr(config, "BUBBLE_MAX_MS", 25)
        bubble.show_message("Short lived", duration_ms=20)
        assert bubble.isVisible()
        QTest.qWait(120)
        assert bubble.isVisible() is False

    def test_duration_is_clamped_to_configured_range(self, bubble):
        bubble.show_message("x", duration_ms=1)
        assert bubble._hide_timer.interval() == config.BUBBLE_MIN_MS
        bubble.show_message("x", duration_ms=999_999)
        assert bubble._hide_timer.interval() == config.BUBBLE_MAX_MS

    def test_bubble_can_be_grabbed_offscreen(self, bubble, qapp):
        bubble.show_message("Paint me!")
        qapp.processEvents()
        pixmap = bubble.grab()
        assert not pixmap.isNull()
        assert pixmap.width() == bubble.width()
        assert pixmap.height() == bubble.height()
        image = pixmap.toImage()
        # The centre of the bubble body is opaque cream (not transparent).
        center = image.pixelColor(image.width() // 2, image.height() // 3)
        assert center.alpha() > 200


class TestStatisticsPanel:
    def test_initial_snapshot_and_window_chrome(self, panel):
        assert panel.width() == PANEL_WIDTH == 348
        assert panel.height() == PANEL_HEIGHT == 424
        flags = panel.windowFlags()
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        assert flags & Qt.WindowType.Tool
        assert panel.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        snapshot = panel.snapshot
        assert snapshot["hunger"] == config.DEFAULT_HUNGER
        assert snapshot["happiness"] == config.DEFAULT_HAPPINESS
        assert snapshot["energy"] == config.DEFAULT_ENERGY
        assert snapshot["state_label"] == "Idle"
        assert snapshot["condition_label"] == "Content"
        assert snapshot["total_interactions"] == 0
        assert snapshot["feeding_count"] == 0
        assert snapshot["playing_count"] == 0

    def test_snapshot_property_returns_a_copy(self, panel):
        snapshot = panel.snapshot
        snapshot["hunger"] = 1.0
        assert panel.snapshot["hunger"] == config.DEFAULT_HUNGER

    def test_update_snapshot_stores_validated_values(self, panel):
        panel.update_snapshot(
            {
                "hunger": 55.5,
                "happiness": 42,
                "energy": 90.25,
                "state_label": "Walking",
                "condition_label": "Hungry",
                "total_interactions": 12,
                "feeding_count": 5,
                "playing_count": 3,
            }
        )
        snap = panel.snapshot
        assert snap["hunger"] == 55.5
        assert snap["happiness"] == 42.0
        assert snap["energy"] == 90.25
        assert snap["state_label"] == "Walking"
        assert snap["condition_label"] == "Hungry"
        assert snap["total_interactions"] == 12
        assert snap["feeding_count"] == 5
        assert snap["playing_count"] == 3

    def test_update_snapshot_clamps_and_falls_back_for_bad_values(self, panel):
        panel.update_snapshot(
            {
                "hunger": 250,
                "happiness": -10,
                "energy": float("nan"),
                "state_label": "",
                "condition_label": None,
                "total_interactions": "17",
                "feeding_count": -4,
                "playing_count": "not a number",
            }
        )
        snap = panel.snapshot
        assert snap["hunger"] == 100.0
        assert snap["happiness"] == 0.0
        assert snap["energy"] == config.DEFAULT_ENERGY  # kept previous value
        assert snap["state_label"] == "Idle"
        assert snap["condition_label"] == "Content"
        assert snap["total_interactions"] == 17
        assert snap["feeding_count"] == 0
        assert snap["playing_count"] == 0

    def test_update_snapshot_ignores_non_mapping(self, panel):
        before = panel.snapshot
        panel.update_snapshot(None)  # type: ignore[arg-type]
        panel.update_snapshot([("hunger", 1)])  # type: ignore[arg-type]
        assert panel.snapshot == before

    def test_update_snapshot_keeps_previous_for_boolean_counts(self, panel):
        panel.update_snapshot({"total_interactions": 9})
        panel.update_snapshot({"total_interactions": True, "feeding_count": False})
        assert panel.snapshot["total_interactions"] == 0
        assert panel.snapshot["feeding_count"] == 0

    def test_state_text_avoids_duplicate_label(self, panel):
        panel.update_snapshot({"state_label": "Sleeping", "condition_label": "Sleeping"})
        assert panel._state_text() == "Sleeping"
        panel.update_snapshot({"state_label": "Idle", "condition_label": "Sad"})
        assert panel._state_text() == "Idle · Sad"

    def test_panel_paints_offscreen(self, panel, qapp):
        panel.update_snapshot(
            {
                "hunger": 73.0,
                "happiness": 28.0,
                "energy": 19.0,
                "state_label": "Walking",
                "condition_label": "Hungry",
                "total_interactions": 128,
                "feeding_count": 14,
                "playing_count": 9,
            }
        )
        panel.show()
        qapp.processEvents()
        pixmap = panel.grab()
        assert not pixmap.isNull()
        image = pixmap.toImage()
        assert image.width() == PANEL_WIDTH
        assert image.height() == PANEL_HEIGHT
        # Centre of the card is opaque; outer margin shows the window shadow/transparency.
        assert image.pixelColor(PANEL_WIDTH // 2, PANEL_HEIGHT // 2).alpha() == 255
        panel.update_snapshot({"hunger": 12.0, "happiness": 99.0, "energy": 60.0})
        qapp.processEvents()
        assert panel.snapshot["hunger"] == 12.0

    def test_close_hides_without_destroying_and_emits_closed(self, panel, qapp):
        closed: list[int] = []
        panel.closed.connect(lambda: closed.append(1))
        panel.show()
        qapp.processEvents()
        assert panel.isVisible()
        panel.close()
        qapp.processEvents()
        assert panel.isVisible() is False
        assert closed == [1]
        # The same object can be shown again and still accepts new data.
        panel.update_snapshot({"hunger": 40})
        panel.show()
        qapp.processEvents()
        assert panel.isVisible()
        assert panel.snapshot["hunger"] == 40.0
        panel.hide()

    def test_close_button_click_closes_panel(self, panel, qapp):
        closed: list[int] = []
        panel.closed.connect(lambda: closed.append(1))
        panel.show()
        qapp.processEvents()
        local = _CLOSE_RECT.center()
        global_pos = panel.frameGeometry().topLeft() + local
        _press(panel, local, global_pos)
        _release(panel, local, global_pos)
        qapp.processEvents()
        assert panel.isVisible() is False
        assert closed == [1]
        assert panel._dragging is False

    def test_escape_key_closes_panel(self, panel, qapp):
        closed: list[int] = []
        panel.closed.connect(lambda: closed.append(1))
        panel.show()
        qapp.processEvents()
        panel.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, NO_MODIFIER))
        qapp.processEvents()
        assert panel.isVisible() is False
        assert closed == [1]

    def test_dragging_card_moves_within_screen(self, panel, qapp):
        area = QApplication.primaryScreen().availableGeometry()
        panel.move(area.left() + 60, area.top() + 60)
        panel.show()
        qapp.processEvents()
        start_top_left = panel.frameGeometry().topLeft()
        start_global = start_top_left + QPoint(100, 200)

        _press(panel, QPoint(100, 200), start_global)
        assert panel._dragging is True
        moved_global = start_global + QPoint(25, 15)
        _move(panel, QPoint(125, 215), moved_global)
        _release(panel, QPoint(125, 215), moved_global)

        assert panel.frameGeometry().topLeft() == start_top_left + QPoint(25, 15)
        assert panel._dragging is False
        panel.hide()

    def test_drag_is_clamped_to_screen(self, panel, qapp):
        area = QApplication.primaryScreen().availableGeometry()
        panel.move(area.left() + 60, area.top() + 60)
        panel.show()
        qapp.processEvents()
        start_global = panel.frameGeometry().topLeft() + QPoint(100, 200)
        _press(panel, QPoint(100, 200), start_global)
        far = QPoint(area.right() + 2000, area.bottom() + 2000)
        _move(panel, QPoint(100, 200), far)
        _release(panel, QPoint(100, 200), far)
        geo = panel.frameGeometry()
        assert geo.right() <= area.right()
        assert geo.bottom() <= area.bottom()
        panel.hide()

    def test_hovering_close_button_updates_cursor_and_flag(self, panel, qapp):
        panel.show()
        qapp.processEvents()
        top_left = panel.frameGeometry().topLeft()
        _move(panel, _CLOSE_RECT.center(), top_left + _CLOSE_RECT.center())
        assert panel._hover_close is True
        assert panel.cursor().shape() == Qt.CursorShape.PointingHandCursor

        outside = QPoint(100, 200)
        _move(panel, outside, top_left + outside)
        assert panel._hover_close is False
        assert panel.cursor().shape() == Qt.CursorShape.ArrowCursor
        panel.leaveEvent(QEvent(QEvent.Type.Leave))
        panel.hide()
