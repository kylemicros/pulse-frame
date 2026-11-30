import numpy as np
import pytest

from pulse_frame.signal.beats import SNR_FLOOR_DB, cross_region_snr_db
from pulse_frame.signal.hrv import region_pulses, segment_beats
from tests.frames import SEED
from tests.signal.beat_reference import todays_window_snr_db
from tests.signal.beat_scoring import colours_of, todays_recording_snr_db
from tests.signal.beat_synthetic import swaying_pulses
from tests.signal.face_synthetic import realistic_face
from tests.signal.synthetic import FPS, Recording, harmonic_wave, wave_recording

SWAY_SHARE = 0.45
SWAY_GAIN = 2.0
SWAY_RATES_BPM = (60.0, 72.0, 90.0, 110.0)
PULSE_WINDOW_S = 20.0
PULSE_SNR_DB = 10.0
SEGMENT_S = 20.5
SEGMENT_RATES_BPM = (72.0, 90.0, 100.0)
SEGMENT_SWAY_PHASES = (0.0, 2.1, 4.2)
UNEQUAL_WEIGHTS = np.array([0.7, 0.2, 0.1])
SAME_DB = 1e-9
WRONG_RATE_BPM = (55.0, 60.0, 70.0, 90.0, 110.0)
DOUBLED = 2.0
HALVED = 0.5
WRONG_RATE_FACE_SNR_DB = 15.0
WRONG_RATE_SEEDS = (0, 1, 2, 3, 4)
WRONG_RATE_SEED = SEED + 33_000


def same_db(today_db: float) -> object:
    return pytest.approx(today_db, rel=SAME_DB, abs=SAME_DB)


@pytest.mark.parametrize("bpm", SWAY_RATES_BPM)
def test_the_window_snr_stays_todays_with_or_without_a_sway_under_the_beat_band(
    bpm: float,
) -> None:
    rate_hz = bpm / 60.0
    _, clean, sway = swaying_pulses(
        np.random.default_rng(SEED + 7),
        bpm,
        PULSE_WINDOW_S,
        PULSE_SNR_DB,
        SWAY_SHARE,
        SWAY_GAIN,
    )

    for regions in (clean, clean + sway):
        assert cross_region_snr_db(regions, rate_hz, FPS) == same_db(
            todays_window_snr_db(regions, rate_hz, FPS)
        )


def swaying_recording(bpm: float) -> Recording:
    rate_hz = bpm / 60.0
    return wave_recording(
        lambda seconds: harmonic_wave(2.0 * np.pi * rate_hz * seconds),
        SEED + 11,
        SEGMENT_S,
        local_waves_for=[
            lambda seconds, phase=phase: (
                SWAY_GAIN * np.sin(2.0 * np.pi * SWAY_SHARE * rate_hz * seconds + phase)
            )
            for phase in SEGMENT_SWAY_PHASES
        ],
    )


@pytest.mark.parametrize("bpm", SEGMENT_RATES_BPM)
def test_a_segment_under_a_sway_keeps_todays_window_snr(bpm: float) -> None:
    recording = swaying_recording(bpm)

    segments = segment_beats(recording.timestamps_ms, colours_of(recording), FPS)

    assert len(segments) == 1
    assert segments[0].snr_db == same_db(todays_recording_snr_db(recording))


@pytest.mark.parametrize("bpm", SEGMENT_RATES_BPM)
def test_region_weights_never_reach_the_window_snr(bpm: float) -> None:
    recording = swaying_recording(bpm)

    segments = segment_beats(
        recording.timestamps_ms, colours_of(recording), FPS, weights=UNEQUAL_WEIGHTS
    )

    assert len(segments) == 1
    assert segments[0].snr_db == same_db(todays_recording_snr_db(recording))


def wrong_rate_estimates(bpm: float, factor: float) -> list[tuple[float, float]]:
    estimates = []
    for seed in WRONG_RATE_SEEDS:
        face = realistic_face(
            bpm, WRONG_RATE_FACE_SNR_DB, WRONG_RATE_SEED + seed, SEGMENT_S
        )
        pulses = region_pulses(
            face.recording.timestamps_ms, colours_of(face.recording), FPS
        )
        assert pulses is not None
        rate_hz = factor * bpm / 60.0
        estimates.append(
            (
                cross_region_snr_db(pulses[1], rate_hz, FPS),
                todays_window_snr_db(pulses[1], rate_hz, FPS),
            )
        )
    return estimates


@pytest.mark.parametrize("bpm", WRONG_RATE_BPM)
def test_a_doubled_rate_guess_never_clears_the_beat_floor(bpm: float) -> None:
    estimates = wrong_rate_estimates(bpm, DOUBLED)

    for built, today in estimates:
        assert built == same_db(today)
        assert built < SNR_FLOOR_DB


@pytest.mark.parametrize("bpm", WRONG_RATE_BPM)
def test_a_halved_rate_guess_reads_exactly_masters_window_snr(bpm: float) -> None:
    estimates = wrong_rate_estimates(bpm, HALVED)

    for built, today in estimates:
        assert built == same_db(today)
