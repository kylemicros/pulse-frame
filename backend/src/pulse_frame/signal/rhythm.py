import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.signal import hilbert

from pulse_frame.signal.checks import (
    check_min_samples,
    check_region_pulses,
    check_sample_rate,
    check_timestamp,
)
from pulse_frame.signal.cross import (
    estimate_cross_rate,
    gain_corrected,
    region_spectra,
    whitened_cross_power,
)
from pulse_frame.signal.filters import PASS_HIGH_HZ, bandpass
from pulse_frame.signal.hrv import STALE_MS, region_pulses
from pulse_frame.signal.resample import uniform_grid
from pulse_frame.signal.spectrum import MAIN_LOBE_BINS
from pulse_frame.signal.summary import SUMMARY_SPAN_MS
from pulse_frame.signal.tracker import (
    MAX_INPUT_FPS,
    MIN_WINDOW_S,
    PulseTracker,
    Reading,
    RegionColours,
)

type RhythmGate = Literal["pass", "count", "spread", "age", "look"]

READING_WINDOW_MS = MIN_WINDOW_S * 1000.0
MIN_OK_READINGS = 30
MAX_SPREAD_BPM = 6.0
BPM_PLACES = 1
LOOK_AGREEMENT_BPM = 3.0
MAX_LOOK_SUBHARMONIC = 0.10
MAX_HALF_RATE_LOCK = 0.30
MAX_ECHO_RATIO = 0.60
ECHO_MIN_WINDOW_HZ = 0.05
LOCK_HALF_WIDTH_HZ = 0.12
LOCK_ORDER = 2
LOCK_EDGE_SAMPLES = 60
MIN_LOCK_SAMPLES = 2 * LOCK_EDGE_SAMPLES + 1


@dataclass(frozen=True)
class TimedReading:
    t_ms: float
    reading: Reading


@dataclass(frozen=True)
class RhythmReading:
    ok_count: int
    bpm: float | None
    gate: RhythmGate


@dataclass(frozen=True)
class MinuteLook:
    rate_bpm: float | None
    subharmonic_ratio: float | None
    phase_lock: float
    moving: bool
    echo: float


NO_RHYTHM = RhythmReading(ok_count=0, bpm=None, gate="count")


def is_counted(timed: TimedReading, newest_ms: float, counted_from_ms: float) -> bool:
    return (
        newest_ms - SUMMARY_SPAN_MS < timed.t_ms <= newest_ms
        and timed.t_ms - READING_WINDOW_MS >= counted_from_ms
    )


def counted_ok(
    readings: Sequence[TimedReading], newest_ms: float, counted_from_ms: float
) -> list[tuple[float, float]]:
    return [
        (timed.t_ms, timed.reading.bpm)
        for timed in readings
        if timed.reading.state == "ok"
        and timed.reading.bpm is not None
        and is_counted(timed, newest_ms, counted_from_ms)
    ]


def rhythm_reading(
    readings: Sequence[TimedReading], newest_ms: float, counted_from_ms: float | None
) -> RhythmReading:
    if counted_from_ms is None:
        return NO_RHYTHM
    ok = counted_ok(readings, newest_ms, counted_from_ms)
    gate = failed_rule(ok, newest_ms)
    if gate != "pass":
        return RhythmReading(ok_count=len(ok), bpm=None, gate=gate)
    bpms = [bpm for _, bpm in ok]
    return RhythmReading(
        ok_count=len(ok),
        bpm=round(float(np.median(bpms)), BPM_PLACES),
        gate="pass",
    )


def failed_rule(ok: Sequence[tuple[float, float]], newest_ms: float) -> RhythmGate:
    if len(ok) < MIN_OK_READINGS:
        return "count"
    bpms = [bpm for _, bpm in ok]
    if max(bpms) - min(bpms) > MAX_SPREAD_BPM:
        return "spread"
    if newest_ms - max(t_ms for t_ms, _ in ok) > STALE_MS:
        return "age"
    return "pass"


def passes_minute_look(look: MinuteLook, reported_bpm: float) -> bool:
    return (
        look.rate_bpm is not None
        and abs(look.rate_bpm - reported_bpm) <= LOOK_AGREEMENT_BPM
        and look.subharmonic_ratio is not None
        and look.subharmonic_ratio < MAX_LOOK_SUBHARMONIC
        and look.phase_lock < MAX_HALF_RATE_LOCK
        and look.echo < MAX_ECHO_RATIO
        and not look.moving
    )


def band_phases(
    pulses: NDArray[np.float64], fs_hz: float, centre_hz: float
) -> NDArray[np.float64]:
    narrow = np.stack(
        [
            bandpass(
                pulse,
                fs_hz,
                centre_hz - LOCK_HALF_WIDTH_HZ,
                centre_hz + LOCK_HALF_WIDTH_HZ,
                order=LOCK_ORDER,
            )
            for pulse in pulses
        ]
    )
    phases = np.angle(hilbert(narrow, axis=1))
    return phases[:, LOCK_EDGE_SAMPLES:-LOCK_EDGE_SAMPLES]


def echo_ratio(pulses: NDArray[np.float64], fs_hz: float, reported_bpm: float) -> float:
    samples = np.asarray(pulses, dtype=np.float64)
    check_sample_rate(fs_hz)
    check_region_pulses(samples)
    rate_hz = reported_bpm / 60.0
    if 2.0 * rate_hz >= PASS_HIGH_HZ:
        return 0.0
    freqs, spectra = region_spectra(samples, fs_hz)
    cross = whitened_cross_power(freqs, spectra)
    half_width_hz = max(MAIN_LOBE_BINS * fs_hz / samples.shape[1], ECHO_MIN_WINDOW_HZ)
    fundamental = window_peak(freqs, cross, rate_hz, half_width_hz, fs_hz)
    harmonic = window_peak(freqs, cross, 2.0 * rate_hz, 2.0 * half_width_hz, fs_hz)
    if fundamental <= 0.0:
        return math.inf
    return math.sqrt(max(harmonic, 0.0) / (2.0 * fundamental))


def window_peak(
    freqs: NDArray[np.float64],
    cross: NDArray[np.float64],
    centre_hz: float,
    half_width_hz: float,
    fs_hz: float,
) -> float:
    inside = np.flatnonzero(np.abs(freqs - centre_hz) <= half_width_hz)
    if inside.size == 0:
        inside = np.array([np.argmin(np.abs(freqs - centre_hz))])
    return float(gain_corrected(freqs, cross, inside, fs_hz).max())


def phase_lock(pulses: NDArray[np.float64], fs_hz: float, reported_bpm: float) -> float:
    samples = np.asarray(pulses, dtype=np.float64)
    check_sample_rate(fs_hz)
    check_region_pulses(samples)
    check_min_samples(samples.shape[1], MIN_LOCK_SAMPLES, "The half rate phase lock")
    half = band_phases(samples, fs_hz, reported_bpm / 120.0)
    full = band_phases(samples, fs_hz, reported_bpm / 60.0)
    per_region = np.exp(1j * (full - 2.0 * half)).mean(axis=1)
    return float(np.abs(per_region.mean()))


class RhythmTracker:
    def __init__(self, fs_hz: float = 30.0) -> None:
        self._fs_hz = fs_hz
        self._pulse = PulseTracker(fs_hz)
        capacity = math.ceil(SUMMARY_SPAN_MS / 1000.0 * MAX_INPUT_FPS) + 1
        self._times: deque[float] = deque(maxlen=capacity)
        self._colours: deque[tuple[float, ...]] = deque(maxlen=capacity)
        self._readings: deque[TimedReading] = deque()
        self._newest_ms: float | None = None
        self._last_motion_ms: float | None = None

    def add(
        self, timestamp_ms: float, regions: RegionColours | None, moving: bool = False
    ) -> None:
        check_timestamp(timestamp_ms)
        if self._newest_ms is not None and timestamp_ms <= self._newest_ms:
            return
        self._newest_ms = float(timestamp_ms)
        if moving:
            self._last_motion_ms = float(timestamp_ms)
        if regions is None:
            self._pulse.tick(timestamp_ms)
        else:
            self._add_sample(float(timestamp_ms), regions, moving)
        self._drop_older_than_minute(float(timestamp_ms))

    def readings(self) -> list[TimedReading]:
        return list(self._readings)

    def reading(self, newest_ms: float, counted_from_ms: float | None) -> RhythmReading:
        counted = rhythm_reading(self._readings, newest_ms, counted_from_ms)
        if counted.bpm is None:
            return counted
        look = self.minute_look(newest_ms, counted.bpm)
        if look is not None and passes_minute_look(look, counted.bpm):
            return counted
        return replace(counted, bpm=None, gate="look")

    def minute_look(self, newest_ms: float, reported_bpm: float) -> MinuteLook | None:
        oldest_ms = newest_ms - SUMMARY_SPAN_MS
        kept = [
            (t_ms, colours)
            for t_ms, colours in zip(self._times, self._colours, strict=True)
            if oldest_ms < t_ms <= newest_ms
        ]
        if not self._resamples_long_enough([t_ms for t_ms, _ in kept]):
            return None
        processed = region_pulses(
            np.array([t_ms for t_ms, _ in kept]),
            np.array([colours for _, colours in kept]),
            self._fs_hz,
        )
        if processed is None:
            return None
        pulses = processed[1]
        estimate = estimate_cross_rate(pulses, self._fs_hz)
        return MinuteLook(
            rate_bpm=None if estimate is None else estimate.bpm,
            subharmonic_ratio=None if estimate is None else estimate.subharmonic_ratio,
            phase_lock=phase_lock(pulses, self._fs_hz, reported_bpm),
            moving=self._moved_since(oldest_ms, newest_ms),
            echo=echo_ratio(pulses, self._fs_hz, reported_bpm),
        )

    def _resamples_long_enough(self, times_ms: Sequence[float]) -> bool:
        if len(times_ms) < 2:
            return False
        grid = uniform_grid(times_ms[0], times_ms[-1], self._fs_hz)
        return grid.size >= MIN_LOCK_SAMPLES

    def _moved_since(self, oldest_ms: float, newest_ms: float) -> bool:
        return (
            self._last_motion_ms is not None
            and oldest_ms < self._last_motion_ms <= newest_ms
        )

    def _add_sample(
        self, timestamp_ms: float, regions: RegionColours, moving: bool
    ) -> None:
        self._pulse.add(timestamp_ms, regions, moving=moving)
        self._times.append(timestamp_ms)
        self._colours.append(
            tuple(float(value) for colour in regions.triples() for value in colour)
        )
        if self._pulse.updated_ms == timestamp_ms:
            self._readings.append(TimedReading(timestamp_ms, self._pulse.reading()))

    def _drop_older_than_minute(self, newest_ms: float) -> None:
        oldest_ms = newest_ms - SUMMARY_SPAN_MS
        while self._readings and self._readings[0].t_ms <= oldest_ms:
            self._readings.popleft()
        while self._times and self._times[0] <= oldest_ms:
            self._times.popleft()
            self._colours.popleft()
