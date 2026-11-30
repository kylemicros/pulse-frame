import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.cross import phase_lock
from pulse_frame.signal.errors import SignalError
from tests.frames import SEED
from tests.signal.beat_synthetic import beat_cycles
from tests.signal.synthetic import FPS

LOCK_S = 60.0
SUBHARMONIC_HZ = 0.8
WANDER_HZ = 0.08
WANDER_DEPTH_HZ = 0.15
HARMONIC_PHASE = 0.5
REGION_PHASES = (0.0, 0.1, 0.2)
NOISE_SD = 0.3
DEFAULT_HALF_WIDTH_HZ = 0.12
WIDE_HALF_WIDTH_HZ = 0.24
WIDE_LOCK_FLOOR = 0.8
NARROW_LOCK_CEILING = 0.6
SHORT_SAMPLES = 100
BREATHING_BPM = 90.0
BREATHING_HZ = 0.2
BREATHING_SDNN_MS = 90.0
BREATHING_LEAD_MS = 3_000.0
TRACKER_HARMONIC_HALF_WIDTH_HZ = 0.6
TRACKER_HALF_RATE_HALF_WIDTH_HZ = 0.3
BREATHING_LOCK_FLOOR = 0.8
TRUE_RATE_LOCK_CEILING = 0.2
NEAR_NYQUIST_FS_HZ = 9.1
NEAR_NYQUIST_BPM = 120.0
NEAR_NYQUIST_SDNN_MS = 30.0


def wandering_doubled_pulses() -> NDArray[np.float64]:
    rng = np.random.default_rng(SEED + 71)
    seconds = np.arange(int(LOCK_S * FPS)) / FPS
    phase = 2.0 * np.pi * SUBHARMONIC_HZ * seconds + (
        WANDER_DEPTH_HZ / WANDER_HZ
    ) * np.sin(2.0 * np.pi * WANDER_HZ * seconds)
    return np.stack(
        [
            np.cos(phase + offset)
            + np.cos(2.0 * (phase + offset) + HARMONIC_PHASE)
            + NOISE_SD * rng.standard_normal(seconds.size)
            for offset in REGION_PHASES
        ]
    )


def test_the_default_harmonic_band_stays_point_one_two_hz_wide() -> None:
    pulses = wandering_doubled_pulses()
    rate_hz = 2.0 * SUBHARMONIC_HZ

    default = phase_lock(pulses, FPS, rate_hz)
    explicit = phase_lock(
        pulses, FPS, rate_hz, harmonic_half_width_hz=DEFAULT_HALF_WIDTH_HZ
    )

    assert default == explicit


def test_a_wider_harmonic_band_keeps_the_lock_of_a_wandering_doubled_pulse() -> None:
    pulses = wandering_doubled_pulses()
    rate_hz = 2.0 * SUBHARMONIC_HZ

    narrow = phase_lock(pulses, FPS, rate_hz)
    wide = phase_lock(pulses, FPS, rate_hz, harmonic_half_width_hz=WIDE_HALF_WIDTH_HZ)

    assert narrow <= NARROW_LOCK_CEILING
    assert wide >= WIDE_LOCK_FLOOR


def test_too_short_a_pulse_raises_instead_of_reading_as_no_lock() -> None:
    pulses = wandering_doubled_pulses()[:, :SHORT_SAMPLES]

    with pytest.raises(SignalError) as caught:
        phase_lock(pulses, FPS, 2.0 * SUBHARMONIC_HZ)

    assert caught.value.code == "NOT_ENOUGH_SAMPLES"


def test_no_regions_raise_instead_of_reading_as_no_lock() -> None:
    pulses = np.empty((0, int(LOCK_S * FPS)))

    with pytest.raises(SignalError) as caught:
        phase_lock(pulses, FPS, 2.0 * SUBHARMONIC_HZ)

    assert caught.value.code == "BAD_VALUES"


def breathing_pulses(
    fs_hz: float = FPS,
    bpm: float = BREATHING_BPM,
    sdnn_ms: float = BREATHING_SDNN_MS,
) -> NDArray[np.float64]:
    rng = np.random.default_rng(SEED + 73)
    times_ms = np.arange(int(LOCK_S * fs_hz)) / fs_hz * 1000.0
    period_ms = 60_000.0 / bpm
    swing_ms = sdnn_ms * np.sqrt(2.0)
    beats = [-BREATHING_LEAD_MS]
    while beats[-1] < times_ms[-1] + BREATHING_LEAD_MS:
        breath = np.sin(2.0 * np.pi * BREATHING_HZ * beats[-1] / 1000.0)
        beats.append(beats[-1] + period_ms + swing_ms * breath)
    phase = 2.0 * np.pi * beat_cycles(times_ms, np.array(beats))
    return np.stack(
        [
            np.cos(phase + offset)
            + np.cos(2.0 * (phase + offset) + HARMONIC_PHASE)
            + NOISE_SD * rng.standard_normal(times_ms.size)
            for offset in REGION_PHASES
        ]
    )


def tracker_lock(pulses: NDArray[np.float64], fs_hz: float, rate_hz: float) -> float:
    return phase_lock(
        pulses,
        fs_hz,
        rate_hz,
        harmonic_half_width_hz=TRACKER_HARMONIC_HALF_WIDTH_HZ,
        half_rate_half_width_hz=TRACKER_HALF_RATE_HALF_WIDTH_HZ,
    )


def test_the_default_half_rate_band_stays_point_one_two_hz_wide() -> None:
    pulses = wandering_doubled_pulses()
    rate_hz = 2.0 * SUBHARMONIC_HZ

    default = phase_lock(pulses, FPS, rate_hz)
    explicit = phase_lock(
        pulses, FPS, rate_hz, half_rate_half_width_hz=DEFAULT_HALF_WIDTH_HZ
    )

    assert default == explicit


def test_wide_bands_keep_a_breathing_modulated_doubled_pulse_locked() -> None:
    pulses = breathing_pulses()
    true_hz = BREATHING_BPM / 60.0

    doubled = tracker_lock(pulses, FPS, 2.0 * true_hz)
    true_rate = tracker_lock(pulses, FPS, true_hz)

    assert doubled >= BREATHING_LOCK_FLOOR
    assert true_rate <= TRUE_RATE_LOCK_CEILING


def test_a_harmonic_band_past_half_the_sample_rate_is_clamped_and_still_locks() -> None:
    pulses = breathing_pulses(
        NEAR_NYQUIST_FS_HZ, NEAR_NYQUIST_BPM, NEAR_NYQUIST_SDNN_MS
    )
    true_hz = NEAR_NYQUIST_BPM / 60.0

    doubled = tracker_lock(pulses, NEAR_NYQUIST_FS_HZ, 2.0 * true_hz)
    true_rate = tracker_lock(pulses, NEAR_NYQUIST_FS_HZ, true_hz)

    assert 2.0 * true_hz + TRACKER_HARMONIC_HALF_WIDTH_HZ > NEAR_NYQUIST_FS_HZ / 2.0
    assert doubled >= BREATHING_LOCK_FLOOR
    assert true_rate <= TRUE_RATE_LOCK_CEILING
