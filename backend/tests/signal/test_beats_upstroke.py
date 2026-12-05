import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import rate_guided_beats, upstroke_midpoints
from tests.signal.synthetic import FPS, webcam_timestamps

SEED = 20261205
SHAPE_SIZE = 60
SHAPE_PERIOD = 10.0
FLAT_LEVEL = 1.0
FLAT_PEAK = 20
RAMP_START = 40
RAMP_STEPS = 3
RAMP_STEP_SIZES = [2.0**-8, 2.0**-40]
TIME_TOLERANCE_MS = 1e-6
RATE_HZ = 1.2
CYCLE_FRAMES = 25
LOW_FRAMES = 5
CYCLE_COUNT = 10
WINDOW_FRAMES = 256
FLAT_CYCLE = 5
FLAT_TIP_OFFSET = 16


def one_ulp_above(level: float) -> float:
    tip = float(np.nextafter(level, np.inf))
    assert 0.5 * (level + tip) == level
    return tip


def jittered_grid() -> NDArray[np.float64]:
    grid = webcam_timestamps(np.random.default_rng(SEED), SHAPE_SIZE / FPS)
    assert grid.size == SHAPE_SIZE
    return grid


def flat_shape_with_tip() -> NDArray[np.float64]:
    shape = np.full(SHAPE_SIZE, FLAT_LEVEL)
    shape[FLAT_PEAK] = one_ulp_above(FLAT_LEVEL)
    return shape


def add_ramp(shape: NDArray[np.float64], step: float) -> int:
    for index in range(RAMP_STEPS + 1):
        shape[RAMP_START + index] = FLAT_LEVEL + index * step
    return RAMP_START + RAMP_STEPS


def plateau_pulse_with_flat_tip() -> NDArray[np.float64]:
    phase = np.arange(WINDOW_FRAMES) % CYCLE_FRAMES
    pulse = np.where(phase < LOW_FRAMES, 1.0, 0.0)
    mean = pulse.sum() / WINDOW_FRAMES
    tip = one_ulp_above(mean)
    pulse[FLAT_CYCLE * CYCLE_FRAMES + LOW_FRAMES + FLAT_TIP_OFFSET] = mean - tip
    assert pulse.mean() == mean
    assert mean - pulse.min() == tip
    return pulse


def plateau_rise_times_ms(cycles: list[int]) -> NDArray[np.float64]:
    frame_ms = 1000.0 / FPS
    return np.array(
        [(cycle * CYCLE_FRAMES + LOW_FRAMES - 0.5) * frame_ms for cycle in cycles]
    )


def test_upstroke_midpoints_skips_peak_one_ulp_above_its_foot() -> None:
    times = upstroke_midpoints(
        jittered_grid(), flat_shape_with_tip(), np.array([FLAT_PEAK]), SHAPE_PERIOD
    )

    assert times.size == 0


@pytest.mark.parametrize("step", RAMP_STEP_SIZES)
def test_upstroke_midpoints_still_times_small_rise_beside_one_ulp_peak(
    step: float,
) -> None:
    grid = jittered_grid()
    shape = flat_shape_with_tip()
    apex = add_ramp(shape, step)
    crossing = RAMP_START + 1
    expected = grid[crossing] + 0.5 * (grid[crossing + 1] - grid[crossing])

    times = upstroke_midpoints(grid, shape, np.array([FLAT_PEAK, apex]), SHAPE_PERIOD)

    np.testing.assert_allclose(times, [expected], rtol=0.0, atol=TIME_TOLERANCE_MS)


def test_rate_guided_beats_skips_beat_one_ulp_above_its_foot() -> None:
    timestamps = np.arange(WINDOW_FRAMES) * (1000.0 / FPS)

    beats = rate_guided_beats(timestamps, plateau_pulse_with_flat_tip(), RATE_HZ)

    expected = plateau_rise_times_ms(
        [cycle for cycle in range(CYCLE_COUNT) if cycle != FLAT_CYCLE]
    )
    np.testing.assert_allclose(beats, expected, rtol=0.0, atol=TIME_TOLERANCE_MS)
