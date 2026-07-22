"""Tests for layer resolution, edge handling and action dispatch.

The dispatcher is replaced with a recorder so nothing reaches the real desktop.
"""

from __future__ import annotations

import pytest

from boxmouse.actions import Action, parse
from boxmouse.config import Config
from boxmouse.engine import Engine
from boxmouse.xinput import BUTTON_NAMES, TRIGGER_NAMES, Pad


class RecordingDispatcher:
    """Stands in for the real Dispatcher, capturing what would be emitted."""

    def __init__(self):
        self.pressed: list[str] = []
        self.released: list[str] = []
        self.repeated: list[str] = []
        self.released_all = 0

    def press(self, action: Action) -> None:
        self.pressed.append(str(action))

    def release(self, action: Action) -> None:
        self.released.append(str(action))

    def repeat(self, action: Action) -> None:
        self.repeated.append(str(action))

    def release_all(self) -> None:
        self.released_all += 1


@pytest.fixture
def engine():
    eng = Engine(Config())
    eng.dispatcher = RecordingDispatcher()
    return eng


def press(engine, name: str, now: float = 0.0):
    bit = {**BUTTON_NAMES, **TRIGGER_NAMES}[name]
    engine._handle_press(name, bit, now)


def release(engine, name: str):
    bit = {**BUTTON_NAMES, **TRIGGER_NAMES}[name]
    engine._handle_release(bit)


def make_pad(**kw) -> Pad:
    defaults = dict(
        slot=0, packet=1, buttons=0, left_trigger=0.0, right_trigger=0.0,
        lx=0.0, ly=0.0, rx=0.0, ry=0.0,
    )
    return Pad(**{**defaults, **kw})


class TestLayerStack:
    def test_base_is_active_by_default(self, engine):
        assert engine.active_layer == "base"
        assert engine.resolve("a") == parse("mouse.button:left")

    def test_holding_lb_enters_the_claude_layer(self, engine):
        press(engine, "lb")
        assert engine.active_layer == "claude"
        assert engine.resolve("a") == parse("key:enter")

    def test_releasing_lb_returns_to_base(self, engine):
        press(engine, "lb")
        release(engine, "lb")
        assert engine.active_layer == "base"
        assert engine.resolve("a") == parse("mouse.button:left")

    def test_unbound_input_falls_through_to_base(self, engine):
        press(engine, "rb")  # komorebi layer has no binding for 'guide'
        assert engine.resolve("guide") == parse("boxmouse.toggle")

    def test_lb_then_rb_opens_snippets(self, engine):
        press(engine, "lb")
        press(engine, "rb")
        assert engine.active_layer == "snippets"
        assert engine.resolve("a") == parse("snippet:continue")

    def test_rb_then_lb_opens_komorebi_move(self, engine):
        """Press order decides which combined layer wins, not button identity."""
        press(engine, "rb")
        press(engine, "lb")
        assert engine.active_layer == "komorebi_move"
        assert engine.resolve("dpad_left") == parse("komorebi:move left")

    def test_releasing_the_inner_layer_keeps_the_outer(self, engine):
        press(engine, "lb")
        press(engine, "rb")
        release(engine, "rb")
        assert engine.active_layer == "claude"

    def test_releasing_the_outer_layer_first(self, engine):
        press(engine, "lb")
        press(engine, "rb")
        release(engine, "lb")
        assert engine.layer_stack == ["snippets"]


class TestPressRelease:
    def test_mouse_button_press_and_release_pair_up(self, engine):
        press(engine, "a")
        release(engine, "a")
        assert engine.dispatcher.pressed == ["mouse.button:left"]
        assert engine.dispatcher.released == ["mouse.button:left"]

    def test_release_undoes_the_action_captured_at_press_time(self, engine):
        """The classic layer bug: press A on base, enter a layer, release A.

        The release must undo the mouse button that was actually pressed, not
        whatever A happens to mean on the layer now active -- otherwise the
        button stays stuck down.
        """
        press(engine, "a")
        press(engine, "lb")  # A now means key:enter
        release(engine, "a")
        assert engine.dispatcher.released == ["mouse.button:left"]

    def test_layer_key_emits_no_output(self, engine):
        press(engine, "lb")
        assert engine.dispatcher.pressed == []

    def test_precision_modifier_tracks_hold(self, engine):
        assert not engine._precision
        press(engine, "lt")
        assert engine._precision
        release(engine, "lt")
        assert not engine._precision

    def test_unbound_press_is_ignored(self, engine):
        engine.cfg.layers["base"].pop("y")
        press(engine, "y")
        assert engine.dispatcher.pressed == []

    def test_repeat_timer_armed_only_for_repeating_verbs(self, engine):
        press(engine, "dpad_up")  # key:up repeats
        assert engine._repeats
        engine._repeats.clear()
        press(engine, "a")  # mouse.button does not
        assert not engine._repeats


class TestEnableToggle:
    def test_toggle_flips_state(self, engine):
        assert engine.enabled
        engine.toggle()
        assert not engine.enabled

    def test_disabled_engine_suppresses_normal_actions(self, engine):
        engine.toggle()
        press(engine, "a")
        assert engine.dispatcher.pressed == []

    def test_guide_still_works_while_disabled(self, engine):
        engine.toggle()
        press(engine, "guide")
        assert engine.enabled

    def test_disabling_releases_held_buttons(self, engine):
        press(engine, "a")
        engine.toggle()
        assert engine.dispatcher.released == ["mouse.button:left"]
        assert engine.dispatcher.released_all == 1


class TestTriggerBits:
    def test_trigger_below_threshold_is_not_a_press(self, engine):
        bits = engine._bits(make_pad(left_trigger=0.3))
        assert not bits & TRIGGER_NAMES["lt"]

    def test_trigger_above_threshold_registers(self, engine):
        bits = engine._bits(make_pad(left_trigger=0.8))
        assert bits & TRIGGER_NAMES["lt"]

    def test_buttons_and_triggers_coexist(self, engine):
        pad = make_pad(buttons=BUTTON_NAMES["a"], right_trigger=1.0)
        bits = engine._bits(pad)
        assert bits & BUTTON_NAMES["a"]
        assert bits & TRIGGER_NAMES["rt"]


class TestQuitChord:
    def test_holding_back_and_start_quits_after_the_delay(self, engine):
        chord = BUTTON_NAMES["back"] | BUTTON_NAMES["start"]
        engine._check_quit_chord(chord, 0.0)
        assert engine.running
        engine._check_quit_chord(chord, 0.5)
        assert engine.running
        engine._check_quit_chord(chord, 1.5)
        assert not engine.running

    def test_releasing_the_chord_resets_the_timer(self, engine):
        chord = BUTTON_NAMES["back"] | BUTTON_NAMES["start"]
        engine._check_quit_chord(chord, 0.0)
        engine._check_quit_chord(0, 0.5)
        engine._check_quit_chord(chord, 1.2)
        assert engine.running

    def test_one_button_alone_does_not_quit(self, engine):
        engine._check_quit_chord(BUTTON_NAMES["start"], 0.0)
        engine._check_quit_chord(BUTTON_NAMES["start"], 5.0)
        assert engine.running


class TestCalibrationGate:
    def test_cursor_does_not_move_until_calibration_finishes(self, engine):
        """Drifting sticks must not fling the cursor during the first frames."""
        moves = []
        engine._move_cursor = lambda pad, dt: moves.append(dt)
        engine.left_cal.window = 3
        engine.right_cal.window = 3
        pad = make_pad(lx=0.9)
        for _ in range(2):
            engine._tick(pad, 0.004, 0.0)
        assert moves == []
        engine._tick(pad, 0.004, 0.0)
        engine._tick(pad, 0.004, 0.0)
        assert moves  # runs once calibration is settled
