import numpy as np
import pytest

from pulse_frame.signal.beats import SNR_FLOOR_DB
from pulse_frame.signal.hrv import segment_beats
from pulse_frame.signal.tracker import UPDATE_INTERVAL_MS
from tests.frames import SEED
from tests.signal.beat_scoring import face_windows
from tests.signal.face_synthetic import harmonic_face
from tests.signal.hrv_tracking import accepted, tracked
from tests.signal.synthetic import FPS, PULSE_DEPTH, PULSE_SIGNATURE, Recording

LOCK_SPAN_MS = 60_000.0
GAP_RATES_BPM = (100.0, 110.0)
MILD_RATIO = 0.3
FACE_SNR_DB = 15.0
GAP_FACE_S = 150.0
GAP_AT_S = 70.0
GAP_S = 2.0
EARLY_GAP_AT_S = 50.0
SETTLED_AFTER_GAP_MS = 10_000.0
GAP_SEED = SEED + 91_000
TONE_BPM = 100.0
TONE_FACE_S = 150.0
TONE_AMPLITUDE = 1.0
TONE_WANDER = 0.05
TONE_SEED = SEED + 93_000
TONE_WINDOW_S = 20.5
TONE_WINDOWS = 6
TONE_LEAD_S = 2.0
TRUE_PERIOD_SHARES = (0.8, 1.2)
MIN_RELEASED_INTERVALS = 30


def with_gap(recording: Recording, at_s: float) -> Recording:
    seconds = (recording.timestamps_ms - recording.timestamps_ms[0]) / 1000.0
    keep = (seconds < at_s) | (seconds >= at_s + GAP_S)
    return Recording(recording.timestamps_ms[keep], recording.regions[keep])


def gap_end_ms(recording: Recording, at_s: float) -> float:
    first_ms = float(recording.timestamps_ms[0])
    after = recording.timestamps_ms[recording.timestamps_ms > first_ms + at_s * 1000.0]
    return float(after[0])


def gapped_face(bpm: float, at_s: float) -> Recording:
    face = harmonic_face(bpm, MILD_RATIO, FACE_SNR_DB, GAP_SEED + int(bpm), GAP_FACE_S)
    return with_gap(face.recording, at_s)


@pytest.mark.parametrize("bpm", GAP_RATES_BPM)
def test_a_fast_face_is_blocked_until_a_minute_after_a_gap_then_released(
    bpm: float,
) -> None:
    recording = gapped_face(bpm, GAP_AT_S)
    end_ms = gap_end_ms(recording, GAP_AT_S)
    tracker = tracked(recording)
    checks = [c for c in tracker.window_checks() if c.snr_db >= SNR_FLOOR_DB]

    waiting = [
        c
        for c in checks
        if end_ms + SETTLED_AFTER_GAP_MS
        <= c.t_ms
        < end_ms + LOCK_SPAN_MS - UPDATE_INTERVAL_MS
    ]
    released = [c for c in checks if c.t_ms >= end_ms + LOCK_SPAN_MS]
    later = [i for i in accepted(tracker.intervals()) if i.start_ms > end_ms]

    assert waiting
    assert all(c.doubled for c in waiting)
    assert any(not c.doubled for c in released)
    assert later


@pytest.mark.parametrize("bpm", GAP_RATES_BPM)
def test_beats_before_a_gap_that_never_got_a_full_minute_are_never_released(
    bpm: float,
) -> None:
    recording = gapped_face(bpm, EARLY_GAP_AT_S)
    end_ms = gap_end_ms(recording, EARLY_GAP_AT_S)

    intervals = tracked(recording).intervals()

    assert intervals
    assert all(i.start_ms >= end_ms for i in intervals)


def half_rate_tone_face() -> Recording:
    face = harmonic_face(TONE_BPM, MILD_RATIO, FACE_SNR_DB, TONE_SEED, TONE_FACE_S)
    recording = face.recording
    rng = np.random.default_rng(TONE_SEED)
    seconds = (recording.timestamps_ms - recording.timestamps_ms[0]) / 1000.0
    phase = 2.0 * np.pi * TONE_BPM / 120.0 * seconds + TONE_WANDER * np.cumsum(
        rng.standard_normal(seconds.size)
    )
    tone = TONE_AMPLITUDE * np.sin(phase)
    sway = 1.0 + PULSE_DEPTH * tone[:, None, None] * PULSE_SIGNATURE[None, None, :]
    return Recording(recording.timestamps_ms, recording.regions * sway)


def test_a_true_rate_face_flagged_by_the_subharmonic_rule_gets_its_beats_back() -> None:
    recording = half_rate_tone_face()
    flagged = [
        segment.doubled
        for window in face_windows(recording, TONE_WINDOW_S, TONE_WINDOWS, TONE_LEAD_S)
        for segment in segment_beats(window.times_ms, window.colours, FPS)
    ]
    assert flagged
    assert all(flagged)
    low, high = TRUE_PERIOD_SHARES
    period_ms = 60_000.0 / TONE_BPM
    from_ms = float(recording.timestamps_ms[0]) + LOCK_SPAN_MS

    kept = accepted(tracked(recording).intervals())

    released = [
        i
        for i in kept
        if i.start_ms >= from_ms and low * period_ms <= i.ibi_ms <= high * period_ms
    ]
    assert len(released) >= MIN_RELEASED_INTERVALS
