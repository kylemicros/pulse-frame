import math
from dataclasses import replace

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.signal import hilbert

from pulse_frame.signal.cross import phase_lock
from pulse_frame.signal.errors import SignalError
from pulse_frame.signal.filters import bandpass
from pulse_frame.signal.rhythm import MinuteLook, echo_ratio, passes_minute_look

REPORTED_BPM = 72.0
CLEAN_LOOK = MinuteLook(
    rate_bpm=REPORTED_BPM,
    subharmonic_ratio=0.05,
    phase_lock=0.1,
    moving=False,
    echo=0.2,
)
FS_HZ = 30.0
MINUTE_S = 60.0
PULSE_BPM = 66.0
ECHO_RATIO = 1.6
ECHO_PHASE = 0.8
NOISE_SD = 0.3
REGION_OFFSETS = (0.0, 0.15, 0.3)
LOCK_SEED = 20261130
LOCKED = 0.9
LOCK_LIMIT = 0.3
SHORTEST_SAMPLES = 121
ECHO_PULSE_BPM = 72.0
HALF_RATE_PHASE = 0.4
ECHO_TOLERANCE = 0.05
EDGE_MEASURED_BPM = 134.0
SHORT_SPAN_S = 20.0
SHORT_ECHO_RATIO = 0.5
SHORT_OFF_PEAK_BPM = 4.2
SHORT_ECHO_TOLERANCE = 0.1
LOCK_HALF_WIDTH_HZ = 0.12
WIDER_HALF_WIDTH_HZ = 0.2
LOCK_ORDER = 2
LOCK_EDGE_SAMPLES = 60
BANDS_MATTER = 1e-3
NAN_ROW_MASK = np.array([[False], [True], [False]])


def region_pulses(echo_only: bool = False) -> NDArray[np.float64]:
    rng = np.random.default_rng(LOCK_SEED)
    seconds = np.arange(int(MINUTE_S * FS_HZ)) / FS_HZ
    angle = 2.0 * np.pi * PULSE_BPM / 60.0 * seconds
    regions = []
    for offset in REGION_OFFSETS:
        fundamental = 0.0 if echo_only else np.sin(angle + offset)
        echo = ECHO_RATIO * np.sin(2.0 * (angle + offset) + ECHO_PHASE)
        noise = NOISE_SD * rng.standard_normal(seconds.size)
        pulse = fundamental + echo + noise
        regions.append((pulse - pulse.mean()) / pulse.std())
    return np.stack(regions)


@pytest.mark.parametrize(
    ("change", "passes"),
    [
        pytest.param({}, True, id="clean"),
        pytest.param({"phase_lock": 0.299}, True, id="lock_0.299"),
        pytest.param({"phase_lock": 0.300}, False, id="lock_0.300"),
        pytest.param({"subharmonic_ratio": 0.0999}, True, id="ratio_0.0999"),
        pytest.param({"subharmonic_ratio": 0.10}, False, id="ratio_0.10"),
        pytest.param({"rate_bpm": REPORTED_BPM + 3.0}, True, id="rate_3_above"),
        pytest.param({"rate_bpm": REPORTED_BPM + 3.01}, False, id="rate_3.01_above"),
        pytest.param({"rate_bpm": REPORTED_BPM - 3.0}, True, id="rate_3_below"),
        pytest.param({"rate_bpm": REPORTED_BPM - 3.01}, False, id="rate_3.01_below"),
        pytest.param(
            {"rate_bpm": None, "subharmonic_ratio": None}, False, id="no_estimate"
        ),
        pytest.param({"moving": True}, False, id="moving_sample"),
        pytest.param({"echo": 0.599}, True, id="echo_0.599"),
        pytest.param({"echo": 0.600}, False, id="echo_0.600"),
    ],
)
def test_the_minute_look_fails_on_each_of_its_limits(
    change: dict[str, object], passes: bool
) -> None:
    look = replace(CLEAN_LOOK, **change)

    assert passes_minute_look(look, REPORTED_BPM) is passes


def filtered_pulses(
    echo_ratio_of_pulse: float, half_rate_ratio: float = 0.0
) -> NDArray[np.float64]:
    rng = np.random.default_rng(LOCK_SEED)
    seconds = np.arange(int(MINUTE_S * FS_HZ)) / FS_HZ
    regions = []
    for offset in REGION_OFFSETS:
        angle = 2.0 * np.pi * ECHO_PULSE_BPM / 60.0 * seconds + offset
        pulse = (
            np.sin(angle)
            + echo_ratio_of_pulse * np.sin(2.0 * angle + ECHO_PHASE)
            + half_rate_ratio * np.sin(angle / 2.0 + HALF_RATE_PHASE)
            + NOISE_SD * rng.standard_normal(seconds.size)
        )
        passed = bandpass(pulse, FS_HZ)
        regions.append((passed - passed.mean()) / passed.std())
    return np.stack(regions)


@pytest.mark.parametrize("ratio", [0.3, 0.5, 1.0])
def test_the_echo_of_a_pulse_read_at_its_rate_is_its_harmonic_ratio(
    ratio: float,
) -> None:
    measured = echo_ratio(filtered_pulses(ratio), FS_HZ, ECHO_PULSE_BPM)

    assert abs(measured - ratio) <= ECHO_TOLERANCE, measured


@pytest.mark.parametrize("half_rate_ratio", [1.5, 2.0])
def test_the_echo_of_a_reading_at_half_the_rate_is_one_over_the_half_part(
    half_rate_ratio: float,
) -> None:
    pulses = filtered_pulses(0.0, half_rate_ratio)

    measured = echo_ratio(pulses, FS_HZ, ECHO_PULSE_BPM / 2.0)

    assert abs(measured - 1.0 / half_rate_ratio) <= ECHO_TOLERANCE, measured


def tone_pulses(
    bpm: float, ratio: float, span_s: float = MINUTE_S
) -> NDArray[np.float64]:
    rng = np.random.default_rng(LOCK_SEED)
    seconds = np.arange(int(span_s * FS_HZ)) / FS_HZ
    regions = []
    for offset in REGION_OFFSETS:
        angle = 2.0 * np.pi * bpm / 60.0 * seconds + offset
        pulse = (
            np.sin(angle)
            + ratio * np.sin(2.0 * angle + ECHO_PHASE)
            + NOISE_SD * rng.standard_normal(seconds.size)
        )
        regions.append((pulse - pulse.mean()) / pulse.std())
    return np.stack(regions)


def test_the_echo_is_still_measured_just_below_the_top_of_the_band() -> None:
    measured = echo_ratio(tone_pulses(EDGE_MEASURED_BPM, 0.5), FS_HZ, EDGE_MEASURED_BPM)

    assert 0.0 < measured < math.inf, measured


def test_on_a_short_input_the_echo_window_widens_to_the_main_lobe() -> None:
    pulses = tone_pulses(ECHO_PULSE_BPM, SHORT_ECHO_RATIO, SHORT_SPAN_S)

    measured = echo_ratio(pulses, FS_HZ, ECHO_PULSE_BPM + SHORT_OFF_PEAK_BPM)

    assert abs(measured - SHORT_ECHO_RATIO) <= SHORT_ECHO_TOLERANCE, measured


@pytest.mark.parametrize("reported_bpm", [135.0, 140.0])
def test_the_echo_is_zero_when_twice_the_rate_leaves_the_band(
    reported_bpm: float,
) -> None:
    assert echo_ratio(tone_pulses(reported_bpm, 0.5), FS_HZ, reported_bpm) == 0.0


def test_a_fundamental_with_no_shared_power_gives_an_infinite_echo_and_withholds() -> (
    None
):
    pulses = tone_pulses(ECHO_PULSE_BPM, 0.5)
    pulses[1] = -pulses[0]
    pulses[2] = np.zeros(pulses.shape[1])

    measured = echo_ratio(pulses, FS_HZ, ECHO_PULSE_BPM)

    assert measured == math.inf
    assert not passes_minute_look(replace(CLEAN_LOOK, echo=measured), REPORTED_BPM)


@pytest.mark.parametrize(
    ("pulses", "code"),
    [
        pytest.param(
            np.where(NAN_ROW_MASK, np.nan, filtered_pulses(0.3)), "BAD_VALUES", id="nan"
        ),
        pytest.param(filtered_pulses(0.3)[0], "BAD_VALUES", id="one_row"),
    ],
)
def test_the_echo_refuses_bad_input_with_its_coded_error(
    pulses: NDArray[np.float64], code: str
) -> None:
    with pytest.raises(SignalError) as caught:
        echo_ratio(pulses, FS_HZ, ECHO_PULSE_BPM)

    assert caught.value.code == code


def with_nan(pulses: NDArray[np.float64]) -> NDArray[np.float64]:
    broken = pulses.copy()
    broken[1, 400] = np.nan
    return broken


@pytest.mark.parametrize(
    ("pulses", "fs_hz", "reported_bpm", "code"),
    [
        pytest.param(
            with_nan(region_pulses()), FS_HZ, PULSE_BPM, "BAD_VALUES", id="nan"
        ),
        pytest.param(region_pulses()[0], FS_HZ, PULSE_BPM, "BAD_VALUES", id="one_row"),
        pytest.param(
            region_pulses()[:, : SHORTEST_SAMPLES - 1],
            FS_HZ,
            PULSE_BPM,
            "NOT_ENOUGH_SAMPLES",
            id="one_short_of_the_edges",
        ),
        pytest.param(region_pulses(), 0.0, PULSE_BPM, "BAD_SAMPLE_RATE", id="no_rate"),
        pytest.param(region_pulses(), FS_HZ, 0.0, "BAD_BAND", id="zero_bpm"),
        pytest.param(region_pulses(), FS_HZ, math.nan, "BAD_BAND", id="nan_bpm"),
    ],
)
def test_the_phase_lock_refuses_bad_input_with_its_coded_error(
    pulses: NDArray[np.float64], fs_hz: float, reported_bpm: float, code: str
) -> None:
    with pytest.raises(SignalError) as caught:
        phase_lock(pulses, fs_hz, reported_bpm / 60.0)

    assert caught.value.code == code


def test_the_phase_lock_takes_the_shortest_input_that_survives_its_edges() -> None:
    row = region_pulses()[0, :SHORTEST_SAMPLES]
    identical = np.stack([row] * len(REGION_OFFSETS))

    lock = phase_lock(identical, FS_HZ, PULSE_BPM / 60.0)

    assert lock == pytest.approx(1.0, abs=1e-9)


def reference_lock(
    pulses: NDArray[np.float64], reported_bpm: float, half_width_hz: float
) -> float:
    per_region = []
    for pulse in pulses:
        phases = []
        for centre_hz in (reported_bpm / 120.0, reported_bpm / 60.0):
            narrow = bandpass(
                pulse,
                FS_HZ,
                centre_hz - half_width_hz,
                centre_hz + half_width_hz,
                order=LOCK_ORDER,
            )
            angle = np.angle(hilbert(narrow))
            phases.append(angle[LOCK_EDGE_SAMPLES:-LOCK_EDGE_SAMPLES])
        per_region.append(np.exp(1j * (phases[1] - 2.0 * phases[0])).mean())
    return float(np.abs(np.mean(per_region)))


@pytest.mark.parametrize("reported_bpm", [PULSE_BPM, 2.0 * PULSE_BPM])
def test_the_phase_lock_keeps_its_own_narrow_bands(reported_bpm: float) -> None:
    pulses = region_pulses()

    lock = phase_lock(pulses, FS_HZ, reported_bpm / 60.0)

    narrow = reference_lock(pulses, reported_bpm, LOCK_HALF_WIDTH_HZ)
    wider = reference_lock(pulses, reported_bpm, WIDER_HALF_WIDTH_HZ)
    assert lock == pytest.approx(narrow, abs=1e-12)
    assert abs(narrow - wider) > BANDS_MATTER


def test_a_pulse_read_at_double_its_rate_is_phase_locked_to_its_half_rate() -> None:
    lock = phase_lock(region_pulses(), FS_HZ, 2.0 * PULSE_BPM / 60.0)

    assert lock >= LOCKED, lock


@pytest.mark.parametrize(
    ("echo_only", "reported_bpm"),
    [
        pytest.param(False, PULSE_BPM, id="pulse_at_its_own_rate"),
        pytest.param(True, 2.0 * PULSE_BPM, id="lone_tone_at_its_own_rate"),
    ],
)
def test_a_reading_at_the_true_rate_shows_no_half_rate_phase_lock(
    echo_only: bool, reported_bpm: float
) -> None:
    lock = phase_lock(region_pulses(echo_only), FS_HZ, reported_bpm / 60.0)

    assert lock < LOCK_LIMIT, lock
