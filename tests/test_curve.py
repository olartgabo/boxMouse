"""Tests for stick conditioning. Pure maths, no Windows APIs involved."""

from __future__ import annotations

import math

import pytest

from boxmouse.curve import (
    RepeatTimer,
    StickCalibrator,
    StickShape,
    SubPixelAccumulator,
    apply_curve,
)


class TestStickShape:
    def test_rejects_deadzone_above_saturation(self):
        with pytest.raises(ValueError, match="saturation must exceed deadzone"):
            StickShape(deadzone=0.9, saturation=0.5)

    @pytest.mark.parametrize("bad", [-0.1, 1.0, 1.5])
    def test_rejects_out_of_range_deadzone(self, bad):
        with pytest.raises(ValueError, match="deadzone"):
            StickShape(deadzone=bad)

    def test_rejects_non_positive_exponent(self):
        with pytest.raises(ValueError, match="exponent"):
            StickShape(exponent=0.0)


class TestApplyCurve:
    def test_inside_deadzone_is_exactly_zero(self):
        shape = StickShape(deadzone=0.25)
        assert apply_curve(0.1, 0.1, shape) == (0.0, 0.0, 0.0)

    def test_deadzone_is_radial_not_per_axis(self):
        """A diagonal push must clear the deadzone by total magnitude.

        With a square deadzone, (0.2, 0.2) reads as dead on both axes even
        though the stick is 0.28 from centre.
        """
        shape = StickShape(deadzone=0.25)
        assert apply_curve(0.2, 0.2, shape)[2] > 0.0  # magnitude 0.283
        assert apply_curve(0.2, 0.0, shape)[2] == 0.0  # magnitude 0.200

    def test_full_deflection_reaches_unit_magnitude(self):
        shape = StickShape(deadzone=0.2, saturation=0.9, exponent=2.0)
        _, _, mag = apply_curve(0.0, 1.0, shape)
        assert mag == pytest.approx(1.0)

    def test_saturation_clamps_beyond_one(self):
        shape = StickShape(deadzone=0.1, saturation=0.5)
        _, _, mag = apply_curve(1.0, 0.0, shape)
        assert mag == pytest.approx(1.0)

    def test_direction_is_preserved_by_the_curve(self):
        shape = StickShape(deadzone=0.1, exponent=3.0)
        dx, dy, mag = apply_curve(0.6, 0.6, shape)
        assert dx == pytest.approx(dy)  # 45 degrees in, 45 degrees out
        assert math.hypot(dx, dy) == pytest.approx(mag)

    def test_exponent_above_one_slows_the_centre(self):
        linear = StickShape(deadzone=0.0, saturation=1.0, exponent=1.0)
        curved = StickShape(deadzone=0.0, saturation=1.0, exponent=3.0)
        assert apply_curve(0.3, 0.0, curved)[2] < apply_curve(0.3, 0.0, linear)[2]

    def test_center_offset_cancels_drift(self):
        """A stick resting off-centre must produce no movement.

        These are the real resting values measured from the controller this was
        developed against.
        """
        shape = StickShape(deadzone=0.15)
        drift = (-0.1118, 0.0828)
        assert apply_curve(drift[0], drift[1], shape, center=drift) == (0.0, 0.0, 0.0)

    def test_uncorrected_drift_would_escape_a_small_deadzone(self):
        """Guards the premise: without calibration this drift moves the cursor."""
        shape = StickShape(deadzone=0.10)
        assert apply_curve(-0.1118, 0.0828, shape)[2] > 0.0


class TestStickCalibrator:
    def test_accepts_a_steady_offset(self):
        cal = StickCalibrator(window=10)
        for _ in range(10):
            assert cal.feed(-0.11, 0.08) in (False, True)
        assert cal.done and cal.accepted
        assert cal.center == pytest.approx((-0.11, 0.08))

    def test_reports_completion_on_the_final_sample(self):
        cal = StickCalibrator(window=3)
        assert cal.feed(0.0, 0.0) is False
        assert cal.feed(0.0, 0.0) is False
        assert cal.feed(0.0, 0.0) is True

    def test_rejects_a_held_stick(self):
        """Starting with the stick pushed must not bake that in as centre."""
        cal = StickCalibrator(window=10, max_offset=0.35)
        for _ in range(10):
            cal.feed(0.8, 0.0)
        assert cal.done and not cal.accepted
        assert cal.center == (0.0, 0.0)

    def test_rejects_a_moving_stick(self):
        cal = StickCalibrator(window=10, max_jitter=0.05)
        for i in range(10):
            cal.feed(0.02 * i, 0.0)  # spread of 0.18
        assert cal.done and not cal.accepted
        assert cal.center == (0.0, 0.0)

    def test_reset_allows_recalibration(self):
        cal = StickCalibrator(window=2)
        cal.feed(0.5, 0.5)
        cal.feed(0.5, 0.5)
        assert cal.done
        cal.reset()
        assert not cal.done and cal.center == (0.0, 0.0)


class TestSubPixelAccumulator:
    def test_accumulates_movement_smaller_than_a_pixel(self):
        """Sub-pixel steps must eventually move, not be truncated to nothing.

        Truncating each frame independently would yield zero here. The total
        tracks the ideal to within the pixel still held in the remainder.
        """
        acc = SubPixelAccumulator()
        moved = sum(acc.step(0.3, 0.0)[0] for _ in range(10))
        assert moved > 0
        assert abs(moved - 3.0) <= 1.0

    def test_single_small_step_yields_no_movement(self):
        assert SubPixelAccumulator().step(0.4, 0.4) == (0, 0)

    def test_truncates_toward_zero_symmetrically(self):
        acc = SubPixelAccumulator()
        assert acc.step(-0.6, 0.0) == (0, 0)
        assert acc.step(-0.6, 0.0) == (-1, 0)

    def test_no_drift_accumulates_over_many_frames(self):
        acc = SubPixelAccumulator()
        total = sum(acc.step(1.5, 0.0)[0] for _ in range(100))
        assert total == 150

    def test_reset_clears_the_remainder(self):
        acc = SubPixelAccumulator()
        acc.step(0.9, 0.9)
        acc.reset()
        assert acc.step(0.5, 0.5) == (0, 0)


class TestRepeatTimer:
    def test_waits_for_the_initial_delay(self):
        t = RepeatTimer(delay=0.4, interval=0.05)
        t.press(0.0)
        assert not t.should_repeat(0.2)
        assert t.should_repeat(0.5)

    def test_repeats_at_the_configured_interval(self):
        t = RepeatTimer(delay=0.4, interval=0.05)
        t.press(0.0)
        assert t.should_repeat(0.5)
        assert not t.should_repeat(0.52)
        assert t.should_repeat(0.56)

    def test_release_stops_repeating(self):
        t = RepeatTimer(delay=0.1, interval=0.05)
        t.press(0.0)
        t.release()
        assert not t.should_repeat(10.0)
