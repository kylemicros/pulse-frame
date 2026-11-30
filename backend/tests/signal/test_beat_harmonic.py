import numpy as np
import pytest

from pulse_frame.signal.beats import SNR_FLOOR_DB
from pulse_frame.signal.hrv import segment_beats
from pulse_frame.signal.summary import summarise
from tests.frames import SEED
from tests.signal.beat_scoring import face_windows
from tests.signal.face_synthetic import Face, harmonic_face, realistic_face
from tests.signal.hrv_tracking import accepted, tracked
from tests.signal.synthetic import (
    FPS,
    RED_HARMONIC_RATIOS,
    Recording,
    red_noise_recording,
)

STRONG_RATIOS = (0.8, 1.0, 1.2, 1.4, 1.6, 2.0)
HARMONIC_RATES_BPM = (50.0, 60.0, 70.0, 80.0, 90.0)
HARMONIC_SEEDS = (0, 1, 2)
HARMONIC_FACE_SNR_DB = 15.0
HARMONIC_FACE_S = 90.0
HARMONIC_SEED = SEED + 61_000
NOISY_RATIOS = (0.8, 1.0, 1.2)
NOISY_SNRS_DB = (6.0, 10.0)
NOISY_BPM = 90.0
NOISY_SDNN_MS = 90.0
NOISY_FACE_S = 120.0
NOISY_SEEDS = tuple(range(8))
NOISY_SEED = SEED + 85_000
HALF_PERIOD_SHARES = (0.4, 0.6)
TRUE_PERIOD_SHARES = (0.8, 1.2)
DOUBLED_BPM_SHARE = 1.5
WINDOW_FACE_RATES_BPM = (50.0, 60.0)
WINDOW_FACE_RATIO = 1.0
WINDOW_S = 20.5
WINDOW_COUNT = 4
LEAD_S = 2.0
WINDOW_FACE_S = LEAD_S + WINDOW_S * WINDOW_COUNT + 1.0
LADDER_FACE_SNR_DB = 5.0
LADDER_SEED = SEED + 63_000
MILD_RATIO = 0.3
MILD_SEED = SEED + 65_000
RED_DEPTH = 0.015
RED_SEED = SEED + 67_000
MIN_BEATS = 3
LOCK_SPAN_MS = 60_000.0
GUARD_FACE_S = 90.0
GUARD_SEEDS = (0, 1)
GUARD_RATES_BPM = (60.0, 70.0, 80.0, 90.0, 100.0, 110.0)
MIN_CLEARING_CHECKS = 50
REJECTED_SHARE_CEILING = 0.02


def period_ms(bpm: float) -> float:
    return 60_000.0 / bpm


def strong_face(bpm: float, ratio: float, seed: int) -> Face:
    return harmonic_face(
        bpm, ratio, HARMONIC_FACE_SNR_DB, HARMONIC_SEED + seed, HARMONIC_FACE_S
    )


def assert_never_doubled(face: Face, bpm: float) -> None:
    low, high = HALF_PERIOD_SHARES
    true_low, _ = TRUE_PERIOD_SHARES
    tracker = tracked(face.recording)
    kept = accepted(tracker.intervals())
    newest_ms = float(face.recording.timestamps_ms[-1])
    summary = summarise(tracker.intervals(), newest_ms, tracker.window_checks())
    reading = tracker.reading()

    halves = [
        i for i in kept if low * period_ms(bpm) <= i.ibi_ms <= high * period_ms(bpm)
    ]
    assert halves == []
    assert summary.bpm is None or summary.bpm < DOUBLED_BPM_SHARE * bpm
    if reading.rmssd_ms is not None:
        ibis = np.array([i.ibi_ms for i in kept])
        assert float(np.median(ibis)) >= true_low * period_ms(bpm)


@pytest.mark.parametrize("bpm", HARMONIC_RATES_BPM)
@pytest.mark.parametrize("ratio", STRONG_RATIOS)
def test_a_strong_harmonic_face_never_gives_beats_or_readings_at_double_the_rate(
    ratio: float, bpm: float
) -> None:
    for seed in HARMONIC_SEEDS:
        assert_never_doubled(strong_face(bpm, ratio, seed), bpm)


@pytest.mark.parametrize("snr_db", NOISY_SNRS_DB)
@pytest.mark.parametrize("ratio", NOISY_RATIOS)
def test_a_noisy_wide_variability_harmonic_face_never_releases_doubled_beats(
    ratio: float, snr_db: float
) -> None:
    for seed in NOISY_SEEDS:
        face = harmonic_face(
            NOISY_BPM,
            ratio,
            snr_db,
            NOISY_SEED + seed,
            NOISY_FACE_S,
            sdnn_ms=NOISY_SDNN_MS,
        )
        assert_never_doubled(face, NOISY_BPM)


@pytest.mark.parametrize("bpm", WINDOW_FACE_RATES_BPM)
def test_a_window_of_a_strong_harmonic_face_gives_no_beat_train_at_half_the_period(
    bpm: float,
) -> None:
    low, high = HALF_PERIOD_SHARES
    for seed in HARMONIC_SEEDS:
        face = harmonic_face(
            bpm,
            WINDOW_FACE_RATIO,
            HARMONIC_FACE_SNR_DB,
            HARMONIC_SEED + seed,
            WINDOW_FACE_S,
        )
        for window in face_windows(face.recording, WINDOW_S, WINDOW_COUNT, LEAD_S):
            segments = segment_beats(window.times_ms, window.colours, FPS)

            for segment in segments:
                if segment.beats_ms.size >= MIN_BEATS:
                    median_ms = float(np.median(np.diff(segment.beats_ms)))
                    assert not (
                        low * period_ms(bpm) <= median_ms <= high * period_ms(bpm)
                    )


def ladder_recordings(seed: int) -> list[tuple[Recording, float]]:
    return [
        (
            realistic_face(
                bpm,
                LADDER_FACE_SNR_DB,
                LADDER_SEED + 100 * seed + index,
                GUARD_FACE_S,
            ).recording,
            bpm,
        )
        for index, bpm in enumerate(GUARD_RATES_BPM)
    ]


def mild_recordings(seed: int) -> list[tuple[Recording, float]]:
    return [
        (
            harmonic_face(
                bpm,
                MILD_RATIO,
                HARMONIC_FACE_SNR_DB,
                MILD_SEED + seed,
                GUARD_FACE_S,
            ).recording,
            bpm,
        )
        for bpm in HARMONIC_RATES_BPM
    ]


def red_recordings(seed: int) -> list[tuple[Recording, float]]:
    return [
        (
            red_noise_recording(
                bpm,
                RED_SEED + 10_000 * seed + 1_000 * index + int(bpm),
                depth=RED_DEPTH,
                harmonic_ratio=ratio,
                duration_s=GUARD_FACE_S,
            ),
            bpm,
        )
        for index, ratio in enumerate(RED_HARMONIC_RATIOS)
        for bpm in GUARD_RATES_BPM
    ]


TRUE_RATE_GROUPS = {
    "ladder": ladder_recordings,
    "mild_harmonic": mild_recordings,
    "red_noise": red_recordings,
}


@pytest.mark.parametrize("seed", GUARD_SEEDS)
@pytest.mark.parametrize("group", list(TRUE_RATE_GROUPS))
def test_true_rate_windows_after_a_minute_are_almost_never_blocked_as_doubled(
    group: str, seed: int
) -> None:
    clearing = []
    for recording, _ in TRUE_RATE_GROUPS[group](seed):
        from_ms = float(recording.timestamps_ms[0]) + LOCK_SPAN_MS
        clearing.extend(
            check
            for check in tracked(recording).window_checks()
            if check.t_ms >= from_ms and check.snr_db >= SNR_FLOOR_DB
        )

    blocked = sum(1 for check in clearing if check.doubled)
    assert len(clearing) >= MIN_CLEARING_CHECKS
    assert blocked / len(clearing) <= REJECTED_SHARE_CEILING
