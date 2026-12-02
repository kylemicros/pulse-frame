from pulse_frame.platform.sandbox import apply_loopback_sandbox

GENERATOR_SANDBOX = apply_loopback_sandbox()

import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
from collections.abc import Callable, Generator, Sequence  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from dataclasses import dataclass, replace  # noqa: E402
from functools import lru_cache, partial  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402
from unittest import mock  # noqa: E402

import numpy as np  # noqa: E402
from numpy.typing import NDArray  # noqa: E402

from pulse_frame.monitor import processor as processor_module  # noqa: E402
from pulse_frame.monitor.processor import FrameProcessor  # noqa: E402
from pulse_frame.signal.cross import (  # noqa: E402
    FULL_SUBHARMONIC_LIMIT,
    HALF_SUBHARMONIC_LIMIT,
    CrossEstimate,
    band_peak_index,
    estimate_cross_rate,
    is_reliable,
    region_spectra,
    unit_variance,
    whitened_cross_power,
)
from pulse_frame.signal.errors import SignalError  # noqa: E402
from pulse_frame.signal.filters import (  # noqa: E402
    BUTTERWORTH_ORDER,
    PASS_HIGH_HZ,
    PASS_LOW_HZ,
    bandpass,
    bandpass_sections,
    zero_phase_cross_gain,
)
from pulse_frame.signal.pos import pos_pulse  # noqa: E402
from pulse_frame.signal.resample import resample_uniform  # noqa: E402
from pulse_frame.signal.spectrum import SEARCH_HIGH_HZ, SEARCH_LOW_HZ  # noqa: E402
from pulse_frame.signal.tracker import (  # noqa: E402
    MAX_GAP_MS,
    MAX_INPUT_FPS,
    MIN_WINDOW_S,
    POS_WINDOW_S,
    UPDATE_INTERVAL_MS,
    PulseTracker,
    RegionColours,
    gated_reading,
)
from pulse_frame.stream.app import READING_INTERVAL_MS  # noqa: E402
from pulse_frame.vision.landmarks import FaceLandmarks  # noqa: E402
from pulse_frame.vision.motion import (  # noqa: E402
    MOVING_SHARE_OF_FACE_WIDTH,
    REFERENCE_FRAME_MS,
    MotionGate,
)
from pulse_frame.vision.regions import (  # noqa: E402
    FOREHEAD,
    LEFT_CHEEK,
    REGION_NAMES,
    RIGHT_CHEEK,
    named_region_polygons,
    point_landmarks,
    region_mask,
)
from tests.signal.synthetic import Recording, webcam_recording  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
GOLDENS_PREFIX = "pulse_goldens"
CLIP_PREFIX = "pulse_clip_golden"
SPLIT_KEYS = ("stages", "gates", "tracker")
FRAME_CHUNK = 330
INLINE_LIMIT = 2048
FILE_BYTES_LIMIT = 100_000
LONG_RUN_LIMIT = 16_384
RUN_CONTROLS = str.maketrans("", "", "\t\r")
GATE_SAMPLES = 600
GATE_NOISE = 0.3
FLANK_PULSE_BPM = 110.0
FLANK_SLOW_HZ = 0.6
FLANK_SLOW_AMPLITUDE = 2.5
HALVES_STEP_BPM = (90.0, 96.5)
WINDOW_CASE_NAMES = ("rate_54", "rate_90", "rate_150", "no_pulse", "flat_cheek")
CLIP_CASE_NAME = "fake_camera_clip"
CLIP_DESCRIPTION = (
    "Region means and capture times recorded in the built preview from Chromium's"
    " fake camera looping the public domain astronaut fixture; no pulse, so"
    " acquiring until 20 s, then low_quality."
)
SCHEMA_VERSION = 1
GENERATOR_PATH = "backend/tests/pulse_goldens.py"
FS_HZ = 30.0
TRACKER_WINDOW_S = 20.0

IMAGE_WIDTH_PX = 320
IMAGE_HEIGHT_PX = 240
SQUARE_SIDE_PX = 8
SQUARE_PIXELS = SQUARE_SIDE_PX * SQUARE_SIDE_PX
BACKGROUND_LEVEL = 60
FACE_LANDMARK_COUNT = 478
FACE_LEFT_PX = 80.0
FACE_RIGHT_PX = 240.0
FACE_BASELINE_PX = 200.0
SQUARE_ORIGINS_PX = {
    "forehead": (144, 40),
    "left_cheek": (200, 130),
    "right_cheek": (88, 130),
}
OUTLINES = {"forehead": FOREHEAD, "left_cheek": LEFT_CHEEK, "right_cheek": RIGHT_CHEEK}
SHIFT_STEP_PX = (3, 0)
UNUSED_MODEL = Path("planned-faces.task")
SHORT_WAVEFORM_SAMPLES = 120
PIN_REL_TOL = 1e-9
PIN_ABS_TOL = 1e-9
RESIDUE_PEAK = 1e-12
OUT_OF_ORDER_STEP_MS = 20
CHAIN_SECONDS = 3.0
FLAT_CHEEK_RGB = np.array([146.83, 114.27, 99.61])
FLAT_CHEEK_STEP = np.array([-0.000738, -0.000738, -0.000794])
FLAT_CHEEK_STEP_S = 10.0
RESAMPLED_STEP_SHARE = 0.25
LONG_POS_WINDOW_S = 5.0
GAIN_GRID_TENTHS = range(1, 61)
GAIN_FFT_BINS = (0, 20, 137, 300, 546, 819, 1092)
GAIN_FFT_SIZE = 8192
MOTION_POINTS = 8
MOTION_TRACK_NAMES = (
    "still",
    "drift_below_threshold",
    "step_over_threshold",
    "slow_frames_scaled",
    "frame_size_change",
    "repeated_and_backward_times",
    "zero_width_face",
    "point_count_change",
)

type Offset = tuple[int, int]
type Json = Any


@dataclass(frozen=True)
class FramePlan:
    capture_ms: int
    colours: NDArray[np.float64]
    face: bool = True
    lost: tuple[str, ...] = ()
    offset: Offset = (0, 0)


@dataclass(frozen=True)
class TrackerCase:
    name: str
    true_bpm: float | None
    description: str
    plans: list[FramePlan]
    recorded_means: tuple[dict[str, Json], ...] | None = None


class RecordedMeans:
    def __init__(self) -> None:
        self.current: dict[str, Json] = dict.fromkeys(REGION_NAMES)

    def means(
        self, rgb: NDArray[np.uint8], named: dict[str, NDArray[np.float64]]
    ) -> dict[str, Json]:
        return self.current


class PlannedFaces:
    def __init__(self) -> None:
        self.next_face: FaceLandmarks | None = None

    def detect(self, rgb: NDArray[np.uint8], timestamp_ms: int) -> FaceLandmarks | None:
        return self.next_face

    def close(self) -> None:
        self.next_face = None


def square_corners_px(origin: tuple[int, int]) -> list[tuple[float, float]]:
    left, top = origin
    right = left + SQUARE_SIDE_PX - 1
    bottom = top + SQUARE_SIDE_PX - 1
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


@lru_cache(maxsize=1)
def base_points_px() -> NDArray[np.float64]:
    points = np.column_stack(
        (
            np.linspace(FACE_LEFT_PX, FACE_RIGHT_PX, FACE_LANDMARK_COUNT),
            np.full(FACE_LANDMARK_COUNT, FACE_BASELINE_PX),
        )
    )
    for name, outline in OUTLINES.items():
        corners = square_corners_px(SQUARE_ORIGINS_PX[name])
        indices = dict.fromkeys(
            index for point in outline for index in point_landmarks(point)
        )
        for position, index in enumerate(indices):
            points[index] = corners[position % len(corners)]
    return points


def planned_face(offset: Offset, lost: tuple[str, ...]) -> FaceLandmarks:
    scale = np.array([IMAGE_WIDTH_PX, IMAGE_HEIGHT_PX], dtype=np.float64)
    in_frame = np.ones(FACE_LANDMARK_COUNT, dtype=np.bool_)
    for name in lost:
        in_frame[point_landmarks(OUTLINES[name][0])[0]] = False
    return FaceLandmarks(
        points=(base_points_px() + np.array(offset, dtype=np.float64)) / scale,
        width=IMAGE_WIDTH_PX,
        height=IMAGE_HEIGHT_PX,
        in_frame=in_frame,
    )


@lru_cache(maxsize=16)
def region_pixels(offset: Offset) -> dict[str, NDArray[np.intp]]:
    polygons = named_region_polygons(planned_face(offset, ()))
    pixels = {
        name: np.flatnonzero(region_mask(IMAGE_HEIGHT_PX, IMAGE_WIDTH_PX, [polygon]))
        for name, polygon in polygons.items()
    }
    if set(pixels) != set(REGION_NAMES) or any(
        found.size != SQUARE_PIXELS for found in pixels.values()
    ):
        raise ValueError(
            f"The planned face at offset {offset} must give three {SQUARE_PIXELS}"
            " pixel squares so every region mean is a whole number of 64ths."
        )
    return pixels


def frame_image(plan: FramePlan) -> NDArray[np.uint8]:
    rgb = np.full((IMAGE_HEIGHT_PX, IMAGE_WIDTH_PX, 3), BACKGROUND_LEVEL, np.uint8)
    if not plan.face:
        return rgb
    flat = rgb.reshape(-1, 3)
    for name, colour in zip(REGION_NAMES, plan.colours, strict=True):
        pixels = region_pixels(plan.offset)[name]
        for channel, level in enumerate(colour):
            whole = math.floor(level)
            raised = round((level - whole) * pixels.size)
            flat[pixels, channel] = whole
            flat[pixels[:raised], channel] = whole + 1
    return rgb


def recording_plans(recording: Recording) -> list[FramePlan]:
    return [
        FramePlan(capture_ms=round(float(t)), colours=regions)
        for t, regions in zip(recording.timestamps_ms, recording.regions, strict=True)
    ]


def elapsed_s(plans: Sequence[FramePlan], plan: FramePlan) -> float:
    return (plan.capture_ms - plans[0].capture_ms) / 1000.0


def first_index_at(plans: Sequence[FramePlan], seconds: float) -> int:
    return next(i for i, plan in enumerate(plans) if elapsed_s(plans, plan) >= seconds)


def shifted_from(plans: list[FramePlan], seconds: float) -> list[FramePlan]:
    start = first_index_at(plans, seconds)
    return plans[:start] + [
        replace(
            plan,
            offset=(
                plan.offset[0] + SHIFT_STEP_PX[0],
                plan.offset[1] + SHIFT_STEP_PX[1],
            ),
        )
        for plan in plans[start:]
    ]


def changed_between(
    plans: list[FramePlan],
    from_s: float,
    until_s: float,
    change: Callable[[FramePlan], FramePlan | None],
) -> list[FramePlan]:
    changed: list[FramePlan] = []
    for plan in plans:
        inside = from_s <= elapsed_s(plans, plan) < until_s
        kept = change(plan) if inside else plan
        if kept is not None:
            changed.append(kept)
    return changed


def without_face(
    plans: list[FramePlan], from_s: float, until_s: float
) -> list[FramePlan]:
    return changed_between(
        plans, from_s, until_s, lambda plan: replace(plan, face=False)
    )


def with_lost(
    plans: list[FramePlan], from_s: float, until_s: float, names: tuple[str, ...]
) -> list[FramePlan]:
    return changed_between(
        plans, from_s, until_s, lambda plan: replace(plan, lost=names)
    )


def without_frames(
    plans: list[FramePlan], from_s: float, until_s: float
) -> list[FramePlan]:
    return changed_between(plans, from_s, until_s, lambda _plan: None)


def with_repeat(plans: list[FramePlan], seconds: float) -> list[FramePlan]:
    at = first_index_at(plans, seconds)
    return [*plans[: at + 1], plans[at], *plans[at + 1 :]]


def with_out_of_order(plans: list[FramePlan], seconds: float) -> list[FramePlan]:
    at = first_index_at(plans, seconds)
    late = replace(plans[at], capture_ms=plans[at].capture_ms - OUT_OF_ORDER_STEP_MS)
    return [*plans[: at + 1], late, *plans[at + 1 :]]


def rate_case(bpm: float, seed: int) -> TrackerCase:
    return TrackerCase(
        name=f"rate_{bpm:g}",
        true_bpm=bpm,
        description=(
            f"A {bpm:g} BPM pulse with webcam jitter, noise, lighting drift and a"
            " lighting step at 8 s; acquiring until 20 s, then readings."
        ),
        plans=recording_plans(webcam_recording(bpm, seed, duration_s=21.5)),
    )


def no_pulse_case() -> TrackerCase:
    return TrackerCase(
        name="no_pulse",
        true_bpm=None,
        description="Noise and lighting drift with no pulse; never ok.",
        plans=recording_plans(webcam_recording(None, 4001, duration_s=21.5)),
    )


def motion_case() -> TrackerCase:
    plans = recording_plans(webcam_recording(78.0, 7801, duration_s=24.5))
    plans = without_face(plans, 0.0, 0.4)
    plans = with_lost(shifted_from(plans, 0.5), 0.5, 0.55, ("forehead",))
    plans = without_face(plans, 21.5, 21.6)
    plans = with_lost(plans, 21.7, 21.8, ("left_cheek",))
    plans = shifted_from(plans, 23.0)
    return TrackerCase(
        name="motion",
        true_bpm=78.0,
        description=(
            "A 78 BPM pulse. No face for the first 0.4 s, so the tracker's own"
            " once a second estimate runs 0.4 s behind the reading cadence, which"
            " starts at the first frame. At 0.5 s the head moves on a frame without the"
            " forehead, so the motion is latched onto the next sample and holds"
            " low_quality until it leaves the 20 s window. While ok, frames with"
            " no face (21.5 s) and without the left cheek (21.7 s) read"
            " low_quality and the ok reading returns after them; at 23.0 s a move"
            " on a sampled frame drops the ok reading on that frame."
        ),
        plans=plans,
    )


def gaps_case() -> TrackerCase:
    plans = recording_plans(webcam_recording(72.0, 7201, duration_s=14.0))
    plans = with_repeat(plans, 2.0)
    plans = with_out_of_order(plans, 2.5)
    plans = without_face(plans, 3.5, 4.1)
    plans = with_lost(plans, 4.5, 4.8, ("right_cheek",))
    plans = without_face(plans, 5.5, 6.8)
    plans = without_frames(plans, 10.0, 11.5)
    return TrackerCase(
        name="gaps",
        true_bpm=72.0,
        description=(
            "A 72 BPM pulse with a repeated and an out of order capture time,"
            " no face for 0.6 s (ticks inside the gap limit), a lost right cheek"
            " for 0.3 s, no face for 1.3 s (a tick past the limit restarts) and"
            " no frames for 1.5 s (the next sample restarts)."
        ),
        plans=plans,
    )


def on_64ths(rgb: NDArray[np.float64]) -> list[float]:
    return floats(np.round(rgb * 64.0) / 64.0)


def stepped_cheek(steps: int, step_at: int) -> NDArray[np.float64]:
    rows = np.tile(FLAT_CHEEK_RGB, (steps, 1))
    rows[step_at:] = FLAT_CHEEK_RGB * (1.0 + FLAT_CHEEK_STEP)
    return rows


def resampled_step(steps: int, step_at: int) -> NDArray[np.float64]:
    rows = stepped_cheek(steps, step_at + 1)
    rows[step_at] = FLAT_CHEEK_RGB + (rows[-1] - FLAT_CHEEK_RGB) * RESAMPLED_STEP_SHARE
    return rows


def flat_cheek_case() -> TrackerCase:
    recording = webcam_recording(84.0, 8401, duration_s=21.2)
    seconds = (recording.timestamps_ms - recording.timestamps_ms[0]) / 1000.0
    cheek = stepped_cheek(seconds.size, int(np.argmax(seconds >= FLAT_CHEEK_STEP_S)))
    frames = [
        {
            "captureMs": round(float(t)),
            "moving": False,
            "means": {
                "forehead": on_64ths(regions[0]),
                "left_cheek": floats(left),
                "right_cheek": on_64ths(regions[2]),
            },
        }
        for t, regions, left in zip(
            recording.timestamps_ms, recording.regions, cheek, strict=True
        )
    ]
    return recorded_case(
        "flat_cheek",
        84.0,
        (
            "An 84 BPM pulse on the forehead and the right cheek while the left"
            " cheek holds one colour and steps once at 10 s along one colour"
            " direction, which POS cancels, so its row is rounding residue that"
            " the unit variance step amplifies; summing in another order moves"
            " the reading by about 0.1 BPM."
        ),
        frames,
    )


TRACKER_CASE_BUILDERS: dict[str, Callable[[], TrackerCase]] = {
    "rate_54": partial(rate_case, 54.0, 5401),
    "rate_90": partial(rate_case, 90.0, 9001),
    "rate_150": partial(rate_case, 150.0, 15001),
    "no_pulse": no_pulse_case,
    "motion": motion_case,
    "gaps": gaps_case,
    "flat_cheek": flat_cheek_case,
}
TRACKER_CASE_NAMES = tuple(TRACKER_CASE_BUILDERS)


def tracker_case(name: str) -> TrackerCase:
    return TRACKER_CASE_BUILDERS[name]()


def floats(values: NDArray[np.float64] | Sequence[float]) -> list[Json]:
    return np.asarray(values, dtype=np.float64).tolist()


def optional_float(value: float | None) -> float | None:
    return None if value is None else float(value)


def mean_triple(mean: tuple[float, float, float] | None) -> list[float] | None:
    return None if mean is None else [float(channel) for channel in mean]


def is_short_or_last(waveform: list[tuple[float, float]], last: bool) -> bool:
    return last or len(waveform) <= SHORT_WAVEFORM_SAMPLES


@contextmanager
def recorded_region_means(case: TrackerCase) -> Generator[RecordedMeans | None]:
    if case.recorded_means is None:
        yield None
        return
    recorded = RecordedMeans()
    with mock.patch.object(processor_module, "region_means", recorded.means):
        yield recorded


def run_tracker_case(case: TrackerCase) -> dict[str, Json]:
    with recorded_region_means(case) as recorded:
        return run_planned_frames(case, recorded)


def run_planned_frames(
    case: TrackerCase, recorded: RecordedMeans | None
) -> dict[str, Json]:
    faces = PlannedFaces()
    with mock.patch.object(processor_module, "FaceTracker", lambda _model: faces):
        frame_processor = FrameProcessor(UNUSED_MODEL)
    gate = MotionGate()
    columns: dict[str, list[Json]] = {
        key: [] for key in ("captureMs", "face", "moved", *REGION_NAMES)
    }
    expected: dict[str, list[Json]] = {"moving": [], "state": []}
    updates: list[dict[str, Json]] = []
    waveforms: list[list[tuple[float, float]]] = []
    last_reading_ms: int | None = None
    with frame_processor:
        for index, plan in enumerate(case.plans):
            face = planned_face(plan.offset, plan.lost) if plan.face else None
            rgb = frame_image(plan)
            if recorded is not None and case.recorded_means is not None:
                recorded.current = case.recorded_means[index]
            means = (
                processor_module.region_means(rgb, named_region_polygons(face))
                if face is not None
                else dict.fromkeys(REGION_NAMES)
            )
            moved = gate.update(face, plan.capture_ms) if face is not None else False
            faces.next_face = face
            result = frame_processor.process(rgb, plan.capture_ms)
            columns["captureMs"].append(plan.capture_ms)
            columns["face"].append(face is not None)
            columns["moved"].append(bool(moved))
            for name in REGION_NAMES:
                columns[name].append(mean_triple(means[name]))
            expected["moving"].append(bool(result.moving))
            expected["state"].append(result.reading.state)
            due = (
                last_reading_ms is None
                or plan.capture_ms - last_reading_ms >= READING_INTERVAL_MS
            )
            if not due:
                continue
            last_reading_ms = plan.capture_ms
            reading = result.reading
            waveforms.append(frame_processor.waveform())
            updates.append(
                {
                    "frame": index,
                    "captureMs": plan.capture_ms,
                    "state": reading.state,
                    "bpm": optional_float(reading.bpm),
                    "qualityDb": optional_float(reading.quality_db),
                }
            )
    for position, (update, waveform) in enumerate(zip(updates, waveforms, strict=True)):
        update["waveformSamples"] = len(waveform)
        update["waveform"] = (
            [[float(t), float(v)] for t, v in waveform]
            if is_short_or_last(waveform, position == len(updates) - 1)
            else None
        )
    return {
        "name": case.name,
        "trueBpm": case.true_bpm,
        "description": case.description,
        "frames": columns,
        "expected": expected,
        "updates": updates,
    }


def tracker_estimate_ms(sample_times: Sequence[int], until_ms: int) -> int:
    next_ms = sample_times[0] + UPDATE_INTERVAL_MS
    estimated_ms = sample_times[0]
    for capture_ms in sample_times:
        if capture_ms > until_ms:
            break
        if capture_ms >= next_ms:
            next_ms += UPDATE_INTERVAL_MS * math.floor(
                (capture_ms - next_ms) / UPDATE_INTERVAL_MS + 1.0
            )
            estimated_ms = capture_ms
    return estimated_ms


def sampled_window(
    golden: dict[str, Json],
) -> tuple[list[int], NDArray[np.float64], NDArray[np.float64]]:
    frames = golden["frames"]
    sampled = [
        index
        for index in range(len(frames["captureMs"]))
        if all(frames[name][index] is not None for name in REGION_NAMES)
    ]
    sample_times = [frames["captureMs"][index] for index in sampled]
    if sample_times != sorted(set(sample_times)) or len(sampled) != len(
        frames["captureMs"]
    ):
        raise ValueError(
            f"The {golden['name']} window needs every frame sampled and in order."
        )
    end_ms = tracker_estimate_ms(sample_times, golden["updates"][-1]["captureMs"])
    start_ms = end_ms - 1000.0 * TRACKER_WINDOW_S
    kept = [i for i in sampled if start_ms <= frames["captureMs"][i] <= end_ms]
    times = np.array([frames["captureMs"][i] for i in kept], dtype=np.float64)
    colours = np.array(
        [
            [channel for name in REGION_NAMES for channel in frames[name][i]]
            for i in kept
        ]
    )
    return kept, times, colours


def region_pulses(
    times: NDArray[np.float64], colours: NDArray[np.float64]
) -> tuple[
    NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
]:
    grid, resampled = resample_uniform(times, colours, FS_HZ)
    pos = np.stack(
        [
            pos_pulse(rgb, FS_HZ, POS_WINDOW_S)
            for rgb in np.split(resampled, len(REGION_NAMES), axis=1)
        ]
    )
    filtered = np.stack([bandpass(row, FS_HZ) for row in pos])
    return grid, resampled, pos, filtered


def spectrum_read(pulses: NDArray[np.float64]) -> dict[str, Json] | None:
    freqs, spectra = region_spectra(pulses, FS_HZ)
    cross = whitened_cross_power(freqs, spectra)
    band = (freqs >= SEARCH_LOW_HZ) & (freqs <= SEARCH_HIGH_HZ)
    peak = band_peak_index(cross, band)
    own = np.abs(spectra) ** 2 * freqs
    region_peaks = [band_peak_index(power, band) for power in own]
    return {
        "nFft": int(freqs.size * 2 - 2),
        "peakIndex": peak,
        "peakFreqHz": float(freqs[peak]),
        "crossAroundPeak": floats(cross[peak - 1 : peak + 2]),
        "regionPeakIndices": region_peaks,
        "regionPowerAroundPeaks": [
            floats(power[index - 1 : index + 2])
            for power, index in zip(own, region_peaks, strict=True)
        ],
    }


def estimate_golden(
    estimate: CrossEstimate | None, subharmonic_limit: float
) -> dict[str, Json] | None:
    if estimate is None:
        return None
    return {
        "bpm": float(estimate.bpm),
        "prominenceDb": float(estimate.prominence_db),
        "regionBpms": floats(estimate.region_bpms),
        "flank": bool(estimate.flank),
        "subharmonicRatio": float(estimate.subharmonic_ratio),
        "subharmonicLimit": subharmonic_limit,
        "gates": {
            "regionsAgree": estimate.regions_agree(),
            "prominent": estimate.is_prominent(),
            "notFlank": not estimate.flank,
            "unambiguous": estimate.is_unambiguous(subharmonic_limit),
        },
        "passes": estimate.passes(subharmonic_limit),
    }


def looks_golden(pulses: NDArray[np.float64]) -> dict[str, Json]:
    first, second = np.array_split(pulses, 2, axis=1)
    full = estimate_cross_rate(pulses, FS_HZ)
    first_half = estimate_cross_rate(first, FS_HZ)
    second_half = estimate_cross_rate(second, FS_HZ)
    reading = gated_reading(pulses, FS_HZ)
    return {
        "spectrum": spectrum_read(pulses),
        "full": estimate_golden(full, FULL_SUBHARMONIC_LIMIT),
        "firstHalf": estimate_golden(first_half, HALF_SUBHARMONIC_LIMIT),
        "secondHalf": estimate_golden(second_half, HALF_SUBHARMONIC_LIMIT),
        "halvesSamples": [int(first.shape[1]), int(second.shape[1])],
        "reliable": is_reliable(full, first_half, second_half),
        "reading": {
            "state": reading.state,
            "bpm": optional_float(reading.bpm),
            "qualityDb": optional_float(reading.quality_db),
        },
    }


def window_estimate(golden: dict[str, Json]) -> dict[str, Json]:
    kept, times, colours = sampled_window(golden)
    _, _, _, filtered = region_pulses(times, colours)
    pulses = unit_variance(filtered)
    if pulses is None:
        raise ValueError(f"The {golden['name']} window has a flat region pulse.")
    looks = looks_golden(pulses)
    last = golden["updates"][-1]
    rebuilt_bpm = golden_mismatches(
        last["bpm"], looks["reading"]["bpm"], PIN_REL_TOL, PIN_ABS_TOL
    )
    if looks["reading"]["state"] != last["state"] or rebuilt_bpm:
        raise ValueError(
            f"The rebuilt {golden['name']} window reads {looks['reading']}, but the"
            f" tracker read {last['state']} {last['bpm']} at its last update."
        )
    return {"case": golden["name"], "frames": [kept[0], kept[-1]], **looks}


def chain_golden(golden: dict[str, Json]) -> dict[str, Json]:
    frames = golden["frames"]
    start_ms = frames["captureMs"][0]
    kept = [
        i
        for i, capture_ms in enumerate(frames["captureMs"])
        if capture_ms - start_ms <= CHAIN_SECONDS * 1000.0
    ]
    times = np.array([frames["captureMs"][i] for i in kept], dtype=np.float64)
    colours = np.array(
        [
            [channel for name in REGION_NAMES for channel in frames[name][i]]
            for i in kept
        ]
    )
    grid, resampled, pos, filtered = region_pulses(times, colours)
    pulses = unit_variance(filtered)
    if pulses is None:
        raise ValueError(f"The {golden['name']} chain has a flat region pulse.")
    return {
        "case": golden["name"],
        "frames": [kept[0], kept[-1]],
        "gridMs": floats(grid),
        "resampled": [floats(row) for row in resampled],
        "pos": [floats(row) for row in pos],
        "filtered": [floats(row) for row in filtered],
        "unitVariance": [floats(row) for row in pulses],
        **looks_golden(pulses),
    }


def filter_golden() -> dict[str, Json]:
    sos = bandpass_sections(FS_HZ, PASS_LOW_HZ, PASS_HIGH_HZ, BUTTERWORTH_ORDER)
    grid = np.array([tenths / 10.0 for tenths in GAIN_GRID_TENTHS])
    bin_freqs = np.fft.rfftfreq(GAIN_FFT_SIZE, 1.0 / FS_HZ)[list(GAIN_FFT_BINS)]
    return {
        "fsHz": FS_HZ,
        "lowHz": PASS_LOW_HZ,
        "highHz": PASS_HIGH_HZ,
        "order": BUTTERWORTH_ORDER,
        "sos": [floats(section) for section in sos],
        "padlen": 3 * (2 * sos.shape[0] + 1),
        "gain": {
            "freqsHz": floats(grid),
            "values": floats(zero_phase_cross_gain(grid, FS_HZ)),
        },
        "fftBinGain": {
            "nFft": GAIN_FFT_SIZE,
            "bins": list(GAIN_FFT_BINS),
            "freqsHz": floats(bin_freqs),
            "values": floats(zero_phase_cross_gain(bin_freqs, FS_HZ)),
        },
    }


def resample_goldens() -> list[dict[str, Json]]:
    rng = np.random.default_rng(31)
    times = 1000.0 + np.arange(30) * 1000.0 / 29.0 + rng.uniform(-4.0, 4.0, 30)
    times[7] = times[6]
    times[15] = times[13] - 5.0
    values = 120.0 + rng.normal(0.0, 1.0, (30, 3))
    cases = [(times, values), (np.array([10.0, 12.5, 12.5, 79.25]), values[:4])]
    goldens = []
    for case_times, case_values in cases:
        grid, resampled = resample_uniform(case_times, case_values, FS_HZ)
        goldens.append(
            {
                "timestampsMs": floats(case_times),
                "values": [floats(row) for row in case_values],
                "fsHz": FS_HZ,
                "gridMs": floats(grid),
                "resampled": [floats(row) for row in resampled],
            }
        )
    return goldens


def pos_cases() -> list[tuple[NDArray[np.float64], float]]:
    rng = np.random.default_rng(37)
    skin = np.array([150.0, 118.0, 102.0])
    long_rows = skin * (1.0 + rng.normal(0.0, 0.003, (60, 3)))
    zero_channel = long_rows[:50].copy()
    zero_channel[:, 2] = 0.0
    return [
        (long_rows, POS_WINDOW_S),
        (long_rows[:10], POS_WINDOW_S),
        (zero_channel, POS_WINDOW_S),
        (long_rows[:1], POS_WINDOW_S),
        (resampled_step(20, 10), POS_WINDOW_S),
        (resampled_step(150, 70), LONG_POS_WINDOW_S),
    ]


def pos_golden(rgb: NDArray[np.float64], window_s: float) -> dict[str, Json]:
    return {
        "rgb": [floats(row) for row in rgb],
        "fsHz": FS_HZ,
        "windowS": window_s,
        "pulse": floats(pos_pulse(rgb, FS_HZ, window_s)),
    }


def pos_goldens() -> list[dict[str, Json]]:
    return [pos_golden(rgb, window_s) for rgb, window_s in pos_cases()]


def bandpass_goldens() -> list[dict[str, Json]]:
    rng = np.random.default_rng(41)
    goldens = []
    for length in (0, 1, 2, 3, 10, 27, 28, 29, 60):
        series = rng.normal(0.0, 1.0, length)
        goldens.append(
            {"input": floats(series), "output": floats(bandpass(series, FS_HZ))}
        )
    return goldens


def unit_variance_goldens() -> list[dict[str, Json]]:
    rng = np.random.default_rng(43)
    rows = rng.normal(0.0, 0.5, (3, 20))
    flat = rows.copy()
    flat[1] = 0.25
    goldens = []
    for case in (rows, flat):
        result = unit_variance(case)
        goldens.append(
            {
                "input": [floats(row) for row in case],
                "output": None if result is None else [floats(row) for row in result],
            }
        )
    return goldens


NAN = "NaN"
INFINITY = "Infinity"
GOOD_COLOUR = [150.0, 118.0, 102.0]


def fault_goldens() -> list[dict[str, Json]]:
    good_regions = dict.fromkeys(REGION_NAMES, GOOD_COLOUR)
    rows = [[120.0, 110.0, 100.0], [121.0, 111.0, 101.0], [122.0, 112.0, 102.0]]
    return [
        {"call": "PulseTracker", "args": {"fsHz": 0.0}},
        {"call": "PulseTracker", "args": {"fsHz": NAN, "windowS": 5.0}},
        {"call": "PulseTracker", "args": {"fsHz": 9.0}},
        {"call": "PulseTracker", "args": {"windowS": 10.0, "minSeconds": 10.0}},
        {"call": "PulseTracker", "args": {"windowS": INFINITY}},
        {"call": "PulseTracker", "args": {"windowS": 25.0}},
        {
            "call": "PulseTracker.add",
            "args": {"timestampMs": NAN, "regions": good_regions},
        },
        {
            "call": "PulseTracker.add",
            "args": {
                "timestampMs": NAN,
                "regions": {**good_regions, "forehead": [NAN, 1.0, 1.0]},
            },
        },
        {
            "call": "PulseTracker.add",
            "args": {
                "timestampMs": 1000.0,
                "regions": {**good_regions, "left_cheek": [1.0, INFINITY, 1.0]},
            },
        },
        {
            "call": "PulseTracker.add",
            "args": {
                "timestampMs": 1000.0,
                "regions": {**good_regions, "right_cheek": [1.0, 1.0]},
            },
        },
        {"call": "PulseTracker.tick", "args": {"timestampMs": INFINITY}},
        {
            "call": "resample_uniform",
            "args": {"timestampsMs": [0.0], "values": rows[:1], "fsHz": FS_HZ},
        },
        {
            "call": "resample_uniform",
            "args": {"timestampsMs": [5.0, 5.0, 4.0], "values": rows, "fsHz": FS_HZ},
        },
        {
            "call": "resample_uniform",
            "args": {
                "timestampsMs": [0.0, 33.0, 66.0],
                "values": rows[:2],
                "fsHz": FS_HZ,
            },
        },
        {
            "call": "resample_uniform",
            "args": {"timestampsMs": [0.0, NAN, 66.0], "values": rows, "fsHz": FS_HZ},
        },
        {
            "call": "resample_uniform",
            "args": {
                "timestampsMs": [0.0, 33.0, 66.0],
                "values": [rows[0], [NAN, 1.0, 1.0], rows[2]],
                "fsHz": FS_HZ,
            },
        },
        {
            "call": "resample_uniform",
            "args": {"timestampsMs": [0.0, NAN, 66.0], "values": rows, "fsHz": 0.0},
        },
        {
            "call": "pos_pulse",
            "args": {"rgb": [rows[0], [1.0, NAN, 1.0]], "fsHz": FS_HZ, "windowS": 1.6},
        },
        {
            "call": "pos_pulse",
            "args": {"rgb": [[1.0, 2.0], [3.0, 4.0]], "fsHz": FS_HZ, "windowS": 1.6},
        },
        {"call": "pos_pulse", "args": {"rgb": rows, "fsHz": FS_HZ, "windowS": 0.0}},
        {"call": "pos_pulse", "args": {"rgb": rows, "fsHz": -1.0, "windowS": 0.0}},
        {"call": "bandpass", "args": {"signal": [1.0, NAN, 2.0], "fsHz": FS_HZ}},
        {
            "call": "estimate_cross_rate",
            "args": {"pulses": [[1.0, 2.0, 3.0], [1.0, INFINITY, 3.0]], "fsHz": FS_HZ},
        },
        {
            "call": "estimate_cross_rate",
            "args": {"pulses": [[1.0, NAN, 3.0], [1.0, 2.0, 3.0]], "fsHz": 0.0},
        },
    ]


def decoded(value: Json) -> Json:
    if value == NAN:
        return math.nan
    if value == INFINITY:
        return math.inf
    if isinstance(value, list):
        return [decoded(item) for item in value]
    if isinstance(value, dict):
        return {key: decoded(item) for key, item in value.items()}
    return value


def call_fault(fault: dict[str, Json]) -> None:
    args = decoded(fault["args"])
    call = fault["call"]
    if call == "PulseTracker":
        window_s = args.get("windowS", TRACKER_WINDOW_S)
        PulseTracker(
            fs_hz=args.get("fsHz", FS_HZ),
            window_s=window_s,
            min_seconds=args.get("minSeconds", TRACKER_WINDOW_S),
        )
    elif call == "PulseTracker.add":
        regions = args["regions"]
        PulseTracker().add(
            args["timestampMs"],
            RegionColours(
                forehead=tuple(regions["forehead"]),
                left_cheek=tuple(regions["left_cheek"]),
                right_cheek=tuple(regions["right_cheek"]),
            ),
        )
    elif call == "PulseTracker.tick":
        PulseTracker().tick(args["timestampMs"])
    elif call == "resample_uniform":
        resample_uniform(
            np.array(args["timestampsMs"]), np.array(args["values"]), args["fsHz"]
        )
    elif call == "pos_pulse":
        pos_pulse(np.array(args["rgb"]), args["fsHz"], args["windowS"])
    elif call == "bandpass":
        bandpass(np.array(args["signal"]), args["fsHz"])
    elif call == "estimate_cross_rate":
        estimate_cross_rate(np.array(args["pulses"]), args["fsHz"])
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


def motion_frame(
    points: NDArray[np.float64], timestamp_ms: float, size: tuple[int, int]
) -> dict[str, Json]:
    return {
        "timestampMs": timestamp_ms,
        "width": size[0],
        "height": size[1],
        "points": [floats(point) for point in points],
    }


def motion_tracks() -> list[dict[str, Json]]:
    rng = np.random.default_rng(53)
    size = (640, 480)
    base = np.column_stack(
        (rng.uniform(0.3, 0.7, MOTION_POINTS), rng.uniform(0.25, 0.75, MOTION_POINTS))
    )
    width_share = 1.0 / size[0]
    times = [1000.0 + 33.0 * k for k in range(8)]
    still = [base + rng.normal(0.0, 0.2 * width_share, base.shape) for _ in times]
    drift = [base + np.array([0.6 * k * width_share, 0.0]) for k in range(8)]
    step = [
        base + np.array([(6.0 if k >= 4 else 0.0) * width_share, 0.0]) for k in range(8)
    ]
    slow_times = [1000.0 + 100.0 * k for k in range(8)]
    slow = [base + np.array([3.0 * k * width_share, 0.0]) for k in range(8)]
    resized = [base + np.array([6.0 * k * width_share, 0.0]) for k in range(8)]
    resized_sizes = [size if k < 4 else (480, 640) for k in range(8)]
    repeat_times = [1000.0, 1033.0, 1033.0, 1066.0, 1050.0, 1099.0, 1132.0, 1165.0]
    flat = base.copy()
    flat[:, 0] = 0.5
    flat_face = [flat + np.array([0.0, 6.0 * k / size[1]]) for k in range(8)]
    short = [base if k != 3 else base[:5] for k in range(8)]
    tracks = [
        (name, *track)
        for name, track in zip(
            MOTION_TRACK_NAMES,
            [
                (still, times, [size] * 8),
                (drift, times, [size] * 8),
                (step, times, [size] * 8),
                (slow, slow_times, [size] * 8),
                (resized, times, resized_sizes),
                (resized, repeat_times, [size] * 8),
                (flat_face, times, [size] * 8),
                (short, times, [size] * 8),
            ],
            strict=True,
        )
    ]
    goldens = []
    for name, frames, track_times, sizes in tracks:
        gate = MotionGate()
        expected = []
        for points, timestamp_ms, frame_size in zip(
            frames, track_times, sizes, strict=True
        ):
            face = FaceLandmarks(
                points=points,
                width=frame_size[0],
                height=frame_size[1],
                in_frame=np.ones(points.shape[0], dtype=np.bool_),
            )
            moving = gate.update(face, timestamp_ms)
            expected.append({"share": float(gate.share), "moving": bool(moving)})
        goldens.append(
            {
                "name": name,
                "frames": [
                    motion_frame(points, timestamp_ms, frame_size)
                    for points, timestamp_ms, frame_size in zip(
                        frames, track_times, sizes, strict=True
                    )
                ],
                "expected": expected,
            }
        )
    return goldens


def constants_golden() -> dict[str, Json]:
    return {
        "fsHz": FS_HZ,
        "windowS": TRACKER_WINDOW_S,
        "minWindowS": MIN_WINDOW_S,
        "posWindowS": POS_WINDOW_S,
        "updateIntervalMs": UPDATE_INTERVAL_MS,
        "maxGapMs": MAX_GAP_MS,
        "maxInputFps": MAX_INPUT_FPS,
        "readingIntervalMs": READING_INTERVAL_MS,
        "movingShareOfFaceWidth": MOVING_SHARE_OF_FACE_WIDTH,
        "referenceFrameMs": REFERENCE_FRAME_MS,
    }


def gate_seconds() -> NDArray[np.float64]:
    return np.arange(GATE_SAMPLES) / FS_HZ


def flank_decides_pulses() -> NDArray[np.float64]:
    rng = np.random.default_rng(1)
    pulse_phase, slow_phase = rng.uniform(0.0, 2.0 * np.pi, 2)
    seconds = gate_seconds()
    wave = np.sin(2.0 * np.pi * FLANK_PULSE_BPM / 60.0 * seconds + pulse_phase)
    slow = FLANK_SLOW_AMPLITUDE * np.sin(
        2.0 * np.pi * FLANK_SLOW_HZ * seconds + slow_phase
    )
    rows = [
        wave + slow + rng.normal(0.0, GATE_NOISE, GATE_SAMPLES) for _ in REGION_NAMES
    ]
    return np.asarray(unit_variance(np.array(rows)))


def halves_disagree_pulses() -> NDArray[np.float64]:
    rng = np.random.default_rng(3)
    first, second = HALVES_STEP_BPM
    rate_hz = (
        np.where(np.arange(GATE_SAMPLES) < GATE_SAMPLES // 2, first, second) / 60.0
    )
    rows = [
        np.sin(2.0 * np.pi * np.cumsum(rate_hz) / FS_HZ + rng.uniform(0.0, 2.0 * np.pi))
        + rng.normal(0.0, GATE_NOISE, GATE_SAMPLES)
        for _ in REGION_NAMES
    ]
    return np.asarray(unit_variance(np.array(rows)))


GATE_BUILDERS: dict[str, Callable[[], NDArray[np.float64]]] = {
    "flank_decides": flank_decides_pulses,
    "halves_disagree": halves_disagree_pulses,
}
GATE_NAMES = tuple(GATE_BUILDERS)


def gate_golden(name: str) -> dict[str, Json]:
    pulses = GATE_BUILDERS[name]()
    return {
        "name": name,
        "fsHz": FS_HZ,
        "pulses": [floats(row) for row in pulses],
        **looks_golden(pulses),
    }


def tracker_goldens() -> list[dict[str, Json]]:
    return [run_tracker_case(tracker_case(name)) for name in TRACKER_CASE_NAMES]


def stage_goldens(trackers: Sequence[dict[str, Json]]) -> dict[str, Json]:
    by_name = {golden["name"]: golden for golden in trackers}
    return {
        "resample": resample_goldens(),
        "pos": pos_goldens(),
        "bandpass": bandpass_goldens(),
        "unitVariance": unit_variance_goldens(),
        "chain": chain_golden(by_name["rate_90"]),
        "windows": [window_estimate(by_name[name]) for name in WINDOW_CASE_NAMES],
    }


def build_goldens() -> dict[str, Json]:
    trackers = tracker_goldens()
    return {
        "schema": SCHEMA_VERSION,
        "generator": GENERATOR_PATH,
        "constants": constants_golden(),
        "filter": filter_golden(),
        "stages": stage_goldens(trackers),
        "gates": [gate_golden(name) for name in GATE_NAMES],
        "faults": coded_faults(),
        "motion": motion_tracks(),
        "tracker": trackers,
    }


def compact(value: Json) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def laid_out(value: Json) -> str:
    text = compact(value)
    if len(text) <= INLINE_LIMIT:
        return text
    if isinstance(value, dict):
        items = [f"{compact(key)}:{laid_out(item)}" for key, item in value.items()]
        return "{\n" + ",\n".join(items) + "\n}"
    if isinstance(value, list):
        return "[\n" + ",\n".join(laid_out(item) for item in value) + "\n]"
    return text


def file_text(value: Json) -> str:
    return laid_out(value) + "\n"


def tracker_case_files(
    prefix: str, case: dict[str, Json]
) -> tuple[dict[str, str], dict[str, Json]]:
    name = case["name"]
    frames = case["frames"]
    files: dict[str, str] = {}
    frame_files: list[str] = []
    for part, start in enumerate(range(0, len(frames["captureMs"]), FRAME_CHUNK), 1):
        file_name = f"{prefix}_{name}_frames_{part}.json"
        files[file_name] = file_text(
            {
                "name": name,
                "firstFrame": start,
                "frames": {
                    key: column[start : start + FRAME_CHUNK]
                    for key, column in frames.items()
                },
            }
        )
        frame_files.append(file_name)
    updates_file = f"{prefix}_{name}_updates.json"
    files[updates_file] = file_text(
        {
            "name": name,
            "trueBpm": case["trueBpm"],
            "description": case["description"],
            "expected": case["expected"],
            "updates": case["updates"],
        }
    )
    return files, {"name": name, "frames": frame_files, "updates": updates_file}


def golden_files(goldens: dict[str, Json], prefix: str) -> dict[str, str]:
    files: dict[str, str] = {}
    parts: dict[str, Json] = {}
    if "stages" in goldens:
        parts["stages"] = f"{prefix}_stages.json"
        files[parts["stages"]] = file_text(goldens["stages"])
    if "gates" in goldens:
        parts["gates"] = [
            f"{prefix}_gate_{gate['name']}.json" for gate in goldens["gates"]
        ]
        for file_name, gate in zip(parts["gates"], goldens["gates"], strict=True):
            files[file_name] = file_text(gate)
    parts["tracker"] = []
    for case in goldens["tracker"]:
        case_files, entry = tracker_case_files(prefix, case)
        files.update(case_files)
        parts["tracker"].append(entry)
    index = {key: value for key, value in goldens.items() if key not in SPLIT_KEYS}
    files[f"{prefix}.json"] = file_text({**index, "parts": parts})
    return files


def read_fixture(file_name: str) -> Json:
    return json.loads((FIXTURES / file_name).read_text(encoding="utf-8"))


def assembled_case(entry: dict[str, Json]) -> dict[str, Json]:
    chunks = [read_fixture(file_name)["frames"] for file_name in entry["frames"]]
    frames = {
        key: [item for chunk in chunks for item in chunk[key]] for key in chunks[0]
    }
    updates = read_fixture(entry["updates"])
    return {
        "name": entry["name"],
        "trueBpm": updates["trueBpm"],
        "description": updates["description"],
        "frames": frames,
        "expected": updates["expected"],
        "updates": updates["updates"],
    }


def assembled(prefix: str) -> dict[str, Json]:
    index = read_fixture(f"{prefix}.json")
    parts = index.pop("parts")
    goldens = dict(index)
    if "stages" in parts:
        goldens["stages"] = read_fixture(parts["stages"])
    if "gates" in parts:
        goldens["gates"] = [read_fixture(file_name) for file_name in parts["gates"]]
    goldens["tracker"] = [assembled_case(entry) for entry in parts["tracker"]]
    return goldens


def listed_files(prefix: str) -> list[str]:
    parts = read_fixture(f"{prefix}.json")["parts"]
    listed = [f"{prefix}.json"]
    if "stages" in parts:
        listed.append(parts["stages"])
    listed += parts.get("gates", [])
    for entry in parts["tracker"]:
        listed += [*entry["frames"], entry["updates"]]
    return listed


def files_on_disk(prefix: str) -> list[str]:
    return sorted(
        path.name
        for path in FIXTURES.iterdir()
        if path.name == f"{prefix}.json" or path.name.startswith(f"{prefix}_")
    )


def longest_run(text: str) -> int:
    return max((len(run) for run in text.translate(RUN_CONTROLS).split()), default=0)


def load_goldens() -> dict[str, Json]:
    return assembled(GOLDENS_PREFIX)


def stored_case(goldens: dict[str, Json], name: str) -> dict[str, Json]:
    return next(case for case in goldens["tracker"] if case["name"] == name)


def golden_mismatches(
    expected: Json, actual: Json, rel_tol: float, abs_tol: float, path: str = "$"
) -> list[str]:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return [] if expected is actual else [f"{path}: {expected!r} != {actual!r}"]
    if isinstance(expected, float) or isinstance(actual, float):
        if isinstance(expected, int | float) and isinstance(actual, int | float):
            close = math.isclose(expected, actual, rel_tol=rel_tol, abs_tol=abs_tol)
            return [] if close else [f"{path}: {expected!r} != {actual!r}"]
        return [f"{path}: {expected!r} != {actual!r}"]
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{path}: length {len(expected)} != {len(actual)}"]
        return [
            mismatch
            for index, (left, right) in enumerate(zip(expected, actual, strict=True))
            for mismatch in golden_mismatches(
                left, right, rel_tol, abs_tol, f"{path}[{index}]"
            )
        ]
    if isinstance(expected, dict) and isinstance(actual, dict):
        if expected.keys() != actual.keys():
            return [f"{path}: keys {sorted(expected)} != {sorted(actual)}"]
        return [
            mismatch
            for key in expected
            for mismatch in golden_mismatches(
                expected[key], actual[key], rel_tol, abs_tol, f"{path}.{key}"
            )
        ]
    return [] if expected == actual else [f"{path}: {expected!r} != {actual!r}"]


def recorded_case(
    name: str,
    true_bpm: float | None,
    description: str,
    frames: Sequence[dict[str, Json]],
) -> TrackerCase:
    plans: list[FramePlan] = []
    offset: Offset = (0, 0)
    for frame in frames:
        if frame["moving"]:
            offset = (offset[0] + SHIFT_STEP_PX[0], offset[1] + SHIFT_STEP_PX[1])
        lost = tuple(name for name in REGION_NAMES if frame["means"][name] is None)
        plans.append(
            FramePlan(
                capture_ms=frame["captureMs"],
                colours=np.zeros((len(REGION_NAMES), 3)),
                lost=lost,
                offset=offset,
            )
        )
    return TrackerCase(
        name=name,
        true_bpm=true_bpm,
        description=description,
        plans=plans,
        recorded_means=tuple(
            {
                region: None if mean is None else tuple(mean)
                for region, mean in frame["means"].items()
            }
            for frame in frames
        ),
    )


def clip_case(frames: Sequence[dict[str, Json]]) -> TrackerCase:
    return recorded_case(CLIP_CASE_NAME, None, CLIP_DESCRIPTION, frames)


def clip_golden(frames: Sequence[dict[str, Json]]) -> dict[str, Json]:
    golden = run_tracker_case(clip_case(frames))
    recorded_moving = [bool(frame["moving"]) for frame in frames]
    if golden["frames"]["moved"] != recorded_moving:
        raise ValueError(
            "The motion gate on the planned clip faces disagrees with the recorded"
            " moving flags."
        )
    return {"schema": SCHEMA_VERSION, "generator": GENERATOR_PATH, "tracker": [golden]}


def clip_frames(golden: dict[str, Json]) -> list[dict[str, Json]]:
    columns = golden["tracker"][0]["frames"]
    return [
        {
            "captureMs": capture_ms,
            "moving": columns["moved"][index],
            "means": {name: columns[name][index] for name in REGION_NAMES},
        }
        for index, capture_ms in enumerate(columns["captureMs"])
    ]


def load_clip_golden() -> dict[str, Json]:
    return assembled(CLIP_PREFIX)


def recording_frames(recording: Path) -> list[dict[str, Json]]:
    return json.loads(recording.read_text(encoding="utf-8"))["frames"]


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
        else clip_frames(load_clip_golden())
    )
    write_files(golden_files(build_goldens(), GOLDENS_PREFIX))
    write_files(golden_files(clip_golden(frames), CLIP_PREFIX))


if __name__ == "__main__":
    main(sys.argv[1:])
