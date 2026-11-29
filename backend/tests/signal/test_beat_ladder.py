from dataclasses import dataclass

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import (
    cross_region_snr_db,
    rate_guided_beats,
    region_snrs_db,
    region_weights,
    timing_pulse,
)
from pulse_frame.signal.hrv import agreeing_mask, beat_rate_hz, region_pulses
from tests.frames import SEED
from tests.signal.beat_reference import (
    todays_beats,
    todays_timing_pulse,
    todays_window_snr_db,
)
from tests.signal.beat_scoring import (
    Timing,
    Window,
    beat_timing,
    face_windows,
    jitter_ms,
    median_window_jitter_ms,
    oracle_cycle_snr_db,
    recall,
)
from tests.signal.face_synthetic import Face, realistic_face
from tests.signal.synthetic import FPS

LADDER_RATES_BPM = tuple(float(bpm) for bpm in range(60, 111, 5))
LADDER_SEEDS = (0, 1, 2)
LADDER_FACE_SNR_DB = -3.0
LADDER_SEED = SEED + 29_000
WINDOW_S = 20.5
WINDOW_COUNT = 4
LEAD_S = 2.0
FACE_S = LEAD_S + WINDOW_S * WINDOW_COUNT + 1.0
MIN_ORACLE_GAIN_DB = 2.0
MIN_MEDIAN_JITTER_DROP = 0.03
SAME_DB = 1e-9
SLOW_BPM = 60.0
SLOW_SDNN_MS = 93.0
SLOW_SEEDS = (0, 1, 2, 3)
SLOW_FACE_SNR_DB = 0.0
SLOW_SEED = SEED + 31_000


@dataclass(frozen=True)
class Method:
    oracle_db: list[float]
    timings: list[Timing]
    window_db: list[float]


@dataclass(frozen=True)
class Comparison:
    today: Method
    built: Method

    def oracle_gains_db(self) -> NDArray[np.float64]:
        return np.array(self.built.oracle_db) - np.array(self.today.oracle_db)


def window_regions(window: Window) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    pulses = region_pulses(window.times_ms, window.colours, FPS)
    assert pulses is not None
    return pulses


def score_face(face: Face, bpm: float, comparison: Comparison) -> None:
    windows = list(face_windows(face.recording, WINDOW_S, WINDOW_COUNT, LEAD_S))
    _, earlier_regions = window_regions(windows[0])
    earlier_rate = beat_rate_hz(earlier_regions, FPS)
    earlier_snrs = region_snrs_db(earlier_regions, earlier_rate, FPS)
    for window in windows[1:]:
        grid, regions = window_regions(window)
        kept = agreeing_mask(regions, beat_rate_hz(regions, FPS), FPS)
        agreeing = regions[kept]
        rate_hz = beat_rate_hz(agreeing, FPS)
        weights = region_weights(earlier_snrs[kept])
        built_pulse = timing_pulse(agreeing, weights, rate_hz, FPS)
        today_pulse = todays_timing_pulse(agreeing)
        for method, pulse, beats, window_db in (
            (
                comparison.today,
                today_pulse,
                todays_beats(grid, today_pulse, rate_hz, FPS),
                todays_window_snr_db(agreeing, rate_hz, FPS),
            ),
            (
                comparison.built,
                built_pulse,
                rate_guided_beats(grid, built_pulse, rate_hz, FPS),
                cross_region_snr_db(agreeing, rate_hz, FPS),
            ),
        ):
            method.window_db.append(window_db)
            method.oracle_db.append(oracle_cycle_snr_db(grid, pulse, face.beats_ms))
            method.timings.append(beat_timing(beats, grid, face.beats_ms, bpm))
        earlier_snrs = region_snrs_db(regions, beat_rate_hz(regions, FPS), FPS)


def compare(faces: list[tuple[Face, float]]) -> Comparison:
    comparison = Comparison(today=Method([], [], []), built=Method([], [], []))
    for face, bpm in faces:
        score_face(face, bpm, comparison)
    return comparison


@pytest.fixture(scope="module")
def ladder() -> Comparison:
    return compare(
        [
            (
                realistic_face(
                    bpm,
                    LADDER_FACE_SNR_DB,
                    LADDER_SEED + 100 * seed + index,
                    FACE_S,
                ),
                bpm,
            )
            for seed in LADDER_SEEDS
            for index, bpm in enumerate(LADDER_RATES_BPM)
        ]
    )


@pytest.fixture(scope="module")
def slow_faces() -> Comparison:
    return compare(
        [
            (
                realistic_face(
                    SLOW_BPM,
                    SLOW_FACE_SNR_DB,
                    SLOW_SEED + seed,
                    FACE_S,
                    sdnn_ms=SLOW_SDNN_MS,
                ),
                SLOW_BPM,
            )
            for seed in SLOW_SEEDS
        ]
    )


def test_the_timing_pulse_gains_at_least_two_db_of_oracle_cycle_snr_on_the_ladder(
    ladder: Comparison,
) -> None:
    assert float(ladder.oracle_gains_db().mean()) >= MIN_ORACLE_GAIN_DB


def test_median_beat_time_jitter_falls_at_least_three_percent_on_the_ladder(
    ladder: Comparison,
) -> None:
    today_ms = median_window_jitter_ms(ladder.today.timings)
    built_ms = median_window_jitter_ms(ladder.built.timings)

    assert built_ms <= (1.0 - MIN_MEDIAN_JITTER_DROP) * today_ms


def test_pooled_beat_time_jitter_is_never_higher_than_today_on_the_ladder(
    ladder: Comparison,
) -> None:
    assert jitter_ms(ladder.built.timings) <= jitter_ms(ladder.today.timings)


def test_the_window_snr_stays_todays_on_every_ladder_window(
    ladder: Comparison,
) -> None:
    for built_db, today_db in zip(
        ladder.built.window_db, ladder.today.window_db, strict=True
    ):
        assert built_db == pytest.approx(today_db, rel=SAME_DB, abs=SAME_DB)


def test_beat_recall_rises_or_holds_on_the_ladder(ladder: Comparison) -> None:
    assert recall(ladder.built.timings) >= recall(ladder.today.timings)


def test_the_beat_band_keeps_the_fundamental_of_a_sixty_bpm_face_with_wide_variability(
    slow_faces: Comparison,
) -> None:
    assert float(slow_faces.oracle_gains_db().mean()) > 0.0
    assert recall(slow_faces.built.timings) >= recall(slow_faces.today.timings)
