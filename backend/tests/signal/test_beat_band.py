import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import beat_band, timing_pulse
from tests.frames import SEED
from tests.signal.beat_reference import zero_phase_band
from tests.signal.beat_synthetic import swaying_pulses
from tests.signal.synthetic import FPS, sine_amplitude

TONE_S = 60.0
SETTLE_S = 15.0
BAND_RATES_BPM = (42.0, 60.0, 72.0, 90.0, 110.0, 150.0, 180.0)
LOWER_EDGE_SHARE = 0.7
EDGE_AMPLITUDE = 0.5
EDGE_TOLERANCE = 0.05
RATE_FLOOR = 0.98
NEAR_RATE_SHARE = 0.9
NEAR_RATE_FLOOR = 0.95
FAR_UNDER_SHARE = 0.35
FAR_UNDER_CEILING = 0.05
REGION_BAND_HZ = (0.5, 4.5)
REGION_BAND_ORDER = 4
UPPER_TONES_HZ = (4.0, 4.5)
UPPER_TOLERANCE = 0.01
SWAY_SHARE = 0.45
SWAY_GAIN = 2.0
SWAY_RATES_BPM = (60.0, 72.0, 90.0, 110.0)
SWAY_LEFT_SHARE = 0.1
PULSE_KEPT_SHARE = 0.9
PULSE_WINDOW_S = 20.0
PULSE_SNR_DB = 10.0
PULSE_SETTLE_S = 2.0
EQUAL_WEIGHTS = np.full(3, 1.0 / 3.0)


def tone_seconds() -> NDArray[np.float64]:
    return np.arange(int(TONE_S * FPS)) / FPS


def settled_gain(passed: NDArray[np.float64], tone_hz: float) -> float:
    seconds = tone_seconds()
    settled = (seconds >= SETTLE_S) & (seconds <= TONE_S - SETTLE_S)
    return sine_amplitude(seconds[settled], passed[settled], tone_hz)


def tone(tone_hz: float) -> NDArray[np.float64]:
    return np.sin(2.0 * np.pi * tone_hz * tone_seconds())


def region_band(values: NDArray[np.float64]) -> NDArray[np.float64]:
    return zero_phase_band(values, FPS, *REGION_BAND_HZ, REGION_BAND_ORDER)


def tone_gain(rate_hz: float, tone_hz: float) -> float:
    return settled_gain(beat_band(tone(tone_hz), rate_hz, FPS), tone_hz)


@pytest.mark.parametrize("bpm", BAND_RATES_BPM)
def test_the_beat_band_lower_edge_sits_at_seven_tenths_of_the_rate(bpm: float) -> None:
    rate_hz = bpm / 60.0

    gain = tone_gain(rate_hz, LOWER_EDGE_SHARE * rate_hz)

    assert gain == pytest.approx(EDGE_AMPLITUDE, abs=EDGE_TOLERANCE)


@pytest.mark.parametrize("bpm", BAND_RATES_BPM)
def test_the_beat_band_passes_the_rate_and_just_under_it(bpm: float) -> None:
    rate_hz = bpm / 60.0

    assert tone_gain(rate_hz, rate_hz) >= RATE_FLOOR
    assert tone_gain(rate_hz, NEAR_RATE_SHARE * rate_hz) >= NEAR_RATE_FLOOR


@pytest.mark.parametrize("bpm", BAND_RATES_BPM)
def test_the_beat_band_cuts_far_under_the_rate(bpm: float) -> None:
    rate_hz = bpm / 60.0

    assert tone_gain(rate_hz, FAR_UNDER_SHARE * rate_hz) <= FAR_UNDER_CEILING


@pytest.mark.parametrize("tone_hz", UPPER_TONES_HZ)
@pytest.mark.parametrize("bpm", BAND_RATES_BPM)
def test_the_timing_pulse_keeps_the_region_bands_upper_edge(
    bpm: float, tone_hz: float
) -> None:
    master_gain = settled_gain(region_band(tone(tone_hz)), tone_hz)

    combined = beat_band(region_band(tone(tone_hz)), bpm / 60.0, FPS)

    assert settled_gain(combined, tone_hz) == pytest.approx(
        master_gain, abs=UPPER_TOLERANCE
    )


@pytest.mark.parametrize("bpm", SWAY_RATES_BPM)
def test_the_timing_pulse_drops_a_sway_under_the_band_and_keeps_the_pulse(
    bpm: float,
) -> None:
    rate_hz = bpm / 60.0
    sway_hz = SWAY_SHARE * rate_hz
    seconds, clean, sway = swaying_pulses(
        np.random.default_rng(SEED + 7),
        bpm,
        PULSE_WINDOW_S,
        PULSE_SNR_DB,
        SWAY_SHARE,
        SWAY_GAIN,
    )
    settled = (seconds >= PULSE_SETTLE_S) & (seconds <= PULSE_WINDOW_S - PULSE_SETTLE_S)
    sway_in = sine_amplitude(seconds[settled], (EQUAL_WEIGHTS @ sway)[settled], sway_hz)
    pulse_in = sine_amplitude(
        seconds[settled], (EQUAL_WEIGHTS @ clean)[settled], rate_hz
    )

    passed = timing_pulse(clean + sway, EQUAL_WEIGHTS, rate_hz, FPS)

    assert sine_amplitude(seconds[settled], passed[settled], sway_hz) <= (
        SWAY_LEFT_SHARE * sway_in
    )
    assert sine_amplitude(seconds[settled], passed[settled], rate_hz) >= (
        PULSE_KEPT_SHARE * pulse_in
    )
