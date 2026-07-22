"""The polling loop that ties everything together."""

from __future__ import annotations

import contextlib
import ctypes
import logging
import math
import time

from . import sendinput, xinput
from .actions import Action, Dispatcher, parse
from .config import Config
from .curve import RepeatTimer, StickCalibrator, SubPixelAccumulator, apply_curve
from .komorebi import Komorebi
from .xinput import ALL_INPUT_NAMES, TRIGGER_NAMES, Button, ControllerReader, Pad

log = logging.getLogger(__name__)

#: Bits for the quit chord, checked before normal binding resolution.
_QUIT_CHORD = Button.BACK | Button.START


class Engine:
    """Reads a controller and turns it into mouse, keyboard and WM actions."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.reader = ControllerReader(cfg.general.slot)
        self.komorebi = Komorebi(cfg.komorebi.executable, cfg.komorebi.enabled)
        self.dispatcher = Dispatcher(
            cfg.snippets,
            self.komorebi,
            terminal_guard=cfg.claude.require_terminal_focus,
            terminal_processes=cfg.claude.terminal_processes,
        )

        self.enabled = cfg.general.start_enabled
        self.running = True

        self.cursor_shape = cfg.cursor.shape()
        self.scroll_shape = cfg.scroll.shape()
        self.cursor_accum = SubPixelAccumulator()
        self.left_cal = StickCalibrator()
        self.right_cal = StickCalibrator()

        self._scroll_v = 0.0
        self._scroll_h = 0.0

        #: Layer names stacked on top of ``base``, innermost last.
        self.layer_stack: list[str] = []
        #: Action captured at press time, keyed by input bit, so a release always
        #: undoes what the press did even if the active layer changed meanwhile.
        self._active: dict[int, Action] = {}
        self._repeats: dict[int, RepeatTimer] = {}
        self._precision = False

        self._prev_bits = 0
        self._quit_since: float | None = None
        self._rumble_until = 0.0
        self._rumbling = False
        self._was_connected = False

    # -- layer resolution --------------------------------------------------

    def resolve(self, input_name: str) -> Action | None:
        """Find a binding for an input, searching the layer stack downwards."""
        for layer_name in reversed(self.layer_stack):
            bindings = self.cfg.layers.get(layer_name, {})
            if input_name in bindings:
                return parse(bindings[input_name])
        base = self.cfg.layers.get("base", {})
        if input_name in base:
            return parse(base[input_name])
        return None

    @property
    def active_layer(self) -> str:
        return self.layer_stack[-1] if self.layer_stack else "base"

    # -- feedback ----------------------------------------------------------

    def rumble(self, strength: float = 0.35, duration: float = 0.06) -> None:
        """Fire a short haptic tick, released later by the main loop."""
        if not self.cfg.general.rumble:
            return
        slot = self.reader.active_slot
        if slot is None:
            return
        xinput.set_vibration(slot, strength, strength)
        self._rumbling = True
        self._rumble_until = time.monotonic() + duration

    def _service_rumble(self, now: float) -> None:
        if self._rumbling and now >= self._rumble_until:
            slot = self.reader.active_slot
            if slot is not None:
                xinput.set_vibration(slot, 0.0, 0.0)
            self._rumbling = False

    # -- input bits --------------------------------------------------------

    def _bits(self, pad: Pad) -> int:
        """Physical buttons plus synthetic bits for the analog triggers."""
        bits = pad.buttons
        threshold = self.cfg.general.trigger_threshold
        if pad.left_trigger >= threshold:
            bits |= TRIGGER_NAMES["lt"]
        if pad.right_trigger >= threshold:
            bits |= TRIGGER_NAMES["rt"]
        return bits

    # -- per-frame handling ------------------------------------------------

    def _handle_press(self, name: str, bit: int, now: float) -> None:
        action = self.resolve(name)
        if action is None:
            return

        # While disabled only the control verbs respond, so the pad cannot
        # emit stray input.
        if not self.enabled and action.verb != "boxmouse.toggle":
            return

        self._active[bit] = action

        match action.verb:
            case "layer":
                if action.arg not in self.layer_stack:
                    self.layer_stack.append(action.arg)
                    self.rumble(0.25, 0.04)
            case "cursor.precision":
                self._precision = True
            case "boxmouse.toggle":
                self.toggle()
            case "boxmouse.quit":
                self.running = False
            case "boxmouse.recalibrate":
                self.recalibrate()
            case _:
                self.dispatcher.press(action)
                if action.repeats:
                    timer = RepeatTimer(
                        self.cfg.general.repeat_delay, self.cfg.general.repeat_interval
                    )
                    timer.press(now)
                    self._repeats[bit] = timer

    def _handle_release(self, bit: int) -> None:
        action = self._active.pop(bit, None)
        self._repeats.pop(bit, None)
        if action is None:
            return

        match action.verb:
            case "layer":
                if action.arg in self.layer_stack:
                    self.layer_stack.remove(action.arg)
            case "cursor.precision":
                self._precision = False
            case _:
                self.dispatcher.release(action)

    def _service_repeats(self, now: float) -> None:
        for bit, timer in list(self._repeats.items()):
            if timer.should_repeat(now):
                action = self._active.get(bit)
                if action is not None:
                    self.dispatcher.repeat(action)

    def _move_cursor(self, pad: Pad, dt: float) -> None:
        dx, dy, _ = apply_curve(pad.lx, pad.ly, self.cursor_shape, self.left_cal.center)
        if dx == 0.0 and dy == 0.0:
            self.cursor_accum.reset()
            return

        speed = (
            self.cfg.cursor.precision_speed if self._precision else self.cfg.cursor.speed
        )
        # Screen Y grows downwards; the stick's Y grows upwards.
        px, py = self.cursor_accum.step(dx * speed * dt, -dy * speed * dt)
        if px or py:
            sendinput.move_relative(px, py)

    def _scroll(self, pad: Pad, dt: float) -> None:
        dx, dy, _ = apply_curve(pad.rx, pad.ry, self.scroll_shape, self.right_cal.center)
        if dx == 0.0 and dy == 0.0:
            self._scroll_v = 0.0
            self._scroll_h = 0.0
            return

        sign = -1.0 if self.cfg.scroll.invert else 1.0
        self._scroll_v += dy * self.cfg.scroll.speed * dt * sign
        whole = math.trunc(self._scroll_v)
        if whole:
            sendinput.scroll_vertical(whole)
            self._scroll_v -= whole

        if self.cfg.scroll.horizontal:
            self._scroll_h += dx * self.cfg.scroll.speed * dt
            whole_h = math.trunc(self._scroll_h)
            if whole_h:
                sendinput.scroll_horizontal(whole_h)
                self._scroll_h -= whole_h

    def _check_quit_chord(self, bits: int, now: float) -> None:
        if bits & _QUIT_CHORD == _QUIT_CHORD:
            if self._quit_since is None:
                self._quit_since = now
            elif now - self._quit_since >= self.cfg.general.quit_hold_seconds:
                log.info("quit chord held; shutting down")
                self.running = False
        else:
            self._quit_since = None

    # -- control -----------------------------------------------------------

    def toggle(self) -> None:
        self.enabled = not self.enabled
        log.info("boxMouse %s", "enabled" if self.enabled else "disabled")
        if not self.enabled:
            self._release_everything()
        self.rumble(0.5, 0.12 if self.enabled else 0.05)

    def recalibrate(self) -> None:
        log.info("recalibrating sticks; leave them centred")
        self.left_cal.reset()
        self.right_cal.reset()
        self.cursor_accum.reset()

    def _release_everything(self) -> None:
        """Drop all held state. Used on disable, disconnect and shutdown."""
        for bit in list(self._active):
            self._handle_release(bit)
        self.dispatcher.release_all()
        self.layer_stack.clear()
        self._repeats.clear()
        self._precision = False
        self.cursor_accum.reset()
        self._scroll_v = self._scroll_h = 0.0

    # -- main loop ---------------------------------------------------------

    def run(self) -> None:
        period = 1.0 / self.cfg.general.poll_hz
        last = time.perf_counter()
        _begin_timer_period()

        try:
            while self.running:
                frame_start = time.perf_counter()
                dt = frame_start - last
                last = frame_start
                # A long stall (sleep, debugger) must not teleport the cursor.
                dt = min(dt, 0.05)
                now = time.monotonic()

                pad = self.reader.poll()
                if pad is None:
                    if self._was_connected:
                        log.warning("controller disconnected")
                        self._release_everything()
                        self._prev_bits = 0
                        self._was_connected = False
                    time.sleep(0.25)
                    last = time.perf_counter()
                    continue

                if not self._was_connected:
                    self._on_connect(pad)

                self._service_rumble(now)
                self._tick(pad, dt, now)

                elapsed = time.perf_counter() - frame_start
                if (remaining := period - elapsed) > 0:
                    time.sleep(remaining)
        finally:
            self._release_everything()
            slot = self.reader.active_slot
            if slot is not None:
                xinput.set_vibration(slot, 0.0, 0.0)
            _end_timer_period()

    def _on_connect(self, pad: Pad) -> None:
        self._was_connected = True
        battery = xinput.get_battery(pad.slot)
        detail = f" battery {battery[1]} ({battery[0]})" if battery else ""
        log.info("controller connected on slot %d%s", pad.slot, detail)
        self.recalibrate()

    def _tick(self, pad: Pad, dt: float, now: float) -> None:
        bits = self._bits(pad)

        # Calibration runs before anything else so drift never leaks into the
        # first frames of cursor motion.
        calibrating = not (self.left_cal.done and self.right_cal.done)
        if calibrating:
            self.left_cal.feed(pad.lx, pad.ly)
            self.right_cal.feed(pad.rx, pad.ry)
            if self.left_cal.done and self.right_cal.done:
                self._log_calibration()

        self._check_quit_chord(bits, now)

        pressed = bits & ~self._prev_bits
        released = self._prev_bits & ~bits
        self._prev_bits = bits

        if pressed or released:
            for name, bit in ALL_INPUT_NAMES.items():
                if released & bit:
                    self._handle_release(bit)
                if pressed & bit:
                    self._handle_press(name, bit, now)

        if not self.enabled:
            return

        self._service_repeats(now)
        if not calibrating:
            self._move_cursor(pad, dt)
            self._scroll(pad, dt)

    def _log_calibration(self) -> None:
        for label, cal in (("left", self.left_cal), ("right", self.right_cal)):
            if cal.accepted:
                cx, cy = cal.center
                if math.hypot(cx, cy) > 0.01:
                    log.info(
                        "%s stick drift corrected: centre (%+.3f, %+.3f)", label, cx, cy
                    )
            else:
                log.warning(
                    "%s stick was not at rest during calibration; using raw centre",
                    label,
                )


def _begin_timer_period() -> None:
    """Ask Windows for 1 ms scheduling granularity.

    Python 3.11+ already uses high-resolution waitable timers for ``sleep``, but
    requesting this keeps the loop honest on older or busier systems.
    """
    with contextlib.suppress(Exception):
        ctypes.WinDLL("winmm").timeBeginPeriod(1)


def _end_timer_period() -> None:
    with contextlib.suppress(Exception):
        ctypes.WinDLL("winmm").timeEndPeriod(1)
