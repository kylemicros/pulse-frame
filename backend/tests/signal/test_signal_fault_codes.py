import math
from collections.abc import Callable

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import (
    beat_band,
    label_intervals,
    rate_guided_beats,
    timing_pulse,
)
from pulse_frame.signal.cross import estimate_cross_rate, phase_lock
from pulse_frame.signal.errors import SignalError
from pulse_frame.signal.hrv import (
    LOCK_HALF_RATE_HALF_WIDTH_HZ,
    LOCK_HARMONIC_HALF_WIDTH_HZ,
    HrvTracker,
)
from pulse_frame.signal.live import LiveHrv
from pulse_frame.signal.pos import pos_pulse
from pulse_frame.signal.resample import resample_uniform
from pulse_frame.signal.tracker import PulseTracker, RegionColours

FS_HZ = 30.0
GOOD = (150.0, 118.0, 102.0)
ROWS = np.array([[120.0, 110.0, 100.0], [121.0, 111.0, 101.0], [122.0, 112.0, 102.0]])
PULSES = np.array([[1.0, 2.0, 3.0, 2.0], [2.0, 1.0, 3.0, 1.0]])
FLAT_PULSE = np.full((1, 200), 0.5)


def regions(**odd: tuple[float, ...]) -> RegionColours:
    colours: dict[str, tuple[float, ...]] = {
        "forehead": GOOD,
        "left_cheek": GOOD,
        "right_cheek": GOOD,
    }
    colours.update(odd)
    return RegionColours(**colours)


def locked(pulses: NDArray[np.float64], fs_hz: float, rate_hz: float) -> float:
    return phase_lock(
        pulses,
        fs_hz,
        rate_hz,
        harmonic_half_width_hz=LOCK_HARMONIC_HALF_WIDTH_HZ,
        half_rate_half_width_hz=LOCK_HALF_RATE_HALF_WIDTH_HZ,
    )


def labelled(
    beats_ms: list[float],
    moving: list[bool],
    low_quality: list[bool],
    stable_until_ms: float,
) -> object:
    return label_intervals(
        np.array(beats_ms),
        sample_times_ms=np.array([0.0, 33.0]),
        moving=np.array(moving, dtype=np.bool_),
        low_quality=np.array(low_quality, dtype=np.bool_),
        stable_until_ms=stable_until_ms,
    )


PULSE_FAULTS: dict[str, tuple[Callable[[], object], str]] = {
    "tracker_nan_rate_before_short_window": (
        lambda: PulseTracker(fs_hz=math.nan, window_s=5.0, min_seconds=20.0),
        "BAD_SAMPLE_RATE",
    ),
    "tracker_add_nan_time_before_nan_colour": (
        lambda: PulseTracker().add(math.nan, regions(forehead=(math.nan, 1.0, 1.0))),
        "BAD_TIMESTAMPS",
    ),
    "resample_three_samples_collapsing_to_one": (
        lambda: resample_uniform(np.array([5.0, 5.0, 4.0]), ROWS, FS_HZ),
        "NOT_ENOUGH_SAMPLES",
    ),
    "resample_zero_rate_before_nan_time": (
        lambda: resample_uniform(np.array([0.0, math.nan, 66.0]), ROWS, 0.0),
        "BAD_SAMPLE_RATE",
    ),
    "pos_negative_rate_before_zero_window": (
        lambda: pos_pulse(ROWS, -1.0, 0.0),
        "BAD_SAMPLE_RATE",
    ),
    "cross_rate_infinite_pulse": (
        lambda: estimate_cross_rate(
            np.array([[1.0, 2.0, 3.0], [1.0, math.inf, 3.0]]), FS_HZ
        ),
        "BAD_VALUES",
    ),
    "cross_rate_zero_rate_before_nan_pulse": (
        lambda: estimate_cross_rate(
            np.array([[1.0, math.nan, 3.0], [1.0, 2.0, 3.0]]), 0.0
        ),
        "BAD_SAMPLE_RATE",
    ),
}

HRV_FAULTS: dict[str, tuple[Callable[[], object], str]] = {
    "hrv_tracker_add_nan_time_before_nan_colour": (
        lambda: HrvTracker().add(math.nan, regions(forehead=(math.nan, 1.0, 1.0))),
        "BAD_TIMESTAMPS",
    ),
    "live_add_infinite_time_without_a_face": (
        lambda: LiveHrv().add(math.inf, None),
        "BAD_TIMESTAMPS",
    ),
    "live_add_two_channel_right_cheek": (
        lambda: LiveHrv().add(1000.0, regions(right_cheek=(1.0, 1.0))),
        "BAD_VALUES",
    ),
    "beat_band_zero_rate": (
        lambda: beat_band(np.array([1.0, 2.0, 3.0]), 0.0, FS_HZ),
        "BAD_RATE",
    ),
    "beat_band_rate_over_the_highest": (
        lambda: beat_band(np.array([1.0, 2.0, 3.0]), 4.2, FS_HZ),
        "BAD_RATE",
    ),
    "beat_band_nan_value": (
        lambda: beat_band(np.array([1.0, math.nan, 3.0]), 1.2, FS_HZ),
        "BAD_VALUES",
    ),
    "beat_band_nan_rate": (
        lambda: beat_band(np.array([1.0, 2.0, 3.0]), math.nan, FS_HZ),
        "BAD_RATE",
    ),
    "rate_guided_infinite_rate_before_nan_time": (
        lambda: rate_guided_beats(
            np.array([0.0, math.nan, 66.0]), np.array([1.0, 2.0, 3.0]), math.inf, FS_HZ
        ),
        "BAD_RATE",
    ),
    "timing_pulse_nan_region": (
        lambda: timing_pulse(
            np.array([[1.0, math.nan]]), np.array([1.0]), 1.2, FS_HZ
        ),
        "BAD_VALUES",
    ),
    "timing_pulse_rate_over_the_highest": (
        lambda: timing_pulse(PULSES, np.array([1.0, 1.0]), 9.0, FS_HZ),
        "BAD_RATE",
    ),
    "label_intervals_nan_beat_before_short_flags": (
        lambda: labelled([0.0, math.nan], [False, False], [False], 0.0),
        "BAD_TIMESTAMPS",
    ),
    "label_intervals_infinite_stable_time": (
        lambda: labelled([0.0, 800.0], [False, False], [False, False], math.inf),
        "BAD_TIMESTAMPS",
    ),
    "phase_lock_zero_rate_before_nan_pulse": (
        lambda: locked(np.array([[1.0, math.nan]]), 0.0, 2.0),
        "BAD_SAMPLE_RATE",
    ),
    "phase_lock_rate_under_the_band": (
        lambda: locked(FLAT_PULSE, FS_HZ, 0.4),
        "BAD_BAND",
    ),
    "phase_lock_rate_over_nyquist": (
        lambda: locked(FLAT_PULSE, FS_HZ, 28.0),
        "BAD_BAND",
    ),
}


@pytest.mark.parametrize(
    ("call", "code"), list(PULSE_FAULTS.values()), ids=list(PULSE_FAULTS)
)
def test_pulse_maths_fault_raises_its_coded_error(
    call: Callable[[], object], code: str
) -> None:
    with pytest.raises(SignalError) as caught:
        call()

    assert caught.value.code == code
    assert caught.value.message
    assert caught.value.action


@pytest.mark.parametrize(
    ("call", "code"), list(HRV_FAULTS.values()), ids=list(HRV_FAULTS)
)
def test_hrv_maths_fault_raises_its_coded_error(
    call: Callable[[], object], code: str
) -> None:
    with pytest.raises(SignalError) as caught:
        call()

    assert caught.value.code == code
    assert caught.value.message
    assert caught.value.action
