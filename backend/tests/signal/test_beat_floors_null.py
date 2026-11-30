from dataclasses import dataclass

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import SNR_FLOOR_DB
from pulse_frame.signal.hrv import READING_FLOOR_DB, segment_beats
from tests.frames import SEED
from tests.signal.beat_reference import TODAYS_READING_FLOOR_DB, TODAYS_SNR_FLOOR_DB
from tests.signal.beat_scoring import colours_of, todays_recording_snr_db
from tests.signal.face_synthetic import realistic_face
from tests.signal.synthetic import FPS, Recording, red_noise_recording

NULL_WINDOWS = 300
NULL_FACE_SEED = SEED + 35_000
NULL_RED_SEED = SEED + 37_000
NULL_FACE_BPM = 72.0
NULL_FACE_SNR_DB = 0.0
WINDOW_S = 20.5
NULL_PERCENTILE = 99.0
PULSED_FACE_SNR_DB = 5.0
PULSED_RATES_BPM = (52.0, 60.0, 66.0, 72.0, 78.0, 84.0, 92.0, 100.0)
PULSED_SEEDS = (0, 1, 2)
PULSED_SEED = SEED + 39_000
PULSED_CLEAR_SHARE = 0.9
SAME_DB = 1e-9
HELD_BEAT_FLOOR_DB = 0.0
HELD_READING_FLOOR_DB = 3.0


@dataclass(frozen=True)
class Null:
    built_db: NDArray[np.float64]
    today_db: NDArray[np.float64]


def built_snr_db(recording: Recording) -> float:
    segments = segment_beats(recording.timestamps_ms, colours_of(recording), FPS)
    assert len(segments) == 1
    return segments[0].snr_db


def no_pulse_recordings() -> list[Recording]:
    faces = [
        realistic_face(
            NULL_FACE_BPM,
            NULL_FACE_SNR_DB,
            NULL_FACE_SEED + index,
            WINDOW_S,
            pulseless_regions=(0, 1, 2),
        ).recording
        for index in range(NULL_WINDOWS)
    ]
    red = [
        red_noise_recording(None, NULL_RED_SEED + index, duration_s=WINDOW_S)
        for index in range(NULL_WINDOWS)
    ]
    return faces + red


@pytest.fixture(scope="module")
def null() -> Null:
    recordings = no_pulse_recordings()
    return Null(
        built_db=np.array([built_snr_db(r) for r in recordings]),
        today_db=np.array([todays_recording_snr_db(r) for r in recordings]),
    )


def test_the_window_snr_stays_todays_on_every_no_pulse_window(null: Null) -> None:
    for built_db, today_db in zip(null.built_db, null.today_db, strict=True):
        assert built_db == pytest.approx(today_db, rel=SAME_DB, abs=SAME_DB)


def test_the_floors_stay_at_zero_and_three_db() -> None:
    assert SNR_FLOOR_DB == HELD_BEAT_FLOOR_DB
    assert READING_FLOOR_DB == HELD_READING_FLOOR_DB


def test_no_pulse_windows_clear_the_beat_floor_no_more_often_than_today(
    null: Null,
) -> None:
    built_share = float(np.mean(null.built_db >= SNR_FLOOR_DB))
    today_share = float(np.mean(null.today_db >= TODAYS_SNR_FLOOR_DB))

    assert built_share <= today_share


def test_no_pulse_windows_clear_the_reading_floor_no_more_often_than_today(
    null: Null,
) -> None:
    built_share = float(np.mean(null.built_db >= READING_FLOOR_DB))
    today_share = float(np.mean(null.today_db >= TODAYS_READING_FLOOR_DB))

    assert built_share <= today_share


def test_both_floors_sit_at_or_above_the_no_pulse_p99(null: Null) -> None:
    p99_db = float(np.percentile(null.built_db, NULL_PERCENTILE))

    assert p99_db <= SNR_FLOOR_DB < READING_FLOOR_DB


def test_most_five_db_face_windows_still_clear_the_beat_floor() -> None:
    estimates = [
        built_snr_db(
            realistic_face(
                bpm,
                PULSED_FACE_SNR_DB,
                PULSED_SEED + 100 * seed + index,
                WINDOW_S,
            ).recording
        )
        for seed in PULSED_SEEDS
        for index, bpm in enumerate(PULSED_RATES_BPM)
    ]

    assert float(np.mean(np.array(estimates) >= SNR_FLOOR_DB)) >= PULSED_CLEAR_SHARE
