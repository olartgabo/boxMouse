"""Synthetic mouse and keyboard input via the Win32 ``SendInput`` API.

Everything boxMouse emits is stamped with :data:`SIGNATURE` in ``dwExtraInfo``
so our own events can be told apart from real hardware if a hook ever needs to.
"""

from __future__ import annotations

import contextlib
import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)

#: Arbitrary marker written into ``dwExtraInfo`` on every event we synthesise.
SIGNATURE = 0xB0C3110

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
WHEEL_DELTA = 120

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

ULONG_PTR = wintypes.WPARAM


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
_user32.SendInput.restype = wintypes.UINT
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetSystemMetrics.restype = ctypes.c_int
_user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
_user32.VkKeyScanW.restype = ctypes.c_short


def set_dpi_aware() -> None:
    """Opt into physical pixels so cursor maths is not silently scaled."""
    try:
        # -4 == PER_MONITOR_AWARE_V2
        ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        # Pre-1703 Windows only has the process-wide switch.
        with contextlib.suppress(Exception):
            _user32.SetProcessDPIAware()


def _send(*inputs: INPUT) -> int:
    """Dispatch a batch atomically; interleaving with real input is prevented."""
    if not inputs:
        return 0
    n = len(inputs)
    array = (INPUT * n)(*inputs)
    return _user32.SendInput(n, array, ctypes.sizeof(INPUT))


def _mouse(dx: int, dy: int, data: int, flags: int) -> INPUT:
    return INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(
            dx=dx, dy=dy, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=SIGNATURE
        ),
    )


def _key(vk: int, scan: int, flags: int) -> INPUT:
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=SIGNATURE),
    )


# --------------------------------------------------------------------------
# Mouse
# --------------------------------------------------------------------------


def move_relative(dx: int, dy: int) -> None:
    """Nudge the cursor by whole pixels.

    Relative moves pass through the pointer acceleration curve the user has
    configured in Windows, which is what makes this feel like a real mouse.
    """
    if dx or dy:
        _send(_mouse(dx, dy, 0, MOUSEEVENTF_MOVE))


def virtual_screen() -> tuple[int, int, int, int]:
    """Bounding box of every monitor as ``(x, y, width, height)``."""
    return (
        _user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        _user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        _user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
        _user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )


def move_absolute(x: int, y: int) -> None:
    """Jump the cursor to a virtual-desktop pixel coordinate.

    Absolute events are normalised against the *whole* virtual desktop, not the
    primary monitor, so this lands correctly on multi-monitor setups.
    """
    vx, vy, vw, vh = virtual_screen()
    if vw <= 1 or vh <= 1:
        return
    nx = int(round((x - vx) * 65535.0 / (vw - 1)))
    ny = int(round((y - vy) * 65535.0 / (vh - 1)))
    nx = max(0, min(65535, nx))
    ny = max(0, min(65535, ny))
    _send(
        _mouse(
            nx, ny, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        )
    )


def get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


_BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "x1": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON1),
    "x2": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON2),
}


def mouse_down(button: str = "left") -> None:
    down, _, data = _BUTTON_FLAGS[button]
    _send(_mouse(0, 0, data, down))


def mouse_up(button: str = "left") -> None:
    _, up, data = _BUTTON_FLAGS[button]
    _send(_mouse(0, 0, data, up))


def click(button: str = "left") -> None:
    down, up, data = _BUTTON_FLAGS[button]
    _send(_mouse(0, 0, data, down), _mouse(0, 0, data, up))


def scroll_vertical(clicks: float) -> None:
    """Positive scrolls up (away from the user)."""
    delta = int(round(clicks * WHEEL_DELTA))
    if delta:
        _send(_mouse(0, 0, delta & 0xFFFFFFFF, MOUSEEVENTF_WHEEL))


def scroll_horizontal(clicks: float) -> None:
    """Positive scrolls right."""
    delta = int(round(clicks * WHEEL_DELTA))
    if delta:
        _send(_mouse(0, 0, delta & 0xFFFFFFFF, MOUSEEVENTF_HWHEEL))


# --------------------------------------------------------------------------
# Keyboard
# --------------------------------------------------------------------------

VK: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "clear": 0x0C,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "apps": 0x5D,
    "numpad0": 0x60,
    "numpad1": 0x61,
    "numpad2": 0x62,
    "numpad3": 0x63,
    "numpad4": 0x64,
    "numpad5": 0x65,
    "numpad6": 0x66,
    "numpad7": 0x67,
    "numpad8": 0x68,
    "numpad9": 0x69,
    "multiply": 0x6A,
    "add": 0x6B,
    "subtract": 0x6D,
    "decimal": 0x6E,
    "divide": 0x6F,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "lshift": 0xA0,
    "rshift": 0xA1,
    "lctrl": 0xA2,
    "rctrl": 0xA3,
    "lalt": 0xA4,
    "ralt": 0xA5,
    "semicolon": 0xBA,
    "plus": 0xBB,
    "comma": 0xBC,
    "minus": 0xBD,
    "period": 0xBE,
    "slash": 0xBF,
    "backtick": 0xC0,
    "lbracket": 0xDB,
    "backslash": 0xDC,
    "rbracket": 0xDD,
    "quote": 0xDE,
}
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK[_c] = ord(_c.upper())
for _d in "0123456789":
    VK[_d] = ord(_d)

#: Keys that must carry ``KEYEVENTF_EXTENDEDKEY`` to be interpreted correctly.
_EXTENDED = {
    0x21,
    0x22,
    0x23,
    0x24,
    0x25,
    0x26,
    0x27,
    0x28,
    0x2D,
    0x2E,
    0x5B,
    0x5C,
    0x5D,
    0x6F,
    0x90,
    0xA3,
    0xA5,
}

_MODIFIER_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "c": "ctrl",
    "shift": "shift",
    "s": "shift",
    "alt": "alt",
    "a": "alt",
    "win": "win",
    "super": "win",
    "meta": "win",
}


def key_down(vk: int) -> None:
    flags = KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0
    _send(_key(vk, 0, flags))


def key_up(vk: int) -> None:
    flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0)
    _send(_key(vk, 0, flags))


def parse_chord(chord: str) -> tuple[list[int], int]:
    """Split ``"ctrl+shift+tab"`` into modifier VKs and the terminal key VK.

    Raises ``ValueError`` on an unknown key name so a typo in a config file
    surfaces at load time instead of silently doing nothing.
    """
    parts = [p.strip().lower() for p in chord.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"empty key chord: {chord!r}")

    *mods, key = parts
    mod_vks: list[int] = []
    for m in mods:
        canonical = _MODIFIER_ALIASES.get(m)
        if canonical is None:
            raise ValueError(f"unknown modifier {m!r} in chord {chord!r}")
        mod_vks.append(VK[canonical])

    if key not in VK:
        raise ValueError(f"unknown key {key!r} in chord {chord!r}")
    return mod_vks, VK[key]


def tap(chord: str) -> None:
    """Press and release a chord such as ``"shift+tab"`` or ``"ctrl+c"``."""
    mods, key = parse_chord(chord)
    events: list[INPUT] = []
    for m in mods:
        events.append(_key(m, 0, KEYEVENTF_EXTENDEDKEY if m in _EXTENDED else 0))
    events.append(_key(key, 0, KEYEVENTF_EXTENDEDKEY if key in _EXTENDED else 0))
    events.append(
        _key(key, 0, KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if key in _EXTENDED else 0))
    )
    for m in reversed(mods):
        events.append(
            _key(m, 0, KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if m in _EXTENDED else 0))
        )
    _send(*events)


def type_text(text: str) -> None:
    """Type a literal string.

    Uses ``KEYEVENTF_UNICODE`` so the result is independent of the active
    keyboard layout -- typing ``/`` works the same on QWERTY and Dvorak, and
    accented characters survive intact. Characters outside the BMP are sent as
    UTF-16 surrogate pairs, which is what the API expects.
    """
    events: list[INPUT] = []
    encoded = text.encode("utf-16-le")
    for i in range(0, len(encoded), 2):
        unit = int.from_bytes(encoded[i : i + 2], "little")
        events.append(_key(0, unit, KEYEVENTF_UNICODE))
        events.append(_key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    # SendInput takes a UINT count, but very long strings are split anyway to
    # keep each batch comfortably small.
    for i in range(0, len(events), 512):
        _send(*events[i : i + 512])
