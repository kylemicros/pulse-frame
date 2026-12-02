from pulse_frame.platform.sandbox import apply_loopback_sandbox

GENERATOR_SANDBOX = apply_loopback_sandbox()

import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
from collections.abc import Callable, Generator, Iterable, Sequence  # noqa: E402
from dataclasses import dataclass, replace  # noqa: E402
from functools import partial  # noqa: E402
from itertools import islice, pairwise  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402
from unittest import mock  # noqa: E402

import numpy as np  # noqa: E402
from numpy.typing import NDArray  # noqa: E402
from scipy.ndimage import median_filter  # noqa: E402
from scipy.signal import butter, find_peaks, hilbert, zpk2sos  # noqa: E402

from pulse_frame.monitor import processor as processor_module  # noqa: E402
from pulse_frame.monitor.processor import FrameProcessor  # noqa: E402
from pulse_frame.signal.beats import (  # noqa: E402
    APEX_REACH_SHARE,
    BEAT_BAND_LOW_SHARE,
    BEAT_BAND_ORDER,
    BEAT_SPACING_SHARE,
    BREATHING_SIDEBAND_HZ,
    FLAG_GUARD_MS,
    FOOT_REACH_SHARE,
    GUIDE_FLOOR_HZ,
    GUIDE_HALF_WIDTH_HZ,
    HIGHEST_RATE_HZ,
    MAX_IBI_MS,
    MEDIAN_SPAN,
    MIN_IBI_MS,
    MIN_SNR_CYCLES,
    MIN_TEMPLATE_BEATS,
    MIN_TEMPLATE_CORRELATION,
    OFF_MEDIAN_SHARE,
    RATE_BAND_ORDER,
    REGION_WEIGHT_FLOOR,
    SNR_FLOOR_DB,
    TEMPLATE_LEAD_SHARE,
    WEIGHT_SNR_LIMIT_DB,
    Interval,
    beat_band,
    beat_band_edge_hz,
    cross_region_snr_db,
    guide_peaks,
    label_intervals,
    matches_template,
    off_local_median,
    rate_band,
    rate_guided_beats,
    region_snrs_db,
    region_weights,
    template_correlations,
    timing_pulse,
    upstroke_midpoints,
)
from pulse_frame.signal.bpm_range import (  # noqa: E402
    BREATH_BEATS,
    MIN_MINUTE_BPM,
    PERCENTILES,
    RANGE_SEED,
    RESAMPLES,
    block_length,
    bpm_range,
    minute_bpm,
    resampled_means,
)
from pulse_frame.signal.cross import (  # noqa: E402
    FULL_SUBHARMONIC_LIMIT,
    PHASE_LOCK_EDGE_S,
    PHASE_LOCK_HALF_WIDTH_HZ,
    PHASE_LOCK_NYQUIST_SHARE,
    PHASE_LOCK_ORDER,
    phase_lock,
)
from pulse_frame.signal.errors import SignalError  # noqa: E402
from pulse_frame.signal.filters import (  # noqa: E402
    bandpass_sections,
    highpass_sections,
    zero_phase,
)
from pulse_frame.signal.hrv import (  # noqa: E402
    ALTERNATION_ALPHA,
    ANALYSIS_MS,
    BLOCK_MS,
    DOUBLED_LOCK_LIMIT,
    EDGE_MS,
    HALF_RATE_SHARE,
    JITTER_DF_DIVISOR,
    LOCK_BUFFER_MS,
    LOCK_HALF_RATE_HALF_WIDTH_HZ,
    LOCK_HARMONIC_HALF_WIDTH_HZ,
    LOCK_SPAN_MS,
    MAX_REJECTED_SHARE,
    MIN_ACCEPTED_MS,
    MIN_ALTERNATION_MS,
    MIN_BLOCK_RUNS,
    MIN_KEPT_REGIONS,
    MIN_REGION_CORRELATION,
    MIN_SEGMENT_MS,
    PAIRED_VARIANCE_SCALE,
    PLAUSIBLE_PERIOD_SHARES,
    READING_FLOOR_DB,
    SAME_BEAT_MS,
    STALE_MS,
    STALE_WEIGHTS_MS,
    WINDOW_MS,
    HrvTracker,
    WindowCheck,
    agreeing_mask,
    agreeing_regions,
    alternates,
    alternation_error,
    alternation_values,
    beat_rate_hz,
    holds_true_rate,
    hrv_reading,
    kept_shares,
    numbered_runs,
    rate_with_estimate,
    region_pulses,
    segment_beats,
    significance_limit,
    swings_back_and_forth,
)
from pulse_frame.signal.live import COUNTED_AFTER_MS, LiveHrv  # noqa: E402
from pulse_frame.signal.summary import (  # noqa: E402
    MIN_MINUTE_INTERVALS,
    NO_EARLIER,
    SAMPLE_HOLE_MS,
    SUMMARY_MIN_ACCEPTED_MS,
    SUMMARY_SPAN_MS,
    WEAK_WINDOW_SHARE,
    EarlierIntervals,
    NoReading,
    Summary,
    accepted_percent,
    decide_no_reading,
    minute_sdnns,
    summarise,
)
from pulse_frame.signal.tracker import (  # noqa: E402
    MAX_GAP_MS,
    MAX_INPUT_FPS,
    REGION_NAMES,
    UPDATE_INTERVAL_MS,
    RegionColours,
)
from pulse_frame.stream.app import READING_INTERVAL_MS  # noqa: E402
from pulse_frame.stream.replies import (  # noqa: E402
    BPM_PLACES,
    HRV_PLACES,
    finite,
    hrv_message,
    rounded,
)
from pulse_frame.vision.motion import MotionGate  # noqa: E402
from tests.pulse_goldens import (  # noqa: E402
    FIXTURES,
    FLAT_CHEEK_RGB,
    FLAT_CHEEK_STEP,
    SHIFT_STEP_PX,
    SQUARE_PIXELS,
    UNUSED_MODEL,
    FramePlan,
    PlannedFaces,
    RecordedMeans,
    frame_image,
    planned_face,
    recording_plans,
    shifted_from,
    with_lost,
    without_face,
    without_frames,
)
from tests.signal.beat_synthetic import beat_cycles  # noqa: E402
from tests.signal.face_synthetic import (  # noqa: E402
    REGION_SNR_OFFSETS_DB,
    Face,
    harmonic_face,
    realistic_face,
    region_noise,
    skin_colours,
    true_beats,
)
from tests.signal.synthetic import (  # noqa: E402
    REGION_DC,
    Recording,
    in_band,
    webcam_recording,
    webcam_timestamps,
)

type Json = Any

SCHEMA_VERSION = 1
GENERATOR_PATH = "backend/tests/hrv_goldens.py"
GOLDENS_PREFIX = "hrv_goldens"
FS_HZ = 30.0
FRAME_CHUNK = 1_500
UPDATE_CHUNK = 40
INLINE_LIMIT = 2_048
LINE_ITEMS = 32
MEANS_SCALE = 64
NAN = "NaN"
INFINITY = "Infinity"
MINUS_INFINITY = "-Infinity"

OK_CASE_S = 140.0
DECISION_CASE_S = 80.0
FACE_SNR_DB = 15.0
FAST_HARMONIC_RATIO = 0.3
DOUBLED_HARMONIC_RATIO = 1.0
HALF_RATE_RATIO = 1.6
HALF_RATE_PHASE = 0.4
FAINT_SNR_DB = 2.5
FACE_LOSS_EVERY_S = 12.0
FACE_LOSS_S = 1.5
HOLE_FRAMES = 3
HOLE_TICK_S = 75.0
FLAT_STEP_EVERY_S = 4.0
OUT_OF_ORDER_STEP_MS = 20
T_TABLE_FIRST_RUNS = MIN_BLOCK_RUNS - 1
UINT32_MASK = 0xFFFFFFFF
REJECTING_DRAWS = 200
WIDE_DRAWS = 256
WIDE_HIGHS = (3 * 2**30 + 1, 2**31 + 1, 2**32 - 5)
REJECTING_SIZES = (2**31 + 1, 3 * 2**30 + 7, 2**32 - 5, 3 * 2**30)
ROUNDING_TIES = (
    72.25,
    72.75,
    0.25,
    0.15,
    0.35,
    0.05,
    2.675,
    1.45,
    72.05,
    99.95,
    -0.25,
    -72.25,
)
HALF_STEPS = (-3, -2, -1, 0, 1, 2, 3, 4)
FLOOR_DIVISIONS = (
    (-0.0, 25_000.0),
    (-1e-9, 25_000.0),
    (0.0, 25_000.0),
    (1e-300, 25_000.0),
    (25_000.0, 25_000.0),
    (49_999.999999999993, 25_000.0),
    (50_000.0, 25_000.0),
    (-25_000.0, 25_000.0),
    (0.30000000000000004, 0.1),
    (7.0, 0.1),
    (59_999.5, 60_000.0),
    (120_000.0, 60_000.0),
)
CANCELLING_SUMS = (
    (1e16, 1.0, -1e16),
    (0.1,) * 10,
    (1e100, 1.0, -1e100, 1e-100),
    (3.0, 1e16, -1e16, 2.5),
    (800.125, 812.5, 799.875, 1e-13, 45_000.0, -45_000.0),
)
LOCK_GAP_SEED = 11_002
LOCK_GAP_FACE_S = 95.0
LOCK_GAP_AT_S = 30.0
LOCK_GAP_S = 2.0
LOCK_GAP_CHECKS_S = (62.0, 93.0)

DESIGN_RATES_HZ = (0.7, 0.9, 1.2, 1.75, 2.5, 3.3, 4.1)
ZERO_PHASE_DESIGNS = (
    ("guide", 1.2),
    ("guide", 4.1),
    ("beat", 0.9),
    ("beat", 2.5),
    ("lockHalf", 1.75),
    ("lockFull", 3.3),
)
ZERO_PHASE_LENGTHS = (2, 3, 14, 15, 16, 20, 21, 22, 120)
FFT_LENGTHS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 15, 16, 17, 31, 97, 100, 128, 129)
HILBERT_LENGTHS = (1, 2, 3, 4, 5, 8, 9, 16, 17, 30, 31, 97, 120, 129)
LONG_HILBERT_LENGTHS = (1_800, 1_801)
LOCK_SAMPLES = 1_800
LOCK_SCALE = 1_024
LOCK_BPM = 100.0
LOCK_NOISE = 0.4
MEDIAN_LENGTHS = (1, 2, 5, 6, 10, 11, 12, 13, 23, 40)
RAW_DRAWS = 16
UINT32_DRAWS = 16
BOUNDED_SIZES = (6, 7, 33, 64, 71, 97, 128, 150, 200)
BOUNDED_HEAD = 24
BOUNDED_TAIL = 8
BOOTSTRAP_COUNTS = (5, 6, 33, 71, 120, 200)
FULL_MEANS_COUNT = 71
SUMMARY_START_MS = 1_000_000.0
CHECK_STEP_MS = 1_000.0

FLAG_NAMES = ("ok", "motion", "gap", "low_quality", "edge", "out_of_range")


@dataclass(frozen=True)
class HrvCase:
    name: str
    description: str
    plans: list[FramePlan]
    truth: dict[str, Json] | None
    recorded_means: tuple[dict[str, Json], ...] | None = None


@dataclass(frozen=True)
class WindowPick:
    case: str
    seconds: float


WINDOW_PICKS = {
    "pulseless_54": WindowPick("rate_54", 45.0),
    "blocked_110": WindowPick("fast_110", 50.0),
    "released_110": WindowPick("fast_110", 75.0),
    "doubled_60": WindowPick("doubled_60", 75.0),
    "halved_100": WindowPick("halved_100", 45.0),
    "flat_cheek": WindowPick("flat_cheek", 45.0),
    "near_0db_110": WindowPick("fast_110", 67.2),
    "near_5db_54": WindowPick("rate_54", 53.9),
}


def truth_of(face: Face) -> dict[str, Json]:
    first_ms = float(face.recording.timestamps_ms[0])
    last_ms = float(face.recording.timestamps_ms[-1])
    inside = face.beats_ms[(face.beats_ms >= first_ms) & (face.beats_ms <= last_ms)]
    ibis = np.diff(inside)
    return {
        "bpm": float(60_000.0 / ibis.mean()),
        "sdnnMs": float(np.std(ibis, ddof=1)),
        "rmssdMs": float(np.sqrt(np.mean(np.square(np.diff(ibis))))),
    }


def face_case(name: str, description: str, face: Face) -> HrvCase:
    return HrvCase(
        name=name,
        description=description,
        plans=recording_plans(face.recording),
        truth=truth_of(face),
    )


def rate_case(
    bpm: float, sdnn_ms: float, seed: int, pulseless: tuple[int, ...] = ()
) -> HrvCase:
    lost_pulse = (
        f" The {REGION_NAMES[pulseless[0]]} carries no pulse." if pulseless else ""
    )
    return face_case(
        f"rate_{bpm:g}",
        (
            f"A {bpm:g} BPM face with {sdnn_ms:g} ms of beat to beat variation at"
            f" {FACE_SNR_DB:g} dB, long enough for the counted minute, its range"
            f" and the HRV reading.{lost_pulse}"
        ),
        realistic_face(
            bpm,
            FACE_SNR_DB,
            seed,
            OK_CASE_S,
            pulseless_regions=pulseless,
            sdnn_ms=sdnn_ms,
        ),
    )


def fast_lock_case() -> HrvCase:
    return face_case(
        "fast_110",
        (
            "A 110 BPM face with a mild second harmonic: its rate guess is over"
            " 84 BPM, so its beats wait for the phase lock on a full minute of"
            " colours, then are released."
        ),
        harmonic_face(110.0, FAST_HARMONIC_RATIO, FACE_SNR_DB, 11_001, OK_CASE_S),
    )


def doubled_case() -> HrvCase:
    return face_case(
        "doubled_60",
        (
            "A 60 BPM face whose second harmonic is as strong as the pulse, so the"
            " guess is the doubled rate; the phase lock holds it blocked and the"
            " counted part reads the faint pulse decision."
        ),
        harmonic_face(
            60.0, DOUBLED_HARMONIC_RATIO, FACE_SNR_DB, 6_001, DECISION_CASE_S
        ),
    )


def subharmonic_face(
    bpm: float, half_ratio: float, face_snr_db: float, seed: int, duration_s: float
) -> Face:
    rng = np.random.default_rng(seed)
    timestamps = webcam_timestamps(rng, duration_s)
    seconds = (timestamps - timestamps[0]) / 1000.0
    beats = true_beats(rng, bpm, float(timestamps[0]), float(timestamps[-1]), None)
    angle = 2.0 * np.pi * beat_cycles(timestamps, beats)
    blood = np.cos(angle) + half_ratio * np.cos(angle / 2.0 + HALF_RATE_PHASE)
    light = -(blood - blood.mean()) / blood.std()
    snrs = face_snr_db + rng.permutation(REGION_SNR_OFFSETS_DB)
    noises = region_noise(rng, timestamps.size)
    colours = [
        skin_colours(
            rng,
            seconds,
            light + noise * np.sqrt(in_band(light).var() / 10.0 ** (snr / 10.0)),
            dc,
        )
        for snr, dc, noise in zip(snrs, REGION_DC, noises, strict=True)
    ]
    return Face(
        recording=Recording(timestamps, np.stack(colours, axis=1)), beats_ms=beats
    )


def halved_case() -> HrvCase:
    return face_case(
        "halved_100",
        (
            "A 100 BPM face whose blood volume swings every other beat, so the"
            " guess is the halved rate and its beats come out at half the true"
            " rate, the known limit kept as the Python has it."
        ),
        subharmonic_face(100.0, HALF_RATE_RATIO, FACE_SNR_DB, 10_001, OK_CASE_S),
    )


def no_pulse_case() -> HrvCase:
    recording = webcam_recording(None, 4_001, duration_s=DECISION_CASE_S)
    return HrvCase(
        name="no_pulse",
        description=(
            "Noise and lighting drift with no pulse: the counted windows are"
            " measured under the beat floor, so the signal is too weak."
        ),
        plans=recording_plans(recording),
        truth=None,
    )


def faint_case() -> HrvCase:
    return face_case(
        "faint_72",
        (
            f"A 72 BPM face at {FAINT_SNR_DB:g} dB: windows clear the beat floor"
            " but few clear the reading floor, so the counted part reads the faint"
            " pulse decision with its clear share."
        ),
        realistic_face(72.0, FAINT_SNR_DB, 7_203, DECISION_CASE_S),
    )


def face_loss_plans(plans: list[FramePlan]) -> list[FramePlan]:
    first_ms = plans[0].capture_ms
    for start_s in np.arange(
        FACE_LOSS_EVERY_S - FACE_LOSS_S, DECISION_CASE_S, FACE_LOSS_EVERY_S
    ):
        plans = without_face(plans, float(start_s), float(start_s) + FACE_LOSS_S)
    if plans[0].capture_ms != first_ms:
        raise ValueError("The face loss case must start with a face.")
    return plans


def face_left_case() -> HrvCase:
    face = realistic_face(60.0, FACE_SNR_DB, 6_002, DECISION_CASE_S)
    return HrvCase(
        name="face_left",
        description=(
            f"A 60 BPM face lost for {FACE_LOSS_S:g} s every {FACE_LOSS_EVERY_S:g} s,"
            " so each piece is too short for a measured window and the counted"
            " part reads that the face left the view."
        ),
        plans=face_loss_plans(recording_plans(face.recording)),
        truth=truth_of(face),
    )


def update_ticks(plans: Sequence[FramePlan]) -> list[int]:
    ticks: list[int] = []
    next_ms: float | None = None
    newest: int | None = None
    for plan in plans:
        if (
            not plan.face
            or plan.lost
            or (newest is not None and plan.capture_ms <= newest)
        ):
            continue
        newest = plan.capture_ms
        if next_ms is None:
            next_ms = plan.capture_ms + UPDATE_INTERVAL_MS
        elif plan.capture_ms >= next_ms:
            next_ms = plan.capture_ms + UPDATE_INTERVAL_MS
            ticks.append(plan.capture_ms)
    return ticks


def elapsed_ms(plans: Sequence[FramePlan], seconds: float) -> float:
    return plans[0].capture_ms + seconds * 1000.0


def hole_after_tick(
    plans: list[FramePlan], seconds: float, frames: int
) -> list[FramePlan]:
    tick = next(t for t in update_ticks(plans) if t >= elapsed_ms(plans, seconds))
    at = next(i for i, plan in enumerate(plans) if plan.capture_ms == tick)
    return [*plans[: at + 1], *plans[at + 1 + frames :]]


def with_repeat_and_late(plans: list[FramePlan], seconds: float) -> list[FramePlan]:
    at = next(
        i
        for i, plan in enumerate(plans)
        if plan.capture_ms >= elapsed_ms(plans, seconds)
    )
    late = replace(plans[at], capture_ms=plans[at].capture_ms - OUT_OF_ORDER_STEP_MS)
    return [*plans[: at + 1], plans[at], late, *plans[at + 1 :]]


def motion_gaps_case() -> HrvCase:
    face = realistic_face(72.0, FACE_SNR_DB, 7_204, OK_CASE_S, sdnn_ms=50.0)
    plans = recording_plans(face.recording)
    plans = shifted_from(plans, 30.0)
    plans = without_face(plans, 40.0, 40.5)
    plans = with_lost(plans, 50.0, 50.3, ("left_cheek",))
    plans = hole_after_tick(plans, HOLE_TICK_S, HOLE_FRAMES)
    plans = without_frames(plans, 85.0, 86.5)
    plans = with_repeat_and_late(plans, 95.0)
    return HrvCase(
        name="motion_gaps",
        description=(
            "A 72 BPM face with a head move at 30 s, no face for 0.5 s at 40 s, a"
            " lost left cheek for 0.3 s at 50 s, three frames missing just after"
            " an update tick near 75 s, no frames for"
            " 1.5 s at 85 s (a new segment), and a repeated and a late capture"
            " time at 95 s."
        ),
        plans=plans,
        truth=truth_of(face),
    )


def stepped_cheek(seconds: NDArray[np.float64]) -> NDArray[np.float64]:
    rows = np.tile(FLAT_CHEEK_RGB, (seconds.size, 1))
    stepped = np.floor(seconds / FLAT_STEP_EVERY_S) % 2 == 1
    rows[stepped] = FLAT_CHEEK_RGB * (1.0 + FLAT_CHEEK_STEP)
    return rows


def on_64ths(rgb: NDArray[np.float64]) -> tuple[float, ...]:
    return tuple(float(v) for v in np.round(rgb * MEANS_SCALE) / MEANS_SCALE)


def flat_cheek_case() -> HrvCase:
    face = realistic_face(84.0, FACE_SNR_DB, 8_401, OK_CASE_S, sdnn_ms=40.0)
    recording = face.recording
    seconds = (recording.timestamps_ms - recording.timestamps_ms[0]) / 1000.0
    cheek = stepped_cheek(seconds)
    plans = recording_plans(recording)
    means = tuple(
        {
            "forehead": on_64ths(regions[0]),
            "left_cheek": tuple(float(v) for v in left),
            "right_cheek": on_64ths(regions[2]),
        }
        for regions, left in zip(recording.regions, cheek, strict=True)
    )
    return HrvCase(
        name="flat_cheek",
        description=(
            "An 84 BPM face on the forehead and the right cheek while the left"
            " cheek holds one colour that is not a whole number of 64ths and"
            f" steps every {FLAT_STEP_EVERY_S:g} s along one colour direction, so"
            " its POS row is rounding residue scaled to unit size."
        ),
        plans=plans,
        truth=truth_of(face),
        recorded_means=means,
    )


CASE_BUILDERS: dict[str, Callable[[], HrvCase]] = {
    "rate_54": partial(rate_case, 54.0, 60.0, 5_401, (1,)),
    "fast_110": fast_lock_case,
    "rate_150": partial(rate_case, 150.0, 25.0, 15_001),
    "doubled_60": doubled_case,
    "halved_100": halved_case,
    "no_pulse": no_pulse_case,
    "faint_72": faint_case,
    "face_left": face_left_case,
    "motion_gaps": motion_gaps_case,
    "flat_cheek": flat_cheek_case,
}
CASE_NAMES = tuple(CASE_BUILDERS)
PROCESSOR_CASES = ("motion_gaps",)
CLIP_PREFIX = "hrv_clip_golden"
CLIP_CASE_NAME = "fake_camera_clip"
CLIP_DESCRIPTION = (
    "Region means and capture times recorded in the built preview from Chromium's"
    " fake camera looping the public domain astronaut fixture for 154 s; frames"
    " sent without skin regions are fed as no face. No pulse."
)
COMPARISON_RULES = {"c1SkipsBasis": "rhythm"}


def hrv_case(name: str) -> HrvCase:
    return CASE_BUILDERS[name]()


def encoded_number(value: float) -> Json:
    if math.isnan(value):
        return NAN
    if math.isinf(value):
        return INFINITY if value > 0 else MINUS_INFINITY
    return float(value)


def decoded_number(value: Json) -> float:
    if value == NAN:
        return math.nan
    if value == INFINITY:
        return math.inf
    if value == MINUS_INFINITY:
        return -math.inf
    return float(value)


def numbers(values: NDArray[np.float64] | Sequence[float]) -> list[Json]:
    return [encoded_number(v) for v in np.asarray(values, dtype=np.float64).tolist()]


def optional_number(value: float | None) -> Json:
    return None if value is None else encoded_number(float(value))


def interval_row(interval: Interval) -> list[Json]:
    return [interval.start_ms, interval.end_ms, interval.flag]


def check_row(check: WindowCheck) -> list[Json]:
    return [check.t_ms, encoded_number(check.snr_db), check.doubled]


def list_change(previous: list[Json], current: list[Json]) -> dict[str, Json]:
    dropped = (
        previous.index(current[0])
        if current and current[0] in previous
        else len(previous)
    )
    rest = previous[dropped:]
    kept = 0
    while kept < min(len(rest), len(current)) and rest[kept] == current[kept]:
        kept += 1
    change = {"dropped": dropped, "kept": kept, "added": current[kept:]}
    if applied_change(previous, change) != current:
        raise ValueError("The list change does not rebuild the current list.")
    return change


def applied_change(previous: list[Json], change: dict[str, Json]) -> list[Json]:
    start = change["dropped"]
    return [*previous[start : start + change["kept"]], *change["added"]]


def summary_golden(summary: Summary) -> dict[str, Json]:
    return {
        "bpm": optional_number(summary.bpm),
        "rmssdMs": optional_number(summary.rmssd_ms),
        "sdnnMs": optional_number(summary.sdnn_ms),
        "count": summary.count,
        "acceptedPercent": optional_number(summary.accepted_percent),
        "sdnnMinutes": list(summary.sdnn_minutes),
        "bpmLow": optional_number(summary.bpm_low),
        "bpmHigh": optional_number(summary.bpm_high),
        "basis": summary.basis,
    }


def no_reading_golden(decision: NoReading | None) -> dict[str, Json] | None:
    if decision is None:
        return None
    return {
        "code": decision.code,
        "why": decision.why,
        "clearPercent": optional_number(decision.clear_percent),
    }


def means_64ths(mean: tuple[float, float, float] | None) -> list[int] | None:
    if mean is None:
        return None
    scaled = [float(channel) * MEANS_SCALE for channel in mean]
    if any(not value.is_integer() for value in scaled):
        return None
    return [int(value) for value in scaled]


def drawn_level(level: float) -> float:
    whole = math.floor(level)
    raised = round((level - whole) * SQUARE_PIXELS)
    return (whole * SQUARE_PIXELS + raised) / SQUARE_PIXELS


def planned_means(plan: FramePlan, recorded: RecordedMeans | None) -> dict[str, Json]:
    if not plan.face:
        return dict.fromkeys(REGION_NAMES)
    if recorded is not None:
        drawn = dict(recorded.current)
    else:
        drawn = {
            name: tuple(drawn_level(float(level)) for level in colour)
            for name, colour in zip(REGION_NAMES, plan.colours, strict=True)
        }
    return {name: None if name in plan.lost else drawn[name] for name in REGION_NAMES}


def check_means(means: dict[str, Json], colours: RegionColours | None) -> None:
    if colours is None:
        return
    if tuple(tuple(mean) for mean in means.values()) != colours.triples():
        raise ValueError("The planned means differ from the frame processor's colours.")


@dataclass(frozen=True)
class FrameOutcome:
    plan: FramePlan
    means: dict[str, Json]
    moved: bool
    colours: RegionColours | None
    moving: bool


def processed_frames(case: HrvCase) -> Generator[FrameOutcome]:
    faces = PlannedFaces()
    with mock.patch.object(processor_module, "FaceTracker", lambda _model: faces):
        frame_processor = FrameProcessor(UNUSED_MODEL)
    gate = MotionGate()
    with frame_processor:
        for plan in case.plans:
            face = planned_face(plan.offset, plan.lost) if plan.face else None
            rgb = frame_image(plan)
            means = planned_means(plan, None)
            moved = gate.update(face, plan.capture_ms) if face is not None else False
            faces.next_face = face
            result = frame_processor.process(rgb, plan.capture_ms)
            check_means(means, result.colours)
            yield FrameOutcome(plan, means, bool(moved), result.colours, result.moving)


def joined_colours(means: dict[str, Json]) -> RegionColours | None:
    if any(mean is None for mean in means.values()):
        return None
    return RegionColours(*(tuple(means[name]) for name in REGION_NAMES))


def joined_frames(case: HrvCase) -> Generator[FrameOutcome]:
    gate = MotionGate()
    recorded = RecordedMeans() if case.recorded_means is not None else None
    latched = False
    for index, plan in enumerate(case.plans):
        if recorded is not None and case.recorded_means is not None:
            recorded.current = case.recorded_means[index]
        means = planned_means(plan, recorded)
        if not plan.face:
            yield FrameOutcome(plan, means, False, None, False)
            continue
        moved = bool(gate.update(planned_face(plan.offset, plan.lost), plan.capture_ms))
        colours = joined_colours(means)
        if colours is None:
            latched = latched or moved
            yield FrameOutcome(plan, means, moved, None, moved)
            continue
        moving = moved or latched
        latched = False
        yield FrameOutcome(plan, means, moved, colours, moving)


def run_case(case: HrvCase) -> dict[str, Json]:
    if case.name not in PROCESSOR_CASES:
        return run_frames(case, joined_frames(case))
    return run_frames(case, processed_frames(case))


def run_frames(case: HrvCase, outcomes: Iterable[FrameOutcome]) -> dict[str, Json]:
    live = LiveHrv()
    columns: dict[str, list[Json]] = {
        key: [] for key in ("captureMs", "face", "moved", *REGION_NAMES)
    }
    updates: list[dict[str, Json]] = []
    last_reading_ms: int | None = None
    previous_intervals: list[Json] = []
    previous_checks: list[Json] = []
    for index, outcome in enumerate(outcomes):
        plan = outcome.plan
        live.add(plan.capture_ms, outcome.colours, moving=outcome.moving)
        columns["captureMs"].append(plan.capture_ms)
        columns["face"].append(plan.face)
        columns["moved"].append(outcome.moved)
        for name in REGION_NAMES:
            mean = outcome.means[name]
            columns[name].append(
                None if mean is None else [float(channel) for channel in mean]
            )
        due = (
            last_reading_ms is None
            or plan.capture_ms - last_reading_ms >= READING_INTERVAL_MS
        )
        if not due:
            continue
        last_reading_ms = plan.capture_ms
        summary = live.summary()
        decision = live.no_reading()
        intervals = [interval_row(i) for i in live.intervals()]
        checks = [check_row(c) for c in live.window_checks()]
        updates.append(
            {
                "frame": index,
                "captureMs": plan.capture_ms,
                "reply": hrv_message(plan.capture_ms, summary, decision),
                "summary": summary_golden(summary),
                "noReading": no_reading_golden(decision),
                "hadReading": live.had_reading,
                "intervals": list_change(previous_intervals, intervals),
                "checks": list_change(previous_checks, checks),
            }
        )
        previous_intervals = intervals
        previous_checks = checks
    first_ms = columns["captureMs"][0]
    return {
        "name": case.name,
        "description": case.description,
        "truth": case.truth,
        "countedFromMs": first_ms + COUNTED_AFTER_MS,
        "frames": columns,
        "updates": updates,
    }


def encoded_means(rows: list[Json]) -> dict[str, Json]:
    present = [row for row in rows if row is not None]
    whole = [means_64ths(row) for row in present]
    if all(row is not None for row in whole):
        deltas: list[int] = []
        last = [0, 0, 0]
        for row in whole:
            assert row is not None
            deltas += [value - before for value, before in zip(row, last, strict=True)]
            last = row
        return {"64ths": deltas}
    runs: list[Json] = []
    for row in present:
        if runs and runs[-1][0] == row:
            runs[-1][1] += 1
        else:
            runs.append([row, 1])
    return {"runs": runs}


def decoded_means(encoded: dict[str, Json], count: int) -> list[list[float]]:
    if "64ths" in encoded:
        flat = np.cumsum(
            np.array(encoded["64ths"], dtype=np.int64).reshape(-1, 3), axis=0
        )
        rows = [[float(v) / MEANS_SCALE for v in row] for row in flat.tolist()]
    else:
        rows = [list(row) for row, repeat in encoded["runs"] for _ in range(repeat)]
    if len(rows) != count:
        raise ValueError(f"Decoded {len(rows)} mean rows, expected {count}.")
    return rows


def encoded_frames(
    columns: dict[str, list[Json]], start: int, stop: int
) -> dict[str, Json]:
    times = columns["captureMs"][start:stop]
    lost = {
        name: [i for i, mean in enumerate(columns[name][start:stop]) if mean is None]
        for name in REGION_NAMES
    }
    return {
        "firstFrame": start,
        "count": stop - start,
        "captureMsSteps": [times[0], *(b - a for a, b in pairwise(times))],
        "noFace": [i for i, face in enumerate(columns["face"][start:stop]) if not face],
        "moved": [i for i, moved in enumerate(columns["moved"][start:stop]) if moved],
        "lost": lost,
        "means": {
            name: encoded_means(columns[name][start:stop]) for name in REGION_NAMES
        },
    }


def decoded_frames(chunk: dict[str, Json]) -> dict[str, list[Json]]:
    count = chunk["count"]
    no_face = set(chunk["noFace"])
    moved = set(chunk["moved"])
    columns: dict[str, list[Json]] = {
        "captureMs": np.cumsum(chunk["captureMsSteps"]).tolist(),
        "face": [i not in no_face for i in range(count)],
        "moved": [i in moved for i in range(count)],
    }
    for name in REGION_NAMES:
        lost = set(chunk["lost"][name])
        rows = iter(decoded_means(chunk["means"][name], count - len(lost)))
        columns[name] = [None if i in lost else next(rows) for i in range(count)]
    return columns


def decoded_case_frames(chunks: Sequence[dict[str, Json]]) -> dict[str, list[Json]]:
    decoded = [decoded_frames(chunk) for chunk in chunks]
    return {key: [v for part in decoded for v in part[key]] for key in decoded[0]}


def decoded_lists(updates: Sequence[dict[str, Json]], key: str) -> list[list[Json]]:
    lists: list[list[Json]] = []
    current: list[Json] = []
    for update in updates:
        current = applied_change(current, update[key])
        lists.append(current)
    return lists


def expanded_updates(updates: Sequence[dict[str, Json]]) -> list[dict[str, Json]]:
    intervals = decoded_lists(updates, "intervals")
    checks = decoded_lists(updates, "checks")
    return [
        {**update, "intervals": update_intervals, "checks": update_checks}
        for update, update_intervals, update_checks in zip(
            updates, intervals, checks, strict=True
        )
    ]


def signal_input(length: int, multiplier: int = 37, offset: int = 11) -> list[float]:
    return [((k * multiplier + offset) % 97 - 48) / 32.0 for k in range(length)]


@dataclass(frozen=True)
class Design:
    name: str
    rate_hz: float
    kind: str
    edges_hz: tuple[float, ...]
    order: int


def lock_band(centre_hz: float, half_width_hz: float) -> tuple[float, float]:
    return (
        centre_hz - half_width_hz,
        min(centre_hz + half_width_hz, PHASE_LOCK_NYQUIST_SHARE * FS_HZ / 2.0),
    )


def designs_at(rate_hz: float) -> list[Design]:
    designs = [
        Design(
            "guide",
            rate_hz,
            "bandpass",
            (
                max(GUIDE_FLOOR_HZ, rate_hz - GUIDE_HALF_WIDTH_HZ),
                rate_hz + GUIDE_HALF_WIDTH_HZ,
            ),
            RATE_BAND_ORDER,
        ),
        Design(
            "beat", rate_hz, "highpass", (beat_band_edge_hz(rate_hz),), BEAT_BAND_ORDER
        ),
    ]
    if rate_hz / 2.0 - LOCK_HALF_RATE_HALF_WIDTH_HZ > 0.0:
        designs += [
            Design(
                "lockHalf",
                rate_hz,
                "bandpass",
                lock_band(rate_hz / 2.0, LOCK_HALF_RATE_HALF_WIDTH_HZ),
                PHASE_LOCK_ORDER,
            ),
            Design(
                "lockFull",
                rate_hz,
                "bandpass",
                lock_band(rate_hz, LOCK_HARMONIC_HALF_WIDTH_HZ),
                PHASE_LOCK_ORDER,
            ),
            Design(
                "lookHalf",
                rate_hz,
                "bandpass",
                lock_band(rate_hz / 2.0, PHASE_LOCK_HALF_WIDTH_HZ),
                PHASE_LOCK_ORDER,
            ),
            Design(
                "lookFull",
                rate_hz,
                "bandpass",
                lock_band(rate_hz, PHASE_LOCK_HALF_WIDTH_HZ),
                PHASE_LOCK_ORDER,
            ),
        ]
    return designs


def all_designs() -> list[Design]:
    return [design for rate in DESIGN_RATES_HZ for design in designs_at(rate)]


def design_sections(design: Design) -> NDArray[np.float64]:
    if design.kind == "highpass":
        return highpass_sections(FS_HZ, design.edges_hz[0], design.order)
    low, high = design.edges_hz
    return bandpass_sections(FS_HZ, low, high, design.order)


def complex_pairs(values: NDArray[np.complex128]) -> list[list[float]]:
    return [[float(v.real), float(v.imag)] for v in np.asarray(values).tolist()]


def design_golden(design: Design) -> dict[str, Json]:
    edges = design.edges_hz[0] if design.kind == "highpass" else list(design.edges_hz)
    zeros, poles, gain = butter(
        design.order, edges, btype=design.kind, fs=FS_HZ, output="zpk"
    )
    sos = design_sections(design)
    return {
        "name": design.name,
        "rateHz": design.rate_hz,
        "kind": design.kind,
        "edgesHz": list(design.edges_hz),
        "order": design.order,
        "zeros": complex_pairs(zeros),
        "poles": complex_pairs(poles),
        "gain": float(gain),
        "pairedSos": [numbers(row) for row in zpk2sos(zeros, poles, gain)],
        "sos": [numbers(row) for row in sos],
    }


def zero_phase_goldens() -> list[dict[str, Json]]:
    by_key = {(d.name, d.rate_hz): d for d in all_designs()}
    goldens = []
    for name, rate in ZERO_PHASE_DESIGNS:
        sos = design_sections(by_key[(name, rate)])
        goldens.append(
            {
                "name": name,
                "rateHz": rate,
                "padlen": 3 * (2 * sos.shape[0] + 1),
                "cases": [
                    {
                        "input": signal_input(length),
                        "output": numbers(
                            zero_phase(np.array(signal_input(length)), sos)
                        ),
                    }
                    for length in ZERO_PHASE_LENGTHS
                ],
            }
        )
    return goldens


def design_stage() -> dict[str, Json]:
    return {
        "fsHz": FS_HZ,
        "designs": [design_golden(design) for design in all_designs()],
    }


def zero_phase_stage() -> dict[str, Json]:
    return {"fsHz": FS_HZ, "zeroPhase": zero_phase_goldens()}


def fft_stage() -> dict[str, Json]:
    return {
        "fft": [
            {
                "input": signal_input(n, 29, 5),
                "output": complex_pairs(np.fft.fft(np.array(signal_input(n, 29, 5)))),
            }
            for n in FFT_LENGTHS
        ],
        "hilbert": [
            {
                "input": signal_input(n, 41, 3),
                "phase": numbers(np.angle(hilbert(np.array(signal_input(n, 41, 3))))),
            }
            for n in HILBERT_LENGTHS
        ],
    }


def long_hilbert_stage() -> dict[str, Json]:
    return {
        "hilbert": [
            {
                "length": n,
                "multiplier": 41,
                "offset": 3,
                "phase": numbers(np.angle(hilbert(np.array(signal_input(n, 41, 3))))),
            }
            for n in LONG_HILBERT_LENGTHS
        ]
    }


def lock_rows(locked: bool, seed: int) -> NDArray[np.int64]:
    rng = np.random.default_rng(seed)
    seconds = np.arange(LOCK_SAMPLES) / FS_HZ
    rate_hz = LOCK_BPM / 60.0
    rows = []
    for _ in REGION_NAMES:
        half_phase = 0.3 if locked else rng.uniform(0.0, 2.0 * np.pi)
        wander = 0.0 if locked else np.cumsum(rng.normal(0.0, 0.05, seconds.size))
        wave = np.sin(2.0 * np.pi * rate_hz * seconds) + 0.8 * np.sin(
            np.pi * rate_hz * seconds + half_phase + wander
        )
        noisy = wave + rng.normal(0.0, LOCK_NOISE, seconds.size)
        rows.append(np.round(noisy * LOCK_SCALE).astype(np.int64))
    return np.array(rows)


def lock_golden(name: str, locked: bool, seed: int) -> dict[str, Json]:
    rows = lock_rows(locked, seed)
    pulses = rows / LOCK_SCALE
    rate_hz = LOCK_BPM / 60.0
    tracker_lock = phase_lock(
        pulses,
        FS_HZ,
        rate_hz,
        harmonic_half_width_hz=LOCK_HARMONIC_HALF_WIDTH_HZ,
        half_rate_half_width_hz=LOCK_HALF_RATE_HALF_WIDTH_HZ,
    )
    return {
        "name": name,
        "fsHz": FS_HZ,
        "rateHz": rate_hz,
        "scale": LOCK_SCALE,
        "rows": rows.tolist(),
        "edge": round(PHASE_LOCK_EDGE_S * FS_HZ),
        "trackerLock": tracker_lock,
        "trackerBlocks": tracker_lock >= DOUBLED_LOCK_LIMIT,
        "defaultLock": phase_lock(pulses, FS_HZ, rate_hz),
    }


def lock_stage() -> dict[str, Json]:
    return {
        "locks": [
            lock_golden("half_locked", True, 61),
            lock_golden("half_free", False, 67),
        ]
    }


def peak_cases() -> list[tuple[str, list[float], float]]:
    return [
        ("empty", [], 1),
        ("one", [1.0], 1),
        ("two", [1.0, 2.0], 1),
        ("plateau_odd", [0.0, 1.0, 3.0, 3.0, 3.0, 1.0, 0.0], 1),
        ("plateau_even", [0.0, 2.0, 2.0, 2.0, 2.0, 0.0, 1.0, 0.0], 1),
        ("plateau_at_edges", [3.0, 3.0, 1.0, 2.0, 1.0, 3.0, 3.0], 1),
        ("rising_shoulder", [0.0, 1.0, 1.0, 2.0, 1.0, 0.0], 1),
        ("ties_within_distance", [0.0, 2.0, 0.0, 2.0, 0.0, 2.0, 0.0, 2.0, 0.0], 3),
        ("ties_over_distance", [0.0, 2.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 2.0, 0.0], 3),
        ("lower_wins_room", [0.0, 3.0, 0.0, 2.0, 0.0, 1.0, 0.0, 4.0, 0.0], 3),
        ("chain_by_height", [0.0, 1.0, 0.0, 2.0, 0.0, 3.0, 0.0, 4.0, 0.0, 5.0, 0.0], 2),
        ("fractional_distance", [0.0, 2.0, 0.0, 1.0, 0.0, 3.0, 0.0, 2.0, 0.0], 2.5),
        ("flat", [1.0, 1.0, 1.0, 1.0], 1),
        (
            "plateaus_within_distance",
            [0.0, 2.0, 2.0, 0.0, 2.0, 2.0, 2.0, 0.0, 1.0, 0.0],
            3,
        ),
    ]


def random_peak_signal(length: int, seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    wave = np.sin(2.0 * np.pi * 1.3 * np.arange(length) / FS_HZ)
    return (wave + rng.normal(0.0, 0.3, length)).tolist()


def peaks_stage() -> dict[str, Json]:
    cases = [
        {
            "name": name,
            "input": x,
            "distance": d,
            "peaks": find_peaks(x, distance=d)[0].tolist(),
        }
        for name, x, d in peak_cases()
    ]
    guides = []
    for rate_hz, seed in ((1.2, 71), (2.5, 73), (0.9, 79)):
        guide = random_peak_signal(600, seed)
        guides.append(
            {
                "rateHz": rate_hz,
                "fsHz": FS_HZ,
                "input": guide,
                "distance": max(1, math.ceil(BEAT_SPACING_SHARE * FS_HZ / rate_hz)),
                "peaks": guide_peaks(np.array(guide), rate_hz, FS_HZ).tolist(),
            }
        )
    return {"findPeaks": cases, "guidePeaks": guides}


def median_input(length: int) -> list[float]:
    return [float(((k * 53 + 7) % 31) * 25 + 700) for k in range(length)]


def median_stage() -> dict[str, Json]:
    cases = []
    for length in MEDIAN_LENGTHS:
        values = median_input(length)
        array = np.array(values)
        cases.append(
            {
                "input": values,
                "size": MEDIAN_SPAN,
                "mode": "nearest",
                "median": median_filter(
                    array, size=MEDIAN_SPAN, mode="nearest"
                ).tolist(),
                "offMedian": off_local_median(array).tolist(),
            }
        )
    rng = np.random.default_rng(83)
    beats = rng.normal(0.0, 1.0, (7, 16))
    beats[3] = beats[2]
    return {
        "medianFilter": cases,
        "templates": [
            {
                "beats": [numbers(row) for row in rows],
                "correlations": numbers(template_correlations(rows)),
            }
            for rows in (beats, beats[:6], np.zeros((4, 5)))
        ],
    }


def reachable_run_counts() -> range:
    most = math.floor((BLOCK_MS - 1e-9) / MIN_IBI_MS) + 1
    return range(T_TABLE_FIRST_RUNS, most + 1)


def tabled_limit(run_count: int) -> float | None:
    if run_count < T_TABLE_FIRST_RUNS:
        return None
    return significance_limit(run_count)


def t_table() -> dict[str, Json]:
    counts = reachable_run_counts()
    return {
        "alpha": ALTERNATION_ALPHA,
        "dfDivisor": JITTER_DF_DIVISOR,
        "firstRunCount": counts.start,
        "lastRunCount": counts.stop - 1,
        "limits": [significance_limit(m) for m in counts],
    }


def alternation_case(swing_ms: float, runs: int, seed: int) -> dict[str, Json]:
    rng = np.random.default_rng(seed)
    count = runs + 2
    signs = np.where(np.arange(count) % 2 == 0, 1.0, -1.0)
    ibis = 800.0 + swing_ms * signs + np.round(rng.normal(0.0, 8.0, count) * 8.0) / 8.0
    starts = np.arange(runs)
    windows = np.stack([ibis[k : k + 3] for k in starts])
    values = alternation_values(starts, windows)
    return {
        "starts": starts.tolist(),
        "ibisMs": [numbers(row) for row in windows],
        "values": numbers(values),
        "mean": float(values.mean()),
        "error": alternation_error(values) if values.size > 1 else None,
        "limit": tabled_limit(values.size),
        "swings": swings_back_and_forth(starts, windows),
    }


def alternation_stage() -> list[dict[str, Json]]:
    return [
        alternation_case(20.0, 30, 89),
        alternation_case(4.0, 30, 97),
        alternation_case(0.0, 60, 101),
        alternation_case(20.0, 7, 103),
        alternation_case(20.0, 8, 107),
        alternation_case(9.0, 84, 109),
    ]


def hex_words(values: Sequence[int], width: int) -> list[str]:
    return [format(int(value), f"0{width}x") for value in values]


def random_stage() -> dict[str, Json]:
    seeds = np.random.SeedSequence(RANGE_SEED)
    raw = np.random.PCG64(RANGE_SEED)
    state = raw.state["state"]
    raw_draws = [int(v) for v in raw.random_raw(RAW_DRAWS)]
    halves = np.random.default_rng(RANGE_SEED).integers(
        0, 2**32, size=UINT32_DRAWS, dtype=np.int64
    )
    expected_halves = [
        half
        for word in raw_draws[: UINT32_DRAWS // 2]
        for half in (word & 0xFFFFFFFF, word >> 32)
    ]
    if halves.tolist() != expected_halves:
        raise ValueError("numpy's next_uint32 no longer hands out the low half first.")
    bounded = []
    for size in BOUNDED_SIZES:
        blocks = math.ceil(size / block_length(size))
        draws = np.random.default_rng(RANGE_SEED).integers(
            0, size, size=(RESAMPLES, blocks)
        )
        flat = draws.ravel()
        bounded.append(
            {
                "size": size,
                "shape": [RESAMPLES, blocks],
                "head": flat[:BOUNDED_HEAD].tolist(),
                "tail": flat[-BOUNDED_TAIL:].tolist(),
                "sum": int(flat.sum()),
                "weightedSum": int((flat * (np.arange(flat.size) % 7 + 1)).sum()),
            }
        )
    return {
        "seed": RANGE_SEED,
        "seedSequence": {
            "pool": hex_words(seeds.pool, 8),
            "state32": hex_words(seeds.generate_state(8, np.uint32), 8),
            "state64": hex_words(seeds.generate_state(4, np.uint64), 16),
        },
        "pcg64": {
            "state": format(state["state"], "032x"),
            "increment": format(state["inc"], "032x"),
            "raw": hex_words(raw_draws, 16),
            "uint32": halves.tolist(),
        },
        "bounded": bounded,
        "wide": [
            {
                "high": high,
                "draws": np.random.default_rng(RANGE_SEED)
                .integers(0, high, size=WIDE_DRAWS)
                .tolist(),
            }
            for high in WIDE_HIGHS
        ],
    }


def uint32_stream(seed: int) -> Generator[int]:
    raw = np.random.PCG64(seed)
    while True:
        word = int(raw.random_raw())
        yield word & UINT32_MASK
        yield word >> 32


def lemire_draws(seed: int, size: int, count: int) -> tuple[list[int], list[int]]:
    stream = uint32_stream(seed)
    threshold = (UINT32_MASK - (size - 1)) % size
    draws: list[int] = []
    rejected: list[int] = []
    for _ in range(count):
        product = next(stream) * size
        retries = 0
        if product & UINT32_MASK < size:
            while product & UINT32_MASK < threshold:
                product = next(stream) * size
                retries += 1
        draws.append(product >> 32)
        rejected.append(retries)
    return draws, rejected


def threshold_minus_one_size(seed: int) -> int:
    for word in islice(uint32_stream(seed), REJECTING_DRAWS):
        if word % 2 == 1:
            continue
        size = (-pow(word + 1, -1, 2**32)) % 2**32
        if size > 2**31:
            return size
    raise ValueError(
        "No early uint32 word gives a size whose threshold it misses by one."
    )


def rejection_sizes() -> tuple[int, ...]:
    return (*REJECTING_SIZES, threshold_minus_one_size(RANGE_SEED))


def bounded_rejection_stage() -> dict[str, Json]:
    cases = []
    for size in rejection_sizes():
        draws = np.random.default_rng(RANGE_SEED).integers(0, size, REJECTING_DRAWS)
        replica, rejected = lemire_draws(RANGE_SEED, size, REJECTING_DRAWS)
        if draws.tolist() != replica:
            raise ValueError(
                f"numpy's bounded draws for {size} no longer follow the 32 bit"
                " Lemire rule on the low then high halves."
            )
        threshold = (UINT32_MASK - (size - 1)) % size
        cases.append(
            {
                "size": size,
                "threshold": threshold,
                "draws": draws.tolist(),
                "rejected": rejected,
                "totalRejected": sum(rejected),
            }
        )
    return {"seed": RANGE_SEED, "cases": cases}


def bootstrap_ibis(count: int, seed: int) -> NDArray[np.float64]:
    rng = np.random.default_rng(seed)
    swings = 60.0 * np.sin(2.0 * np.pi * np.arange(count) / 4.5)
    return np.round((830.0 + swings + rng.normal(0.0, 25.0, count)) * 8.0) / 8.0


def bootstrap_golden(count: int, seed: int) -> dict[str, Json]:
    ibis = bootstrap_ibis(count, seed)
    length = block_length(count)
    spread = bpm_range(ibis)
    golden: dict[str, Json] = {
        "ibisMs": numbers(ibis),
        "blockLength": length,
        "minuteBpm": minute_bpm(ibis),
        "range": None if spread is None else [spread.low, spread.high],
    }
    if count >= length + 1:
        means = resampled_means(ibis, length)
        golden["percentileEndsMs"] = numbers(np.percentile(means, PERCENTILES))
        golden["meansSum"] = float(means.sum())
        golden["meansFirst"] = numbers(means[:8])
        if count == FULL_MEANS_COUNT:
            golden["means"] = numbers(means)
    return golden


def bootstrap_stage() -> dict[str, Json]:
    slow = np.full(40, 60_000.0 / (MIN_MINUTE_BPM - 1.0))
    return {
        "resamples": RESAMPLES,
        "percentiles": list(PERCENTILES),
        "cases": [bootstrap_golden(count, 113 + count) for count in BOOTSTRAP_COUNTS],
        "underFloor": {
            "ibisMs": numbers(slow),
            "minuteBpm": minute_bpm(slow),
            "range": None if bpm_range(slow) is None else "range",
        },
    }


def chained(
    ibis: Sequence[float], start_ms: float, flags: Sequence[str] | None = None
) -> list[Interval]:
    edges = start_ms + np.concatenate(([0.0], np.cumsum(ibis)))
    marks = list(flags) if flags is not None else ["ok"] * len(ibis)
    return [
        Interval(start_ms=float(s), end_ms=float(e), flag=f)
        for s, e, f in zip(edges[:-1], edges[1:], marks, strict=True)
    ]


def steady_ibis(count: int, seed: int, alternans_ms: float = 0.0) -> list[float]:
    rng = np.random.default_rng(seed)
    signs = np.where(np.arange(count) % 2 == 0, 1.0, -1.0)
    swings = 40.0 * np.sin(2.0 * np.pi * np.arange(count) / 4.3)
    raw = 850.0 + swings + alternans_ms * signs + rng.normal(0.0, 15.0, count)
    return (np.round(raw * 8.0) / 8.0).tolist()


@dataclass(frozen=True)
class CheckRun:
    first_ms: float
    count: int
    snr_cycle_db: tuple[float, ...]
    doubled: bool = False

    def checks(self) -> list[WindowCheck]:
        return [
            WindowCheck(
                t_ms=self.first_ms + k * CHECK_STEP_MS,
                snr_db=self.snr_cycle_db[k % len(self.snr_cycle_db)],
                doubled=self.doubled,
            )
            for k in range(self.count)
        ]


def check_run(
    first_ms: float, last_ms: float, *snr_cycle_db: float, doubled: bool = False
) -> CheckRun:
    count = int((last_ms - first_ms) // CHECK_STEP_MS) + 1
    return CheckRun(first_ms, count, snr_cycle_db, doubled)


@dataclass(frozen=True)
class SummaryCase:
    name: str
    interval_set: str
    newest_ms: float
    checks: CheckRun
    earlier: EarlierIntervals = NO_EARLIER
    had_reading: bool = False


def flagged(intervals: list[Interval], every: int, flag: str) -> list[Interval]:
    return [
        Interval(start_ms=i.start_ms, end_ms=i.end_ms, flag=flag)
        if index % every == every - 1
        else i
        for index, i in enumerate(intervals)
    ]


def interval_sets() -> dict[str, list[Interval]]:
    start = SUMMARY_START_MS
    clean = chained(steady_ibis(110, 127), start)
    return {
        "none": [],
        "clean": clean,
        "three_minutes": chained(steady_ibis(260, 131), start),
        "short": chained(steady_ibis(50, 137), start),
        "alternans": chained(steady_ibis(110, 139, alternans_ms=25.0), start),
        "rejected": flagged(clean, 4, "motion"),
        "edged": [
            *clean[:-3],
            *(Interval(i.start_ms, i.end_ms, "edge") for i in clean[-3:]),
        ],
        "holed": [i for index, i in enumerate(clean) if index != 60],
        "slow": chained([1_450.0] * 45, start),
    }


def summary_cases(sets: dict[str, list[Interval]]) -> list[SummaryCase]:
    start = SUMMARY_START_MS
    end = {name: intervals[-1].end_ms for name, intervals in sets.items() if intervals}
    clean_end = end["clean"]
    clear = check_run(start, clean_end, 9.0)
    return [
        SummaryCase("clean", "clean", clean_end, clear),
        SummaryCase(
            "three_minutes",
            "three_minutes",
            end["three_minutes"],
            check_run(start, end["three_minutes"], 8.0),
            EarlierIntervals(settled=40, accepted=31),
        ),
        SummaryCase(
            "too_short", "short", end["short"], check_run(start, end["short"], 9.0)
        ),
        SummaryCase("stale", "clean", clean_end + STALE_MS + 1.0, clear),
        SummaryCase(
            "alternans",
            "alternans",
            end["alternans"],
            check_run(start, end["alternans"], 9.0),
        ),
        SummaryCase("rejected", "rejected", clean_end, clear),
        SummaryCase("edged", "edged", clean_end, clear),
        SummaryCase("holed", "holed", clean_end, clear),
        SummaryCase(
            "under_reading_floor", "clean", clean_end, check_run(start, clean_end, 1.5)
        ),
        SummaryCase("too_weak", "none", clean_end, check_run(start, clean_end, -2.0)),
        SummaryCase(
            "unmeasured", "none", clean_end, check_run(start, clean_end, -math.inf)
        ),
        SummaryCase(
            "doubled", "none", clean_end, check_run(start, clean_end, 9.0, doubled=True)
        ),
        SummaryCase(
            "faint_with_clear_share",
            "none",
            clean_end,
            check_run(start, clean_end, 1.5, 1.5, 1.5, 9.0, 9.0),
        ),
        SummaryCase(
            "faint_after_reading",
            "none",
            clean_end,
            check_run(start, clean_end, 1.5),
            had_reading=True,
        ),
        SummaryCase("no_checks", "none", clean_end, CheckRun(start, 0, (9.0,))),
        SummaryCase(
            "under_minute_floor",
            "slow",
            end["slow"],
            check_run(start, end["slow"], 9.0),
        ),
    ]


def check_run_golden(run: CheckRun) -> dict[str, Json]:
    return {
        "firstMs": run.first_ms,
        "stepMs": CHECK_STEP_MS,
        "count": run.count,
        "snrCycleDb": numbers(run.snr_cycle_db),
        "doubled": run.doubled,
    }


def summary_case_golden(
    case: SummaryCase, sets: dict[str, list[Interval]]
) -> dict[str, Json]:
    intervals = sets[case.interval_set]
    checks = case.checks.checks()
    summary = summarise(intervals, case.newest_ms, checks, case.earlier)
    reading = hrv_reading(intervals, case.newest_ms, checks)
    return {
        "name": case.name,
        "intervalSet": case.interval_set,
        "newestMs": case.newest_ms,
        "checks": check_run_golden(case.checks),
        "earlier": {"settled": case.earlier.settled, "accepted": case.earlier.accepted},
        "hadReading": case.had_reading,
        "reading": {
            "rmssdMs": optional_number(reading.rmssd_ms),
            "sdnnMs": optional_number(reading.sdnn_ms),
            "windowMs": optional_number(reading.window_ms),
            "acceptedCount": reading.accepted_count,
        },
        "readingWithoutChecks": optional_number(
            hrv_reading(intervals, case.newest_ms).rmssd_ms
        ),
        "summary": summary_golden(summary),
        "minuteSdnns": {
            str(minute): value
            for minute, value in sorted(minute_sdnns(intervals, case.newest_ms).items())
        },
        "acceptedPercent": optional_number(accepted_percent(intervals, case.earlier)),
        "noReading": no_reading_golden(
            decide_no_reading(summary, checks, case.newest_ms, case.had_reading)
        ),
    }


def label_case() -> dict[str, Json]:
    rng = np.random.default_rng(149)
    times = SUMMARY_START_MS + np.cumsum(
        np.round(rng.uniform(28.0, 38.0, 900) * 4.0) / 4.0
    )
    times = np.concatenate((times[:400], times[420:]))
    beats = np.cumsum(
        np.concatenate(([SUMMARY_START_MS + 500.0], steady_ibis(30, 151)))
    )
    beats[12] = beats[11] + 250.0
    beats[20:] += 1_400.0
    moving = np.zeros(times.size, dtype=np.bool_)
    moving[250] = True
    low = np.zeros(times.size, dtype=np.bool_)
    low[600] = True
    stable_until_ms = float(times[-1]) - EDGE_MS
    intervals = label_intervals(
        beats,
        sample_times_ms=times,
        moving=moving,
        low_quality=low,
        stable_until_ms=stable_until_ms,
    )
    return {
        "beatsMs": numbers(beats),
        "sampleTimesMs": numbers(times),
        "moving": np.flatnonzero(moving).tolist(),
        "lowQuality": np.flatnonzero(low).tolist(),
        "stableUntilMs": stable_until_ms,
        "intervals": [interval_row(i) for i in intervals],
    }


def summary_stage() -> dict[str, Json]:
    sets = interval_sets()
    return {
        "intervalSets": {
            name: [interval_row(i) for i in intervals]
            for name, intervals in sets.items()
        },
        "summaries": [summary_case_golden(case, sets) for case in summary_cases(sets)],
    }


def alternation_gate(name: str, intervals: list[Interval]) -> dict[str, Json]:
    newest_end_ms = max(i.end_ms for i in intervals)
    blocks: dict[int, list[tuple[int, Sequence[Interval]]]] = {}
    for k, run in numbered_runs(intervals, 3):
        key = int((newest_end_ms - run[-1].end_ms) // BLOCK_MS)
        blocks.setdefault(key, []).append((k, run))
    details = []
    for key in sorted(blocks):
        runs = blocks[key]
        starts = np.array([k for k, _ in runs])
        ibis = np.array([[i.ibi_ms for i in run] for _, run in runs])
        values = alternation_values(starts, ibis)
        details.append(
            {
                "block": key,
                "runs": int(starts.size),
                "mean": float(values.mean()),
                "error": alternation_error(values) if values.size > 1 else None,
                "limit": tabled_limit(values.size),
                "swings": swings_back_and_forth(starts, ibis),
            }
        )
    return {
        "name": name,
        "intervals": [interval_row(i) for i in intervals],
        "blocks": details,
        "alternates": alternates(intervals),
        "reading": optional_number(hrv_reading(intervals).rmssd_ms),
    }


def alternation_gate_stage() -> list[dict[str, Json]]:
    start = SUMMARY_START_MS
    return [
        alternation_gate(
            "strong", chained(steady_ibis(80, 157, alternans_ms=25.0), start)
        ),
        alternation_gate(
            "mild", chained(steady_ibis(80, 163, alternans_ms=3.0), start)
        ),
    ]


def reply_rounding_cases() -> list[Summary]:
    return [
        Summary(
            bpm=72.25,
            rmssd_ms=41.65,
            sdnn_ms=0.15,
            count=60,
            accepted_percent=97.5,
            bpm_low=71.05,
            bpm_high=73.45,
        ),
        Summary(
            bpm=72.75,
            rmssd_ms=math.inf,
            sdnn_ms=math.nan,
            count=3,
            accepted_percent=None,
            bpm_low=math.inf,
            bpm_high=74.0,
        ),
        Summary(
            bpm=64.35,
            rmssd_ms=None,
            sdnn_ms=None,
            count=40,
            accepted_percent=50.0,
            basis="rhythm",
        ),
    ]


def py_rounding_stage() -> dict[str, Json]:
    return {
        "roundOnePlace": [[x, round(x, 1)] for x in ROUNDING_TIES],
        "roundWhole": [[k + 0.5, round(k + 0.5)] for k in HALF_STEPS],
        "floorDivision": [[a, b, a // b] for a, b in FLOOR_DIVISIONS],
        "sum": [[list(values), sum(values)] for values in CANCELLING_SUMS],
        "rounded": [
            [x, rounded(finite(x), BPM_PLACES)] for x in (*ROUNDING_TIES, None)
        ],
        "replies": [
            {
                "summary": summary_golden(summary),
                "reply": hrv_message(1_000, summary, None),
            }
            for summary in reply_rounding_cases()
        ],
    }


def labels_stage() -> dict[str, Json]:
    return {
        "labels": label_case(),
        "alternation": alternation_stage(),
        "alternationGate": alternation_gate_stage(),
    }


def lock_gap_columns() -> dict[str, list[Json]]:
    face = harmonic_face(
        110.0, FAST_HARMONIC_RATIO, FACE_SNR_DB, LOCK_GAP_SEED, LOCK_GAP_FACE_S
    )
    plans = without_frames(
        recording_plans(face.recording), LOCK_GAP_AT_S, LOCK_GAP_AT_S + LOCK_GAP_S
    )
    case = HrvCase(name="lock_gap", description="", plans=plans, truth=None)
    columns: dict[str, list[Json]] = {
        key: [] for key in ("captureMs", "face", "moved", *REGION_NAMES)
    }
    for outcome in joined_frames(case):
        columns["captureMs"].append(outcome.plan.capture_ms)
        columns["face"].append(outcome.plan.face)
        columns["moved"].append(outcome.moved)
        for name in REGION_NAMES:
            mean = outcome.means[name]
            columns[name].append(None if mean is None else [float(v) for v in mean])
    return columns


def lock_gap_check(golden: dict[str, Json], seconds: float) -> dict[str, Json]:
    indices = window_frames(golden, seconds, ANALYSIS_MS)
    times, colours = window_arrays(golden, indices)
    segment = segment_beats(times, colours, FS_HZ)[-1]
    lock_indices = window_frames(golden, seconds, LOCK_BUFFER_MS)
    lock_times, lock_colours = window_arrays(golden, lock_indices)
    newest_ms = float(lock_times[-1])
    inside = lock_times >= newest_ms - LOCK_SPAN_MS
    span = lock_times[inside]
    return {
        "seconds": seconds,
        "frames": [indices[0], indices[-1]],
        "lockFrames": [lock_indices[0], lock_indices[-1]],
        "segment": segment_golden(segment),
        "rateHz": segment.rate_hz,
        "startsLateMs": float(span[0]) - (newest_ms - LOCK_SPAN_MS),
        "widestStepMs": float(np.max(np.diff(span))),
        "holdsTrueRate": holds_true_rate(
            lock_times, lock_colours, segment.rate_hz, FS_HZ
        ),
        "lock": minute_lock(lock_times, lock_colours, segment.rate_hz),
    }


def lock_gap_stage() -> dict[str, Json]:
    columns = lock_gap_columns()
    golden = {"frames": columns}
    return {
        "description": (
            "A 110 BPM face with no frames for 2 s at 30 s: the minute buffer that"
            " holds the gap cannot release the guess, the one a minute after it can."
        ),
        "frames": encoded_frames(columns, 0, len(columns["captureMs"])),
        "checks": [lock_gap_check(golden, seconds) for seconds in LOCK_GAP_CHECKS_S],
    }


def sampled_frames(golden: dict[str, Json]) -> list[int]:
    frames = golden["frames"]
    sampled: list[int] = []
    newest: float | None = None
    for index, capture_ms in enumerate(frames["captureMs"]):
        if any(frames[name][index] is None for name in REGION_NAMES):
            continue
        if newest is not None and capture_ms <= newest:
            continue
        newest = capture_ms
        sampled.append(index)
    return sampled


def window_frames(golden: dict[str, Json], seconds: float, span_ms: float) -> list[int]:
    sampled = sampled_frames(golden)
    frames = golden["frames"]
    first_ms = frames["captureMs"][0]
    newest = next(
        i for i in sampled if frames["captureMs"][i] - first_ms >= seconds * 1000.0
    )
    newest_ms = frames["captureMs"][newest]
    return [
        i for i in sampled if newest_ms - span_ms <= frames["captureMs"][i] <= newest_ms
    ]


def window_arrays(
    golden: dict[str, Json], indices: Sequence[int]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    frames = golden["frames"]
    times = np.array([frames["captureMs"][i] for i in indices], dtype=np.float64)
    colours = np.array(
        [[c for name in REGION_NAMES for c in frames[name][i]] for i in indices],
        dtype=np.float64,
    )
    return times, colours


def segment_golden(segment: Any) -> dict[str, Json]:
    return {
        "firstMs": encoded_number(segment.first_ms),
        "lastMs": encoded_number(segment.last_ms),
        "beatsMs": numbers(segment.beats_ms),
        "periodMs": segment.period_ms,
        "snrDb": encoded_number(segment.snr_db),
        "doubled": segment.doubled,
        "unverified": segment.unverified,
        "regionSnrsDb": numbers(segment.region_snrs_db),
        "heldBeatsMs": numbers(segment.held_beats_ms),
    }


def minute_lock(
    times: NDArray[np.float64], colours: NDArray[np.float64], rate_hz: float
) -> float | None:
    newest_ms = float(times[-1])
    if newest_ms - float(times[0]) < LOCK_SPAN_MS:
        return None
    inside = times >= newest_ms - LOCK_SPAN_MS
    pulses = region_pulses(times[inside], colours[inside], FS_HZ)
    if pulses is None:
        return None
    return phase_lock(
        agreeing_regions(pulses[1], rate_hz, FS_HZ),
        FS_HZ,
        rate_hz,
        harmonic_half_width_hz=LOCK_HARMONIC_HALF_WIDTH_HZ,
        half_rate_half_width_hz=LOCK_HALF_RATE_HALF_WIDTH_HZ,
    )


def window_golden(name: str, golden: dict[str, Json]) -> dict[str, Json]:
    pick = WINDOW_PICKS[name]
    indices = window_frames(golden, pick.seconds, ANALYSIS_MS)
    times, colours = window_arrays(golden, indices)
    pulses = region_pulses(times, colours, FS_HZ)
    if pulses is None:
        raise ValueError(f"The {name} window has a flat region pulse.")
    grid, regions = pulses
    first_rate = beat_rate_hz(regions, FS_HZ)
    kept = agreeing_mask(regions, first_rate, FS_HZ)
    agreeing = regions[kept]
    guess = rate_with_estimate(agreeing, FS_HZ)
    rate_hz = guess.rate_hz
    snrs = region_snrs_db(regions, first_rate, FS_HZ)
    weights = region_weights(snrs)
    shares = kept_shares(weights, kept)
    pulse = timing_pulse(agreeing, shares, rate_hz, FS_HZ)
    blood = pulse.mean() - pulse
    period = FS_HZ / rate_hz
    peaks = guide_peaks(rate_band(blood, rate_hz, FS_HZ), rate_hz, FS_HZ)
    midpoints = upstroke_midpoints(grid, blood, peaks, period)
    matches = matches_template(grid, blood, midpoints, period)
    beats = rate_guided_beats(grid, pulse, rate_hz, FS_HZ)
    lock_indices = window_frames(golden, pick.seconds, LOCK_BUFFER_MS)
    lock_times, lock_colours = window_arrays(golden, lock_indices)
    segments = segment_beats(times, colours, FS_HZ, weights=weights)
    return {
        "name": name,
        "case": pick.case,
        "frames": [indices[0], indices[-1]],
        "lockFrames": [lock_indices[0], lock_indices[-1]],
        "fsHz": FS_HZ,
        "gridMs": [float(grid[0]), float(grid[-1]), int(grid.size)],
        "firstRateHz": first_rate,
        "agreeing": kept.tolist(),
        "rateHz": rate_hz,
        "halfInSearch": guess.half_in_search,
        "doubled": guess.doubled,
        "subharmonicRatio": None
        if guess.estimate is None
        else guess.estimate.subharmonic_ratio,
        "snrDb": encoded_number(cross_region_snr_db(agreeing, rate_hz, FS_HZ)),
        "regionSnrsDb": numbers(snrs),
        "weights": numbers(weights),
        "shares": numbers(shares),
        "beatBandEdgeHz": beat_band_edge_hz(rate_hz),
        "timingPulse": numbers(pulse),
        "guidePeaks": peaks.tolist(),
        "midpointsMs": numbers(midpoints),
        "matches": matches.tolist(),
        "beatsMs": numbers(beats),
        "holdsTrueRate": holds_true_rate(lock_times, lock_colours, rate_hz, FS_HZ),
        "lock": minute_lock(lock_times, lock_colours, rate_hz),
        "segments": [segment_golden(segment) for segment in segments],
    }


def windows_stage(trackers: Sequence[dict[str, Json]]) -> list[dict[str, Json]]:
    by_name = {golden["name"]: golden for golden in trackers}
    return [
        window_golden(name, by_name[pick.case]) for name, pick in WINDOW_PICKS.items()
    ]


GOOD_COLOUR = [150.0, 118.0, 102.0]


def fault_goldens() -> list[dict[str, Json]]:
    good = dict.fromkeys(REGION_NAMES, GOOD_COLOUR)
    pulses = [[1.0, 2.0, 3.0, 2.0], [2.0, 1.0, 3.0, 1.0]]
    return [
        {"call": "HrvTracker", "args": {"fsHz": 0.0}},
        {"call": "HrvTracker", "args": {"fsHz": NAN}},
        {"call": "HrvTracker", "args": {"fsHz": 9.0}},
        {"call": "HrvTracker.add", "args": {"timestampMs": NAN, "regions": good}},
        {
            "call": "HrvTracker.add",
            "args": {
                "timestampMs": NAN,
                "regions": {**good, "forehead": [NAN, 1.0, 1.0]},
            },
        },
        {
            "call": "HrvTracker.add",
            "args": {
                "timestampMs": 1000.0,
                "regions": {**good, "left_cheek": [1.0, INFINITY, 1.0]},
            },
        },
        {"call": "LiveHrv.add", "args": {"timestampMs": INFINITY, "regions": None}},
        {
            "call": "LiveHrv.add",
            "args": {
                "timestampMs": 1000.0,
                "regions": {**good, "right_cheek": [1.0, 1.0]},
            },
        },
        {"call": "beat_band", "args": {"values": [1.0, 2.0, 3.0], "rateHz": 0.0}},
        {"call": "beat_band", "args": {"values": [1.0, 2.0, 3.0], "rateHz": 4.2}},
        {"call": "beat_band", "args": {"values": [1.0, NAN, 3.0], "rateHz": 1.2}},
        {"call": "beat_band", "args": {"values": [1.0, 2.0, 3.0], "rateHz": NAN}},
        {
            "call": "rate_guided_beats",
            "args": {
                "timestampsMs": [0.0, 33.0, 66.0],
                "pulse": [1.0, NAN, 2.0],
                "rateHz": 1.2,
            },
        },
        {
            "call": "rate_guided_beats",
            "args": {
                "timestampsMs": [0.0, NAN, 66.0],
                "pulse": [1.0, 2.0, 3.0],
                "rateHz": INFINITY,
            },
        },
        {"call": "region_weights", "args": {"snrsDb": []}},
        {"call": "region_weights", "args": {"snrsDb": [1.0, NAN, 2.0]}},
        {
            "call": "timing_pulse",
            "args": {"regions": pulses, "weights": [1.0], "rateHz": 1.2},
        },
        {
            "call": "timing_pulse",
            "args": {"regions": pulses, "weights": [0.0, 0.0], "rateHz": 1.2},
        },
        {
            "call": "timing_pulse",
            "args": {"regions": pulses, "weights": [1.0, -1.0], "rateHz": 1.2},
        },
        {
            "call": "timing_pulse",
            "args": {"regions": [[1.0, NAN]], "weights": [1.0, 1.0], "rateHz": 1.2},
        },
        {
            "call": "timing_pulse",
            "args": {"regions": pulses, "weights": [1.0, 1.0], "rateHz": 9.0},
        },
        {
            "call": "label_intervals",
            "args": {
                "beatsMs": [0.0, 800.0],
                "sampleTimesMs": [0.0, 33.0],
                "moving": [False],
                "lowQuality": [False, False],
                "stableUntilMs": 0.0,
            },
        },
        {
            "call": "label_intervals",
            "args": {
                "beatsMs": [0.0, NAN],
                "sampleTimesMs": [0.0, 33.0],
                "moving": [False, False],
                "lowQuality": [False],
                "stableUntilMs": 0.0,
            },
        },
        {
            "call": "label_intervals",
            "args": {
                "beatsMs": [0.0, 800.0],
                "sampleTimesMs": [0.0, 33.0],
                "moving": [False, False],
                "lowQuality": [False, False],
                "stableUntilMs": INFINITY,
            },
        },
        {"call": "phase_lock", "args": {"pulses": pulses, "fsHz": 30.0, "rateHz": 2.0}},
        {"call": "phase_lock", "args": {"pulses": [], "fsHz": 30.0, "rateHz": 2.0}},
        {
            "call": "phase_lock",
            "args": {"pulses": [[1.0, NAN]], "fsHz": 0.0, "rateHz": 2.0},
        },
        {
            "call": "phase_lock",
            "args": {"pulses": [[0.5] * 200], "fsHz": 30.0, "rateHz": 0.4},
        },
        {
            "call": "phase_lock",
            "args": {"pulses": [[0.5] * 200], "fsHz": 30.0, "rateHz": 28.0},
        },
        {"call": "hrv_reading", "args": {"newestMs": NAN}},
        {"call": "highpass", "args": {"values": [1.0, 2.0], "cutoffHz": 15.0}},
        {"call": "highpass", "args": {"values": [1.0, 2.0], "cutoffHz": 0.0}},
        {
            "call": "bandpass",
            "args": {"values": [1.0, 2.0], "lowHz": 2.0, "highHz": 1.0},
        },
    ]


def decoded(value: Json) -> Json:
    if isinstance(value, str) and value in {NAN, INFINITY, MINUS_INFINITY}:
        return decoded_number(value)
    if isinstance(value, list):
        return [decoded(item) for item in value]
    if isinstance(value, dict):
        return {key: decoded(item) for key, item in value.items()}
    return value


def region_colours(regions: dict[str, Json]) -> RegionColours:
    return RegionColours(
        forehead=tuple(regions["forehead"]),
        left_cheek=tuple(regions["left_cheek"]),
        right_cheek=tuple(regions["right_cheek"]),
    )


def call_fault(fault: dict[str, Json]) -> None:
    args = decoded(fault["args"])
    call = fault["call"]
    if call == "HrvTracker":
        HrvTracker(fs_hz=args["fsHz"])
    elif call == "HrvTracker.add":
        HrvTracker().add(args["timestampMs"], region_colours(args["regions"]))
    elif call == "LiveHrv.add":
        regions = args["regions"]
        LiveHrv().add(
            args["timestampMs"], None if regions is None else region_colours(regions)
        )
    elif call == "beat_band":
        beat_band(np.array(args["values"]), args["rateHz"], FS_HZ)
    elif call == "rate_guided_beats":
        rate_guided_beats(
            np.array(args["timestampsMs"]),
            np.array(args["pulse"]),
            args["rateHz"],
            FS_HZ,
        )
    elif call == "region_weights":
        region_weights(np.array(args["snrsDb"], dtype=np.float64))
    elif call == "timing_pulse":
        timing_pulse(
            np.array(args["regions"]), np.array(args["weights"]), args["rateHz"], FS_HZ
        )
    elif call == "label_intervals":
        label_intervals(
            np.array(args["beatsMs"]),
            sample_times_ms=np.array(args["sampleTimesMs"]),
            moving=np.array(args["moving"], dtype=np.bool_),
            low_quality=np.array(args["lowQuality"], dtype=np.bool_),
            stable_until_ms=args["stableUntilMs"],
        )
    elif call == "phase_lock":
        phase_lock(
            np.array(args["pulses"], dtype=np.float64),
            args["fsHz"],
            args["rateHz"],
            harmonic_half_width_hz=LOCK_HARMONIC_HALF_WIDTH_HZ,
            half_rate_half_width_hz=LOCK_HALF_RATE_HALF_WIDTH_HZ,
        )
    elif call == "hrv_reading":
        hrv_reading([], args["newestMs"])
    elif call == "highpass":
        zero_phase(np.array(args["values"]), highpass_sections(FS_HZ, args["cutoffHz"]))
    elif call == "bandpass":
        zero_phase(
            np.array(args["values"]),
            bandpass_sections(FS_HZ, args["lowHz"], args["highHz"]),
        )
    else:
        raise ValueError(f"Unknown fault call {call!r}.")


def fault_code(fault: dict[str, Json]) -> str | None:
    try:
        call_fault(fault)
    except SignalError as error:
        return error.code
    return None


def coded_faults() -> list[dict[str, Json]]:
    return [{**fault, "code": fault_code(fault)} for fault in fault_goldens()]


def constants_golden() -> dict[str, Json]:
    return {
        "fsHz": FS_HZ,
        "readingIntervalMs": READING_INTERVAL_MS,
        "updateIntervalMs": UPDATE_INTERVAL_MS,
        "maxGapMs": MAX_GAP_MS,
        "maxInputFps": MAX_INPUT_FPS,
        "countedAfterMs": COUNTED_AFTER_MS,
        "sampleHoleMs": SAMPLE_HOLE_MS,
        "summarySpanMs": SUMMARY_SPAN_MS,
        "summaryMinAcceptedMs": SUMMARY_MIN_ACCEPTED_MS,
        "minMinuteIntervals": MIN_MINUTE_INTERVALS,
        "weakWindowShare": WEAK_WINDOW_SHARE,
        "windowMs": WINDOW_MS,
        "minAcceptedMs": MIN_ACCEPTED_MS,
        "maxRejectedShare": MAX_REJECTED_SHARE,
        "analysisMs": ANALYSIS_MS,
        "edgeMs": EDGE_MS,
        "sameBeatMs": SAME_BEAT_MS,
        "staleMs": STALE_MS,
        "blockMs": BLOCK_MS,
        "minBlockRuns": MIN_BLOCK_RUNS,
        "minAlternationMs": MIN_ALTERNATION_MS,
        "alternationAlpha": ALTERNATION_ALPHA,
        "jitterDfDivisor": JITTER_DF_DIVISOR,
        "pairedVarianceScale": PAIRED_VARIANCE_SCALE,
        "minSegmentMs": MIN_SEGMENT_MS,
        "minRegionCorrelation": MIN_REGION_CORRELATION,
        "minKeptRegions": MIN_KEPT_REGIONS,
        "halfRateShare": HALF_RATE_SHARE,
        "plausiblePeriodShares": list(PLAUSIBLE_PERIOD_SHARES),
        "readingFloorDb": READING_FLOOR_DB,
        "staleWeightsMs": STALE_WEIGHTS_MS,
        "doubledLockLimit": DOUBLED_LOCK_LIMIT,
        "lockHarmonicHalfWidthHz": LOCK_HARMONIC_HALF_WIDTH_HZ,
        "lockHalfRateHalfWidthHz": LOCK_HALF_RATE_HALF_WIDTH_HZ,
        "lockSpanMs": LOCK_SPAN_MS,
        "lockBufferMs": LOCK_BUFFER_MS,
        "fullSubharmonicLimit": FULL_SUBHARMONIC_LIMIT,
        "minIbiMs": MIN_IBI_MS,
        "maxIbiMs": MAX_IBI_MS,
        "offMedianShare": OFF_MEDIAN_SHARE,
        "medianSpan": MEDIAN_SPAN,
        "flagGuardMs": FLAG_GUARD_MS,
        "snrFloorDb": SNR_FLOOR_DB,
        "beatSpacingShare": BEAT_SPACING_SHARE,
        "guideHalfWidthHz": GUIDE_HALF_WIDTH_HZ,
        "guideFloorHz": GUIDE_FLOOR_HZ,
        "rateBandOrder": RATE_BAND_ORDER,
        "highestRateHz": HIGHEST_RATE_HZ,
        "apexReachShare": APEX_REACH_SHARE,
        "footReachShare": FOOT_REACH_SHARE,
        "templateLeadShare": TEMPLATE_LEAD_SHARE,
        "minTemplateCorrelation": MIN_TEMPLATE_CORRELATION,
        "minTemplateBeats": MIN_TEMPLATE_BEATS,
        "minSnrCycles": MIN_SNR_CYCLES,
        "beatBandLowShare": BEAT_BAND_LOW_SHARE,
        "beatBandOrder": BEAT_BAND_ORDER,
        "breathingSidebandHz": BREATHING_SIDEBAND_HZ,
        "regionWeightFloor": REGION_WEIGHT_FLOOR,
        "weightSnrLimitDb": WEIGHT_SNR_LIMIT_DB,
        "phaseLockEdgeS": PHASE_LOCK_EDGE_S,
        "phaseLockOrder": PHASE_LOCK_ORDER,
        "phaseLockNyquistShare": PHASE_LOCK_NYQUIST_SHARE,
        "minMinuteBpm": MIN_MINUTE_BPM,
        "breathBeats": BREATH_BEATS,
        "resamples": RESAMPLES,
        "rangeSeed": RANGE_SEED,
        "percentiles": list(PERCENTILES),
        "bpmPlaces": BPM_PLACES,
        "hrvPlaces": HRV_PLACES,
    }


def case_goldens() -> list[dict[str, Json]]:
    return [run_case(hrv_case(name)) for name in CASE_NAMES]


STAGE_BUILDERS: dict[str, Callable[[], Json]] = {
    "designs": design_stage,
    "zeroPhase": zero_phase_stage,
    "fft": fft_stage,
    "hilbert": long_hilbert_stage,
    "locks": lock_stage,
    "peaks": peaks_stage,
    "median": median_stage,
    "tTable": t_table,
    "random": random_stage,
    "bootstrap": bootstrap_stage,
    "summary": summary_stage,
    "labels": labels_stage,
    "lockGap": lock_gap_stage,
    "pyRounding": py_rounding_stage,
    "boundedRejection": bounded_rejection_stage,
}
STAGE_NAMES = tuple(STAGE_BUILDERS)


def build_goldens() -> dict[str, Json]:
    cases = case_goldens()
    return {
        "schema": SCHEMA_VERSION,
        "generator": GENERATOR_PATH,
        "constants": constants_golden(),
        "faults": coded_faults(),
        "comparison": COMPARISON_RULES,
        "stages": {name: builder() for name, builder in STAGE_BUILDERS.items()},
        "windows": windows_stage(cases),
        "cases": cases,
    }


def compact(value: Json) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def is_scalar(value: Json) -> bool:
    return not isinstance(value, list | dict)


def laid_out(value: Json) -> str:
    text = compact(value)
    if len(text) <= INLINE_LIMIT:
        return text
    if isinstance(value, dict):
        items = [f"{compact(key)}:{laid_out(item)}" for key, item in value.items()]
        return "{\n" + ",\n".join(items) + "\n}"
    if isinstance(value, list) and all(is_scalar(item) for item in value):
        lines = [
            ",".join(compact(item) for item in value[start : start + LINE_ITEMS])
            for start in range(0, len(value), LINE_ITEMS)
        ]
        return "[\n" + ",\n".join(lines) + "\n]"
    if isinstance(value, list):
        return "[\n" + ",\n".join(laid_out(item) for item in value) + "\n]"
    return text


def file_text(value: Json) -> str:
    return laid_out(value) + "\n"


def case_files(
    case: dict[str, Json],
    prefix: str = GOLDENS_PREFIX,
    frame_chunk: int = FRAME_CHUNK,
) -> tuple[dict[str, str], dict[str, Json]]:
    name = case["name"]
    columns = case["frames"]
    total = len(columns["captureMs"])
    files: dict[str, str] = {}
    frame_files: list[str] = []
    for part, start in enumerate(range(0, total, frame_chunk), 1):
        file_name = f"{prefix}_{name}_frames_{part}.json"
        files[file_name] = file_text(
            {
                "name": name,
                **encoded_frames(columns, start, min(start + frame_chunk, total)),
            }
        )
        frame_files.append(file_name)
    update_files: list[str] = []
    updates = case["updates"]
    for part, start in enumerate(range(0, len(updates), UPDATE_CHUNK), 1):
        file_name = f"{prefix}_{name}_updates_{part}.json"
        files[file_name] = file_text(
            {
                "name": name,
                "firstUpdate": start,
                "updates": updates[start : start + UPDATE_CHUNK],
            }
        )
        update_files.append(file_name)
    entry = {
        "name": name,
        "description": case["description"],
        "truth": case["truth"],
        "countedFromMs": case["countedFromMs"],
        "frames": frame_files,
        "updates": update_files,
    }
    return files, entry


def golden_files(goldens: dict[str, Json]) -> dict[str, str]:
    files: dict[str, str] = {}
    stage_files: dict[str, str] = {}
    for name, stage in goldens["stages"].items():
        file_name = f"{GOLDENS_PREFIX}_stage_{name}.json"
        files[file_name] = file_text(stage)
        stage_files[name] = file_name
    window_files: list[str] = []
    for window in goldens["windows"]:
        file_name = f"{GOLDENS_PREFIX}_window_{window['name']}.json"
        files[file_name] = file_text(window)
        window_files.append(file_name)
    entries = []
    for case in goldens["cases"]:
        written, entry = case_files(case)
        files.update(written)
        entries.append(entry)
    index = {
        "schema": goldens["schema"],
        "generator": goldens["generator"],
        "constants": goldens["constants"],
        "faults": goldens["faults"],
        "comparison": goldens["comparison"],
        "parts": {"stages": stage_files, "windows": window_files, "cases": entries},
    }
    files[f"{GOLDENS_PREFIX}.json"] = file_text(index)
    return files


def read_fixture(file_name: str) -> Json:
    return json.loads((FIXTURES / file_name).read_text(encoding="utf-8"))


def assembled_case(entry: dict[str, Json]) -> dict[str, Json]:
    chunks = [read_fixture(file_name) for file_name in entry["frames"]]
    updates = [
        update
        for file_name in entry["updates"]
        for update in read_fixture(file_name)["updates"]
    ]
    return {
        "name": entry["name"],
        "description": entry["description"],
        "truth": entry["truth"],
        "countedFromMs": entry["countedFromMs"],
        "frames": decoded_case_frames(chunks),
        "updates": updates,
    }


def load_hrv_goldens() -> dict[str, Json]:
    index = read_fixture(f"{GOLDENS_PREFIX}.json")
    parts = index.pop("parts")
    return {
        **index,
        "stages": {name: read_fixture(file) for name, file in parts["stages"].items()},
        "windows": [read_fixture(file) for file in parts["windows"]],
        "cases": [assembled_case(entry) for entry in parts["cases"]],
    }


def listed_files(prefix: str = GOLDENS_PREFIX) -> list[str]:
    parts = read_fixture(f"{prefix}.json")["parts"]
    listed = [
        f"{prefix}.json",
        *parts.get("stages", {}).values(),
        *parts.get("windows", []),
    ]
    for entry in parts["cases"]:
        listed += [*entry["frames"], *entry["updates"]]
    return listed


def files_on_disk(prefix: str = GOLDENS_PREFIX) -> list[str]:
    return sorted(
        path.name
        for path in FIXTURES.iterdir()
        if path.name == f"{prefix}.json" or path.name.startswith(f"{prefix}_")
    )


def recording_frames(recording: Path) -> list[dict[str, Json]]:
    data = json.loads(recording.read_text(encoding="utf-8"))
    rows = {row[0]: row for row in data["skinRegions"]}
    frames = []
    for capture_ms in data["sentFrames"]:
        row = rows.get(capture_ms)
        frames.append(
            {
                "captureMs": capture_ms,
                "face": row is not None,
                "moving": bool(row[1]) if row is not None else False,
                "means": dict(zip(REGION_NAMES, row[2:], strict=True))
                if row is not None
                else dict.fromkeys(REGION_NAMES),
            }
        )
    return frames


def clip_case(frames: Sequence[dict[str, Json]]) -> HrvCase:
    plans: list[FramePlan] = []
    offset = (0, 0)
    for frame in frames:
        if frame["moving"]:
            offset = (offset[0] + SHIFT_STEP_PX[0], offset[1] + SHIFT_STEP_PX[1])
        plans.append(
            FramePlan(
                capture_ms=frame["captureMs"],
                colours=np.zeros((len(REGION_NAMES), 3)),
                face=frame["face"],
                lost=tuple(n for n in REGION_NAMES if frame["means"][n] is None),
                offset=offset,
            )
        )
    return HrvCase(
        name=CLIP_CASE_NAME,
        description=CLIP_DESCRIPTION,
        plans=plans,
        truth=None,
        recorded_means=tuple(
            {
                name: None if mean is None else tuple(mean)
                for name, mean in frame["means"].items()
            }
            for frame in frames
        ),
    )


def clip_golden(frames: Sequence[dict[str, Json]]) -> dict[str, Json]:
    golden = run_case(clip_case(frames))
    recorded_moving = [bool(f["moving"]) for f in frames if f["face"]]
    gate_moving = [
        moved
        for moved, face in zip(
            golden["frames"]["moved"], golden["frames"]["face"], strict=True
        )
        if face
    ]
    if gate_moving != recorded_moving:
        raise ValueError(
            "The motion gate on the planned clip faces disagrees with the recorded"
            " moving flags."
        )
    return golden


def clip_frames(golden: dict[str, Json]) -> list[dict[str, Json]]:
    columns = golden["frames"]
    return [
        {
            "captureMs": capture_ms,
            "face": columns["face"][index],
            "moving": columns["moved"][index],
            "means": {name: columns[name][index] for name in REGION_NAMES},
        }
        for index, capture_ms in enumerate(columns["captureMs"])
    ]


def clip_files(golden: dict[str, Json]) -> dict[str, str]:
    files, entry = case_files(golden, CLIP_PREFIX)
    index = {
        "schema": SCHEMA_VERSION,
        "generator": GENERATOR_PATH,
        "comparison": COMPARISON_RULES,
        "parts": {"cases": [entry]},
    }
    files[f"{CLIP_PREFIX}.json"] = file_text(index)
    return files


def load_hrv_clip_golden() -> dict[str, Json]:
    index = read_fixture(f"{CLIP_PREFIX}.json")
    parts = index.pop("parts")
    return {**index, "cases": [assembled_case(entry) for entry in parts["cases"]]}


def stored_hrv_case(goldens: dict[str, Json], name: str) -> dict[str, Json]:
    return next(case for case in goldens["cases"] if case["name"] == name)


def write_files(files: dict[str, str]) -> None:
    for file_name, text in files.items():
        (FIXTURES / file_name).write_text(text, encoding="utf-8")


def main(arguments: Sequence[str]) -> None:
    if not GENERATOR_SANDBOX.applied:
        raise SystemExit(
            f"{GENERATOR_SANDBOX.code}: {GENERATOR_SANDBOX.reason}"
            " Run the generator on macOS, where the loopback-only sandbox applies."
        )
    frames = (
        recording_frames(Path(arguments[0]))
        if arguments
        else clip_frames(load_hrv_clip_golden()["cases"][0])
    )
    write_files(golden_files(build_goldens()))
    write_files(clip_files(clip_golden(frames)))


if __name__ == "__main__":
    main(sys.argv[1:])
