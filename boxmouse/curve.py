"""Analog stick conditioning: calibration, deadzones and response curves.

This module is pure maths with no Windows dependency, which keeps it directly
unit-testable. The three ideas that make a thumbstick feel like a mouse rather
than a toy:

1. **Auto-calibrated centre.** Worn controllers rest off-centre. The Xbox 360
   pad this was written against rests at roughly ``(-0.11, +0.08)`` on the right
   stick, which a naive implementation reads as constant slow drift.
2. **Radial deadzone.** Treating each axis separately carves a square hole out
   of the stick's circular range, so diagonals engage sooner than cardinals and
   the cursor snaps to the axes.
3. **Exponential response.** A linear stick is either too slow to cross the
   screen or too twitchy to hit a button. Raising the normalised magnitude to a
   power keeps fine control near the centre and speed at the edge.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(slots=True)
class StickShape:
    """Tuning for one stick."""

    #: Fraction of travel ignored around the centre.
    deadzone: float = 0.20
    #: Deflection treated as maximum; compensates for sticks that cannot reach
    #: the rim in the diagonals.
    saturation: float = 0.95
    #: Response curve power. 1.0 is linear; higher favours precision.
    exponent: float = 2.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.deadzone < 1.0:
            raise ValueError(f"deadzone must be in [0, 1), got {self.deadzone}")
        if not 0.0 < self.saturation <= 1.0:
            raise ValueError(f"saturation must be in (0, 1], got {self.saturation}")
        if self.saturation <= self.deadzone:
            raise ValueError("saturation must exceed deadzone")
        if self.exponent <= 0.0:
            raise ValueError(f"exponent must be positive, got {self.exponent}")


def apply_curve(
    x: float,
    y: float,
    shape: StickShape,
    center: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float, float]:
    """Condition a raw stick reading.

    Returns ``(dx, dy, magnitude)`` where ``dx``/``dy`` form a vector whose
    length is the curved magnitude in ``0.0..1.0``. Inside the deadzone every
    value is exactly zero.
    """
    x -= center[0]
    y -= center[1]

    raw = math.hypot(x, y)
    if raw <= shape.deadzone:
        return 0.0, 0.0, 0.0

    # Unit direction is taken before rescaling so the curve never bends the
    # direction the user is pointing.
    ux = x / raw
    uy = y / raw

    span = shape.saturation - shape.deadzone
    normalized = min(1.0, (raw - shape.deadzone) / span)
    curved = normalized**shape.exponent
    return ux * curved, uy * curved, curved


@dataclass(slots=True)
class StickCalibrator:
    """Learns a stick's resting offset from its first few frames.

    Calibration is refused if the samples are not stable or sit implausibly far
    from centre, which is what happens when the user is already holding the
    stick as boxMouse starts. In that case the centre stays at the origin and
    the plain deadzone takes over.
    """

    #: Samples to collect before deciding.
    window: int = 60
    #: Largest spread across the window that still counts as "at rest".
    max_jitter: float = 0.06
    #: Largest offset accepted as genuine drift rather than a held stick.
    max_offset: float = 0.35

    _xs: list[float] = field(default_factory=list, init=False)
    _ys: list[float] = field(default_factory=list, init=False)
    center: tuple[float, float] = field(default=(0.0, 0.0), init=False)
    done: bool = field(default=False, init=False)
    accepted: bool = field(default=False, init=False)

    def feed(self, x: float, y: float) -> bool:
        """Add one sample. Returns ``True`` once calibration has concluded."""
        if self.done:
            return True

        self._xs.append(x)
        self._ys.append(y)
        if len(self._xs) < self.window:
            return False

        self.done = True
        spread = max(
            max(self._xs) - min(self._xs),
            max(self._ys) - min(self._ys),
        )
        mx = sum(self._xs) / len(self._xs)
        my = sum(self._ys) / len(self._ys)

        if spread <= self.max_jitter and math.hypot(mx, my) <= self.max_offset:
            self.center = (mx, my)
            self.accepted = True
        else:
            self.center = (0.0, 0.0)
            self.accepted = False

        self._xs.clear()
        self._ys.clear()
        return True

    def reset(self) -> None:
        self._xs.clear()
        self._ys.clear()
        self.center = (0.0, 0.0)
        self.done = False
        self.accepted = False


@dataclass(slots=True)
class SubPixelAccumulator:
    """Carries fractional movement between frames.

    Truncating to whole pixels every frame would throw away up to a pixel each
    time, so a gentle stick tilt at 250 Hz produces no motion at all. Keeping
    the remainder makes slow, precise movement possible.
    """

    _rx: float = 0.0
    _ry: float = 0.0

    def step(self, fx: float, fy: float) -> tuple[int, int]:
        self._rx += fx
        self._ry += fy
        ix = math.trunc(self._rx)
        iy = math.trunc(self._ry)
        self._rx -= ix
        self._ry -= iy
        return ix, iy

    def reset(self) -> None:
        self._rx = 0.0
        self._ry = 0.0


@dataclass(slots=True)
class RepeatTimer:
    """Key-repeat timing: one action on press, then a burst after a delay."""

    delay: float = 0.45
    interval: float = 0.06
    _armed_at: float | None = field(default=None, init=False)
    _last_fire: float = field(default=0.0, init=False)

    def press(self, now: float) -> None:
        self._armed_at = now
        self._last_fire = now

    def release(self) -> None:
        self._armed_at = None

    def should_repeat(self, now: float) -> bool:
        if self._armed_at is None:
            return False
        if now - self._armed_at < self.delay:
            return False
        if now - self._last_fire < self.interval:
            return False
        self._last_fire = now
        return True
