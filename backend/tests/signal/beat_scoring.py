import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pulse_frame.signal.hrv import agreeing_regions, beat_rate_hz, region_pulses
from pulse_frame.signal.tracker import REGION_COUNT
from tests.signal.beat_reference import todays_window_snr_db
from tests.signal.synthetic import FPS, Recording

CYCLE_POINTS = 64
QUARTER_PERIOD_SHARE = 0.25
TRUTH_EDGE_MS = 1_500.0


@dataclass(frozen=True)
class Window:
    times_ms: NDArray[np.float64]
    colours: NDArray[np.float64]


@dataclass(frozen=True)
class Timing:
    deviations_ms: NDArray[np.float64]
    matched: int
    truth: int


def face_windows(
    recording: Recording, length_s: float, count: int, lead_s: float
) -> Iterator[Window]:
    times = recording.timestamps_ms
    for index in range(count):
        first_ms = times[0] + (lead_s + index * length_s) * 1000.0
        inside = (times >= first_ms) & (times < first_ms + length_s * 1000.0)
        yield Window(
            times_ms=times[inside],
            colours=recording.regions[inside].reshape(-1, REGION_COUNT * 3),
        )


def beats_on_grid(
    grid_ms: NDArray[np.float64], beats_ms: NDArray[np.float64], edge_ms: float = 0.0
) -> NDArray[np.float64]:
    return beats_ms[
        (beats_ms >= grid_ms[0] + edge_ms) & (beats_ms <= grid_ms[-1] - edge_ms)
    ]


def oracle_cycle_snr_db(
    grid_ms: NDArray[np.float64],
    pulse: NDArray[np.float64],
    truth_ms: NDArray[np.float64],
) -> float:
    positions_at = np.interp(
        beats_on_grid(grid_ms, truth_ms), grid_ms, np.arange(grid_ms.size)
    )
    starts = positions_at[:-1]
    lengths = np.diff(positions_at)
    phases = np.arange(CYCLE_POINTS) / CYCLE_POINTS
    positions = starts[:, None] + lengths[:, None] * phases[None, :]
    blood = -np.asarray(pulse, dtype=np.float64)
    cycles = np.interp(positions, np.arange(blood.size), blood)
    cycles -= cycles.mean(axis=1, keepdims=True)
    template = cycles.mean(axis=0)
    return 10.0 * math.log10(float(template.var()) / float((cycles - template).var()))


def beat_timing(
    found_ms: NDArray[np.float64],
    grid_ms: NDArray[np.float64],
    truth_ms: NDArray[np.float64],
    bpm: float,
) -> Timing:
    truth = beats_on_grid(grid_ms, truth_ms, TRUTH_EDGE_MS)
    if found_ms.size == 0:
        return Timing(deviations_ms=np.empty(0), matched=0, truth=truth.size)
    nearest = np.abs(found_ms[:, None] - truth[None, :]).argmin(axis=0)
    errors = found_ms[nearest] - truth
    deviations = errors - np.median(errors)
    close = np.abs(deviations) < QUARTER_PERIOD_SHARE * 60_000.0 / bpm
    return Timing(
        deviations_ms=deviations[close], matched=int(close.sum()), truth=truth.size
    )


def jitter_ms(timings: list[Timing]) -> float:
    deviations = np.concatenate([timing.deviations_ms for timing in timings])
    return float(np.sqrt(np.mean(deviations**2)))


def recall(timings: list[Timing]) -> float:
    return sum(t.matched for t in timings) / sum(t.truth for t in timings)


def median_window_jitter_ms(timings: list[Timing]) -> float:
    return float(
        np.median(
            [
                np.sqrt(np.mean(timing.deviations_ms**2))
                for timing in timings
                if timing.deviations_ms.size
            ]
        )
    )


def colours_of(recording: Recording) -> NDArray[np.float64]:
    return recording.regions.reshape(recording.timestamps_ms.size, REGION_COUNT * 3)


def todays_recording_snr_db(recording: Recording) -> float:
    pulses = region_pulses(recording.timestamps_ms, colours_of(recording), FPS)
    assert pulses is not None
    regions = pulses[1]
    agreeing = agreeing_regions(regions, beat_rate_hz(regions, FPS), FPS)
    return todays_window_snr_db(agreeing, beat_rate_hz(agreeing, FPS), FPS)
