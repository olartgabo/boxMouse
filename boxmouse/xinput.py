"""Minimal XInput binding via ctypes.

Talks to XInput1_4.dll (falling back to xinput1_3.dll) with no third-party
dependencies. Exposes the undocumented ordinal-100 ``XInputGetStateEx`` so the
Guide button is readable -- the public ``XInputGetState`` masks it off.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass

ERROR_SUCCESS = 0
ERROR_DEVICE_NOT_CONNECTED = 1167

MAX_CONTROLLERS = 4

# Re-probing an empty slot costs roughly a millisecond, which is a real chunk of
# a 4 ms frame. Empty slots are only retried this often.
_EMPTY_SLOT_RETRY_S = 2.0


class Button:
    """XInput button bitmask values."""

    DPAD_UP = 0x0001
    DPAD_DOWN = 0x0002
    DPAD_LEFT = 0x0004
    DPAD_RIGHT = 0x0008
    START = 0x0010
    BACK = 0x0020
    LEFT_THUMB = 0x0040
    RIGHT_THUMB = 0x0080
    LEFT_SHOULDER = 0x0100
    RIGHT_SHOULDER = 0x0200
    GUIDE = 0x0400  # only reported by XInputGetStateEx
    A = 0x1000
    B = 0x2000
    X = 0x4000
    Y = 0x8000


#: Maps the names used in config files to their bitmask.
BUTTON_NAMES: dict[str, int] = {
    "dpad_up": Button.DPAD_UP,
    "dpad_down": Button.DPAD_DOWN,
    "dpad_left": Button.DPAD_LEFT,
    "dpad_right": Button.DPAD_RIGHT,
    "start": Button.START,
    "back": Button.BACK,
    "left_thumb": Button.LEFT_THUMB,
    "right_thumb": Button.RIGHT_THUMB,
    "lb": Button.LEFT_SHOULDER,
    "rb": Button.RIGHT_SHOULDER,
    "guide": Button.GUIDE,
    "a": Button.A,
    "b": Button.B,
    "x": Button.X,
    "y": Button.Y,
}

#: Triggers are analog but bind like buttons, so they get pseudo-bits above the
#: 16-bit hardware mask.
TRIGGER_NAMES: dict[str, int] = {
    "lt": 0x10000,
    "rt": 0x20000,
}

ALL_INPUT_NAMES = {**BUTTON_NAMES, **TRIGGER_NAMES}

BATTERY_TYPE = {0: "disconnected", 1: "wired", 2: "alkaline", 3: "nimh", 0xFF: "unknown"}
BATTERY_LEVEL = {0: "empty", 1: "low", 2: "medium", 3: "full"}


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", wintypes.DWORD),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


class XINPUT_VIBRATION(ctypes.Structure):
    _fields_ = [
        ("wLeftMotorSpeed", wintypes.WORD),
        ("wRightMotorSpeed", wintypes.WORD),
    ]


class XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BatteryType", ctypes.c_ubyte),
        ("BatteryLevel", ctypes.c_ubyte),
    ]


def _load_library() -> tuple[ctypes.WinDLL, str]:
    for name in ("XInput1_4", "xinput1_3", "XInput9_1_0"):
        try:
            return ctypes.WinDLL(name), name
        except OSError:
            continue
    raise RuntimeError(
        "No XInput DLL found. boxMouse requires Windows with DirectX installed."
    )


_lib, LIBRARY_NAME = _load_library()

_XInputGetState = _lib.XInputGetState
_XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
_XInputGetState.restype = wintypes.DWORD

_XInputSetState = _lib.XInputSetState
_XInputSetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_VIBRATION)]
_XInputSetState.restype = wintypes.DWORD

try:
    _XInputGetBatteryInformation = _lib.XInputGetBatteryInformation
    _XInputGetBatteryInformation.argtypes = [
        wintypes.DWORD,
        ctypes.c_ubyte,
        ctypes.POINTER(XINPUT_BATTERY_INFORMATION),
    ]
    _XInputGetBatteryInformation.restype = wintypes.DWORD
except AttributeError:  # XInput9_1_0 has no battery API
    _XInputGetBatteryInformation = None

# Ordinal 100 is XInputGetStateEx, the only way to see the Guide button. It is
# undocumented, so a missing export falls back to the public entry point.
try:
    _XInputGetStateEx = _lib[100]
    _XInputGetStateEx.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
    _XInputGetStateEx.restype = wintypes.DWORD
    HAS_GUIDE_BUTTON = True
except Exception:  # pragma: no cover - depends on the host DLL
    _XInputGetStateEx = _XInputGetState
    HAS_GUIDE_BUTTON = False


@dataclass(frozen=True, slots=True)
class Pad:
    """One immutable snapshot of a controller."""

    slot: int
    packet: int
    buttons: int
    left_trigger: float  # 0.0 - 1.0
    right_trigger: float
    lx: float  # -1.0 - 1.0, raw (deadzone not applied)
    ly: float
    rx: float
    ry: float

    def pressed(self, mask: int) -> bool:
        return bool(self.buttons & mask)


def _norm_axis(value: int) -> float:
    """Scale a signed 16-bit stick axis into -1.0..1.0.

    The negative range extends one count further than the positive one, so
    dividing by 32767 would let a full-left push exceed -1.0.
    """
    return max(-1.0, value / 32767.0)


def get_state(slot: int, *, with_guide: bool = True) -> Pad | None:
    """Read one controller, or return ``None`` when the slot is empty."""
    state = XINPUT_STATE()
    fn = _XInputGetStateEx if with_guide else _XInputGetState
    if fn(slot, ctypes.byref(state)) != ERROR_SUCCESS:
        return None

    g = state.Gamepad
    return Pad(
        slot=slot,
        packet=state.dwPacketNumber,
        buttons=g.wButtons,
        left_trigger=g.bLeftTrigger / 255.0,
        right_trigger=g.bRightTrigger / 255.0,
        lx=_norm_axis(g.sThumbLX),
        ly=_norm_axis(g.sThumbLY),
        rx=_norm_axis(g.sThumbRX),
        ry=_norm_axis(g.sThumbRY),
    )


def set_vibration(slot: int, left: float, right: float) -> bool:
    """Set motor speeds, each 0.0-1.0. Left is the low-frequency rumble."""
    vib = XINPUT_VIBRATION(
        wLeftMotorSpeed=int(max(0.0, min(1.0, left)) * 65535),
        wRightMotorSpeed=int(max(0.0, min(1.0, right)) * 65535),
    )
    return _XInputSetState(slot, ctypes.byref(vib)) == ERROR_SUCCESS


def get_battery(slot: int) -> tuple[str, str] | None:
    """Return ``(type, level)`` as readable strings, or ``None`` if unavailable."""
    if _XInputGetBatteryInformation is None:
        return None
    info = XINPUT_BATTERY_INFORMATION()
    if _XInputGetBatteryInformation(slot, 0, ctypes.byref(info)) != ERROR_SUCCESS:
        return None
    return (
        BATTERY_TYPE.get(info.BatteryType, "unknown"),
        BATTERY_LEVEL.get(info.BatteryLevel, "unknown"),
    )


class ControllerReader:
    """Polls a single slot, tolerating disconnects and roaming wireless pads."""

    def __init__(self, slot: int | None = None) -> None:
        #: ``None`` means "use whichever slot is populated".
        self.preferred_slot = slot
        self.active_slot: int | None = None
        self._next_scan = 0.0

    def find(self) -> int | None:
        """Return a connected slot, rescanning at most every few seconds."""
        if self.preferred_slot is not None:
            candidates = [self.preferred_slot]
        else:
            candidates = list(range(MAX_CONTROLLERS))

        now = time.monotonic()
        if now < self._next_scan:
            return self.active_slot

        self._next_scan = now + _EMPTY_SLOT_RETRY_S
        for slot in candidates:
            if get_state(slot) is not None:
                self.active_slot = slot
                return slot
        self.active_slot = None
        return None

    def poll(self) -> Pad | None:
        """Read the active pad, transparently re-acquiring it after a dropout."""
        if self.active_slot is not None:
            pad = get_state(self.active_slot)
            if pad is not None:
                return pad
            # Lost it; force an immediate rescan rather than waiting out the timer.
            self.active_slot = None
            self._next_scan = 0.0

        slot = self.find()
        return get_state(slot) if slot is not None else None
