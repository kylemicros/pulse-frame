import pytest

from pulse_frame.signal.hrv import HrvTracker
from tests.frames import SEED
from tests.signal.face_synthetic import harmonic_face, realistic_face
from tests.signal.hrv_tracking import accepted, feed
from tests.signal.synthetic import FPS, constant_recording

LOCK_SPAN_S = 60.0
BEFORE_LOCK_S = 59.0
FAST_RATES_BPM = (100.0, 110.0, 120.0)
FAST_HARMONIC_RATIO = 0.3
SLOW_RATES_BPM = (60.0, 72.0, 80.0)
FACE_SNR_DB = 15.0
FAST_FACE_S = 140.0
SLOW_FACE_S = 60.0
WAIT_SEED = SEED + 73_000
MIN_FIRST_MINUTE_INTERVALS = 15
LONG_RUN_S = 300.0
STEADY_RGB = (150.0, 118.0, 102.0)
BUFFER_SLACK = 1.05


@pytest.mark.parametrize("bpm", FAST_RATES_BPM)
def test_a_fast_true_rate_face_waits_a_minute_for_beats_then_reads(
    bpm: float,
) -> None:
    face = harmonic_face(
        bpm, FAST_HARMONIC_RATIO, FACE_SNR_DB, WAIT_SEED + int(bpm), FAST_FACE_S
    )
    tracker = HrvTracker()

    feed(tracker, face.recording.until(BEFORE_LOCK_S))
    early = tracker.intervals()
    feed(tracker, face.recording.after(BEFORE_LOCK_S))

    assert early == []
    assert accepted(tracker.intervals())
    assert tracker.reading().rmssd_ms is not None


@pytest.mark.parametrize("bpm", SLOW_RATES_BPM)
def test_a_face_under_eighty_four_bpm_gets_beats_in_its_first_minute(
    bpm: float,
) -> None:
    face = realistic_face(bpm, FACE_SNR_DB, WAIT_SEED + int(bpm), SLOW_FACE_S)
    tracker = HrvTracker()

    feed(tracker, face.recording.until(BEFORE_LOCK_S))

    assert len(accepted(tracker.intervals())) >= MIN_FIRST_MINUTE_INTERVALS


def test_the_colour_buffer_holds_no_more_than_the_lock_span() -> None:
    recording = constant_recording(STEADY_RGB, WAIT_SEED, LONG_RUN_S)
    tracker = HrvTracker()

    feed(tracker, recording)

    assert tracker.buffered_samples() <= BUFFER_SLACK * LOCK_SPAN_S * FPS
