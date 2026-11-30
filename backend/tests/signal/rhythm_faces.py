from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from pulse_frame.signal.rhythm import (
    RhythmReading,
    RhythmTracker,
    TimedReading,
    rhythm_reading,
)
from pulse_frame.signal.tracker import Reading, ReadingState
from tests.signal.synthetic import (
    RED_HARMONIC_PHASE,
    RED_HARMONIC_RATIOS,
    RED_NOISE_SHARED,
    RED_PULSE_DEPTH,
    RED_PULSE_SIGNATURE,
    RED_SKIN_DC,
    Recording,
    region_red_noise,
    wandering_pulse,
    webcam_timestamps,
)

FACE_S = 80.5
WEBCAM_FPS = 30.0
HALF_RATE_PHASE = 0.4
BREATH_HZ = 0.25
OK_QUALITY_DB = 3.0
SETTLE_MS = 20_000.0
MINUTE_MS = 60_000.0
MIN_OK = 30
MAX_SPREAD_BPM = 6.0
STALE_MS = 10_000.0


def paced_timestamps(
    rng: np.random.Generator, duration_s: float, fps: float, dropped_share: float
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    times = webcam_timestamps(rng, duration_s, fps)
    kept = rng.random(times.size) >= dropped_share
    kept[0] = True
    return times, kept


def rhythm_face(
    seed: int,
    bpm: float | None,
    depth: float = RED_PULSE_DEPTH,
    harmonic_ratio: float = RED_HARMONIC_RATIOS[0],
    half_rate_ratio: float = 0.0,
    shared_share: float = RED_NOISE_SHARED,
    fps: float = WEBCAM_FPS,
    dropped_share: float = 0.0,
    duration_s: float = FACE_S,
) -> Recording:
    rng = np.random.default_rng(seed)
    times, kept = paced_timestamps(rng, duration_s, fps, dropped_share)
    seconds = (times - times[0]) / 1000.0
    wave = wandering_pulse(rng, seconds, bpm, harmonic_ratio)
    if bpm is not None and half_rate_ratio > 0.0:
        wave = wave + half_rate_ratio * np.sin(
            np.pi * bpm / 60.0 * seconds + HALF_RATE_PHASE
        )
    pulse = depth * np.outer(wave, RED_PULSE_SIGNATURE)
    noise = region_red_noise(rng, times.size, shared_share)
    regions = RED_SKIN_DC * (1.0 + pulse[:, None, :] + noise)
    return Recording(times[kept], regions[kept])


def swinging_face(
    seed: int,
    bpm: float,
    depth: float,
    half_rate_ratio: float,
    swing_bpm: float,
    harmonic_ratio: float = RED_HARMONIC_RATIOS[0],
) -> Recording:
    rng = np.random.default_rng(seed)
    times, kept = paced_timestamps(rng, FACE_S, WEBCAM_FPS, 0.0)
    seconds = (times - times[0]) / 1000.0
    rate_hz = (bpm + swing_bpm * np.sin(2.0 * np.pi * BREATH_HZ * seconds)) / 60.0
    steps_s = np.diff(seconds, prepend=seconds[0])
    phase = 2.0 * np.pi * np.cumsum(rate_hz * steps_s) + rng.uniform(0.0, 2.0 * np.pi)
    wave = (
        np.sin(phase)
        + harmonic_ratio * np.sin(2.0 * phase + RED_HARMONIC_PHASE)
        + half_rate_ratio * np.sin(phase / 2.0 + HALF_RATE_PHASE)
    )
    pulse = depth * np.outer(wave, RED_PULSE_SIGNATURE)
    noise = region_red_noise(rng, times.size, RED_NOISE_SHARED)
    regions = RED_SKIN_DC * (1.0 + pulse[:, None, :] + noise)
    return Recording(times[kept], regions[kept])


def fed_tracker(recording: Recording) -> RhythmTracker:
    tracker = RhythmTracker()
    for timestamp_ms, colours in recording.samples():
        tracker.add(timestamp_ms, colours)
    return tracker


def face_minute(recording: Recording) -> RhythmReading:
    return fed_tracker(recording).reading(
        float(recording.timestamps_ms[-1]), float(recording.timestamps_ms[0])
    )


def face_minute_both(recording: Recording) -> tuple[RhythmReading, RhythmReading]:
    tracker = fed_tracker(recording)
    newest_ms = float(recording.timestamps_ms[-1])
    first_ms = float(recording.timestamps_ms[0])
    return (
        rhythm_reading(tracker.readings(), newest_ms, first_ms),
        tracker.reading(newest_ms, first_ms),
    )


def timed(
    t_ms: float,
    state: ReadingState = "ok",
    bpm: float = 72.0,
    quality_db: float = OK_QUALITY_DB,
) -> TimedReading:
    if state == "ok":
        return TimedReading(t_ms, Reading(state="ok", bpm=bpm, quality_db=quality_db))
    return TimedReading(t_ms, Reading(state=state, bpm=None, quality_db=None))


def counted_minute(
    readings: Sequence[TimedReading], newest_ms: float, counted_from_ms: float | None
) -> list[TimedReading]:
    if counted_from_ms is None:
        return []
    return [
        r
        for r in readings
        if newest_ms - MINUTE_MS < r.t_ms <= newest_ms
        and r.t_ms - SETTLE_MS >= counted_from_ms
    ]


def expected_rhythm(
    readings: Sequence[TimedReading], newest_ms: float, counted_from_ms: float | None
) -> tuple[int, float | None]:
    ok = [
        r
        for r in counted_minute(readings, newest_ms, counted_from_ms)
        if r.reading.state == "ok" and r.reading.bpm is not None
    ]
    bpms = [r.reading.bpm for r in ok if r.reading.bpm is not None]
    if (
        len(ok) < MIN_OK
        or max(bpms) - min(bpms) > MAX_SPREAD_BPM
        or newest_ms - max(r.t_ms for r in ok) > STALE_MS
    ):
        return len(ok), None
    return len(ok), round(float(np.median(bpms)), 1)
