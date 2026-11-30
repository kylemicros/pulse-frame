from dataclasses import replace

import pytest

from pulse_frame.signal.live import LiveHrv
from pulse_frame.signal.rhythm import RhythmReading, RhythmTracker
from pulse_frame.tools import replay
from tests.counted_runs import RHYTHM_RUNS, WARMED_UP_RUNS, frames_of, replayed
from tests.frames import TRUE_BPM
from tests.signal.face_synthetic import realistic_face
from tests.signal.rhythm_faces import expected_rhythm, rhythm_face
from tests.signal.synthetic import Recording

TRUTH_TOLERANCE_BPM = 2.0
AGREEMENT_BPM = 2.0
AGREEMENT_SEED = 20261129_800
AGREEMENT_FACES = [
    pytest.param(bpm, snr_db, id=f"{bpm:g}_bpm_at_{snr_db:g}_db")
    for snr_db in (3.0, 6.0, 10.0)
    for bpm in (52.0, 64.0, 76.0)
]
FACE_RUN_S = 140.0
NO_PULSE_SEED = 20261129_900
NO_PULSE_RUN_S = 150.0
TODAYS_CODES = {"SIGNAL_TOO_WEAK", "READING_FLOOR_NOT_CLEARED"}
CACHE_SEED = 20261130_900
CACHE_BPM = 72.0
CACHE_DEPTH = 0.02
CACHE_RUN_S = 125.0
SAMPLE_EVERY_MS = 1_000.0
REJECTED_BACK_MS = 500.0
MIN_DISTINCT_COUNTS = 10


def fed(recording: Recording) -> LiveHrv:
    live = LiveHrv()
    for t_ms, colours in frames_of(recording):
        live.add(t_ms, colours, moving=False)
    return live


@pytest.mark.parametrize("kind", list(RHYTHM_RUNS))
def test_when_beats_fail_and_the_rhythm_passes_the_result_is_a_rhythm_reading(
    kind: str,
) -> None:
    live = fed(WARMED_UP_RUNS[kind]())
    beats = replay.summarise(replayed(kind))
    newest_ms = live.newest_ms
    assert newest_ms is not None
    _, rhythm_bpm = expected_rhythm(
        live.rhythm_readings(), newest_ms, live.counted_from_ms
    )

    result = live.summary()

    assert beats.bpm is None
    assert rhythm_bpm is not None
    assert abs(rhythm_bpm - TRUE_BPM) <= TRUTH_TOLERANCE_BPM
    assert live.rhythm().bpm == rhythm_bpm
    assert result == replace(beats, bpm=rhythm_bpm, basis="rhythm")
    assert result.rmssd_ms is None
    assert result.sdnn_ms is None
    assert result.bpm_low is None
    assert result.bpm_high is None
    assert live.no_reading() is None


@pytest.mark.parametrize(("bpm", "snr_db"), AGREEMENT_FACES)
def test_when_beats_pass_they_win_and_agree_with_the_rhythm_within_two_bpm(
    bpm: float, snr_db: float
) -> None:
    live = fed(realistic_face(bpm, snr_db, AGREEMENT_SEED, FACE_RUN_S).recording)
    rhythm = live.rhythm()

    result = live.summary()

    assert result.basis == "beats"
    assert result.bpm is not None
    assert rhythm.bpm is not None
    assert abs(result.bpm - rhythm.bpm) <= AGREEMENT_BPM
    assert abs(result.bpm - bpm) <= TRUTH_TOLERANCE_BPM


def test_the_live_rhythm_reading_follows_each_accepted_frame_and_no_rejected_one() -> (
    None
):
    face = rhythm_face(CACHE_SEED, CACHE_BPM, depth=CACHE_DEPTH, duration_s=CACHE_RUN_S)
    live = LiveHrv()
    shadow = RhythmTracker()
    sampled: list[RhythmReading] = []
    next_ms: float | None = None

    for t_ms, colours in face.samples():
        live.add(t_ms, colours, moving=False)
        shadow.add(t_ms, colours, moving=False)
        if next_ms is not None and t_ms < next_ms:
            continue
        next_ms = t_ms + SAMPLE_EVERY_MS
        expected = shadow.reading(t_ms, live.counted_from_ms)
        assert live.rhythm() == expected, t_ms
        live.add(t_ms, colours, moving=True)
        live.add(t_ms - REJECTED_BACK_MS, colours, moving=True)
        assert live.rhythm() == expected, t_ms
        sampled.append(expected)

    gates = {reading.gate for reading in sampled}
    assert len({reading.ok_count for reading in sampled}) > MIN_DISTINCT_COUNTS
    assert {"count", "pass"} <= gates, gates


def test_when_neither_beats_nor_the_rhythm_pass_there_is_no_reading() -> None:
    live = fed(rhythm_face(NO_PULSE_SEED, None, duration_s=NO_PULSE_RUN_S))
    rhythm = live.rhythm()

    result = live.summary()
    decision = live.no_reading()

    assert rhythm.bpm is None
    assert result.bpm is None
    assert result.rmssd_ms is None
    assert decision is not None
    assert decision.code in TODAYS_CODES
