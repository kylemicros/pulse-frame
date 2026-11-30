import math
from typing import TypedDict

import numpy as np
import pytest

from pulse_frame.signal.rhythm import rhythm_reading
from tests.signal.rhythm_faces import (
    face_minute,
    face_minute_both,
    fed_tracker,
    rhythm_face,
)

NULL_SEED = 20261129_000
FACES_PER_CHUNK = 50
CHUNKS = 5
TRUTH_TOLERANCE_BPM = 2.0
WRONG_RATE_BPM = 3.0
HARMONIC_BPM_RANGE = (50.0, 90.0)
CORRECT_SEED = 20261130_000
CORRECT_RATIOS = (0.3, 0.5)
CORRECT_DEPTHS = (0.01, 0.0125, 0.0125)
CORRECT_CHUNKS = 4
CORRECT_FACES_PER_CHUNK = 100
CORRECT_SLICE = 50
CORRECT_MIN_PASSES = 25
MOST_REJECTED_SHARE = 0.05
ECHO_SEED = 20261130_100
ECHO_RATIOS = (1.0, 1.3)
ECHO_DEPTHS = (0.004, 0.007, 0.01)
ECHO_FACES = 60
ECHO_SLICE = 30
DOUBLED_SEED = 20261130_200
DOUBLED_RATIOS = (1.6, 2.0)
DOUBLED_DEPTHS = (0.006, 0.008, 0.01)
DOUBLED_CHUNKS = 4
DOUBLED_FACES_PER_CHUNK = 64
DOUBLED_SLICE = 32
DOUBLED_MIN_PASSES = 25
FAINT_DOUBLED_SEED = 20261130_300
FAINT_DOUBLED_DEPTH = 0.004
FAINT_DOUBLED_CHUNKS = 2
FAINT_DOUBLED_FACES_PER_CHUNK = 100
FAINT_DOUBLED_SLICE = 60
MOST_FAINT_SHARE = 0.05
HALF_RATE_SEED = 20261129_500
HALF_RATE_RATIO = 1.5
HALF_RATE_FACES = 30
HALF_RATE_BPM_RANGE = (80.0, 140.0)
HALF_RATE_DEPTHS = (0.01, 0.02)
HALF_RATE_MIN_COUNTED_AT_HALF = 3
ECHO_LIMIT = 0.60
MOST_ECHO_WITHHELD_SHARE = 0.02
LADDER_SEED = 20261129_600
LADDER_DEPTHS = (0.005, 0.008, 0.012, 0.02)
LADDER_BPMS = tuple(float(bpm) for bpm in np.linspace(48.0, 130.0, 10))
LADDER_MIN_PASSES = 15


class NullFamily(TypedDict, total=False):
    shared_share: float
    fps: float
    dropped_share: float


NULL_FAMILIES: dict[str, NullFamily] = {
    "shared_30": {"shared_share": 0.3},
    "shared_60": {"shared_share": 0.6},
    "run_a_pacing": {"shared_share": 0.3, "fps": 27.0, "dropped_share": 0.055},
}
NULL_CASES = [
    pytest.param(name, chunk, id=f"{name}_{chunk}")
    for name in NULL_FAMILIES
    for chunk in range(CHUNKS)
]


def slices(total: int, size: int) -> list[range]:
    return [range(start, min(start + size, total)) for start in range(0, total, size)]


def evenly(count: int, low: float, high: float) -> list[float]:
    return [float(bpm) for bpm in np.linspace(low, high, count)]


def spread_bpm(k: int, count: int) -> float:
    low, high = HARMONIC_BPM_RANGE
    return low + (high - low) * ((k * 37) % count) / (count - 1)


def is_doubled(got: float | None, bpm: float) -> bool:
    return got is not None and abs(got - 2.0 * bpm) <= WRONG_RATE_BPM


def is_halved(got: float | None, bpm: float) -> bool:
    return got is not None and abs(got - bpm / 2.0) <= WRONG_RATE_BPM


def is_wrong(got: float | None, bpm: float) -> bool:
    return got is not None and abs(got - bpm) > TRUTH_TOLERANCE_BPM


@pytest.mark.parametrize(("family", "chunk"), NULL_CASES)
def test_no_pulse_faces_never_pass_the_rhythm_gate(family: str, chunk: int) -> None:
    first = NULL_SEED + 10_000 * list(NULL_FAMILIES).index(family)
    seeds = range(
        first + chunk * FACES_PER_CHUNK, first + (chunk + 1) * FACES_PER_CHUNK
    )

    results = [
        face_minute(rhythm_face(s, None, **NULL_FAMILIES[family])) for s in seeds
    ]

    passed = [r for r in results if r.bpm is not None]
    most_ok = max(r.ok_count for r in results)
    assert passed == [], f"{len(passed)} passed; most ok readings in a minute {most_ok}"


@pytest.mark.parametrize(
    "faces", slices(CORRECT_CHUNKS * CORRECT_FACES_PER_CHUNK, CORRECT_SLICE)
)
def test_the_minute_look_rejects_at_most_five_percent_of_correct_passes(
    faces: range,
) -> None:
    results = []
    echoes: list[float] = []
    for index in faces:
        chunk, k = divmod(index, CORRECT_FACES_PER_CHUNK)
        bpm = spread_bpm(k, CORRECT_FACES_PER_CHUNK)
        face = rhythm_face(
            CORRECT_SEED + chunk * CORRECT_FACES_PER_CHUNK + k,
            bpm,
            depth=CORRECT_DEPTHS[k % len(CORRECT_DEPTHS)],
            harmonic_ratio=CORRECT_RATIOS[k % len(CORRECT_RATIOS)],
        )
        tracker = fed_tracker(face)
        newest_ms = float(face.timestamps_ms[-1])
        first_ms = float(face.timestamps_ms[0])
        counted = rhythm_reading(tracker.readings(), newest_ms, first_ms)
        results.append((bpm, counted, tracker.reading(newest_ms, first_ms)))
        if counted.bpm is not None and abs(counted.bpm - bpm) <= TRUTH_TOLERANCE_BPM:
            look = tracker.minute_look(newest_ms, counted.bpm)
            assert look is not None
            echoes.append(look.echo)

    passes = [
        (bpm, full)
        for bpm, counted, full in results
        if counted.bpm is not None and abs(counted.bpm - bpm) <= TRUTH_TOLERANCE_BPM
    ]
    rejected = [bpm for bpm, full in passes if full.bpm is None]
    echo_withheld = [echo for echo in echoes if echo >= ECHO_LIMIT]
    assert len(passes) >= CORRECT_MIN_PASSES, len(passes)
    assert len(rejected) <= math.floor(MOST_REJECTED_SHARE * len(passes)), rejected
    assert len(echo_withheld) <= math.ceil(MOST_ECHO_WITHHELD_SHARE * len(passes)), (
        echo_withheld
    )
    changed = [
        (counted.bpm, full.bpm)
        for _, counted, full in results
        if full.bpm is not None and full.bpm != counted.bpm
    ]
    assert changed == []


@pytest.mark.parametrize("faces", slices(ECHO_FACES, ECHO_SLICE))
def test_faces_with_an_echo_up_to_the_pulse_strength_never_read_at_double(
    faces: range,
) -> None:
    doubled = []
    for k in faces:
        bpm = spread_bpm(k, ECHO_FACES)
        face = rhythm_face(
            ECHO_SEED + k,
            bpm,
            depth=ECHO_DEPTHS[k % len(ECHO_DEPTHS)],
            harmonic_ratio=ECHO_RATIOS[k % len(ECHO_RATIOS)],
        )
        got = face_minute(face).bpm
        if is_doubled(got, bpm):
            doubled.append((bpm, got))

    assert doubled == []


@pytest.mark.parametrize(
    "faces", slices(DOUBLED_CHUNKS * DOUBLED_FACES_PER_CHUNK, DOUBLED_SLICE)
)
def test_no_doubled_pass_escapes_the_minute_look_on_strong_echo_faces(
    faces: range,
) -> None:
    doubled_passes = 0
    escapes = []
    for index in faces:
        chunk, k = divmod(index, DOUBLED_FACES_PER_CHUNK)
        bpm = spread_bpm(k, DOUBLED_FACES_PER_CHUNK)
        face = rhythm_face(
            DOUBLED_SEED + chunk * DOUBLED_FACES_PER_CHUNK + k,
            bpm,
            depth=DOUBLED_DEPTHS[k % len(DOUBLED_DEPTHS)],
            harmonic_ratio=DOUBLED_RATIOS[k % len(DOUBLED_RATIOS)],
        )
        counted, full = face_minute_both(face)
        doubled_passes += is_doubled(counted.bpm, bpm)
        if is_wrong(full.bpm, bpm):
            escapes.append((bpm, full.bpm))

    assert doubled_passes >= DOUBLED_MIN_PASSES, doubled_passes
    assert escapes == []


@pytest.mark.parametrize(
    "faces",
    slices(FAINT_DOUBLED_CHUNKS * FAINT_DOUBLED_FACES_PER_CHUNK, FAINT_DOUBLED_SLICE),
)
def test_faint_strong_echo_faces_read_at_double_on_at_most_five_percent(
    faces: range,
) -> None:
    escapes = []
    for index in faces:
        chunk, k = divmod(index, FAINT_DOUBLED_FACES_PER_CHUNK)
        bpm = spread_bpm(k, FAINT_DOUBLED_FACES_PER_CHUNK)
        face = rhythm_face(
            FAINT_DOUBLED_SEED + chunk * FAINT_DOUBLED_FACES_PER_CHUNK + k,
            bpm,
            depth=FAINT_DOUBLED_DEPTH,
            harmonic_ratio=DOUBLED_RATIOS[k % len(DOUBLED_RATIOS)],
        )
        got = face_minute(face).bpm
        if is_wrong(got, bpm):
            escapes.append((bpm, got))

    assert len(escapes) <= math.floor(MOST_FAINT_SHARE * len(faces)), escapes


def test_half_rate_faces_never_pass_at_half_the_rate() -> None:
    bpms = evenly(HALF_RATE_FACES, *HALF_RATE_BPM_RANGE)
    results: list[tuple[float, float | None]] = []
    counted_at_half = 0

    for k, bpm in enumerate(bpms):
        face = rhythm_face(
            HALF_RATE_SEED + k,
            bpm,
            depth=HALF_RATE_DEPTHS[k % len(HALF_RATE_DEPTHS)],
            half_rate_ratio=HALF_RATE_RATIO,
        )
        counted, full = face_minute_both(face)
        counted_at_half += is_halved(counted.bpm, bpm)
        results.append((bpm, full.bpm))

    assert counted_at_half >= HALF_RATE_MIN_COUNTED_AT_HALF, counted_at_half
    at_half = [
        (bpm, got)
        for bpm, got in results
        if got is not None and abs(got - bpm / 2.0) <= WRONG_RATE_BPM
    ]
    wrong = [
        (bpm, got)
        for bpm, got in results
        if got is not None and abs(got - bpm) > TRUTH_TOLERANCE_BPM
    ]
    assert at_half == []
    assert wrong == []


def test_every_pass_on_the_ladder_is_within_two_bpm_of_the_true_rate() -> None:
    results = [
        (
            bpm,
            face_minute(rhythm_face(LADDER_SEED + 100 * d + k, bpm, depth=depth)).bpm,
        )
        for d, depth in enumerate(LADDER_DEPTHS)
        for k, bpm in enumerate(LADDER_BPMS)
    ]

    passes = [(bpm, got) for bpm, got in results if got is not None]
    wrong = [(bpm, got) for bpm, got in passes if abs(got - bpm) > TRUTH_TOLERANCE_BPM]
    assert len(passes) >= LADDER_MIN_PASSES, passes
    assert wrong == []
