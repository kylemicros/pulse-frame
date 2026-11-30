import tracemalloc
from dataclasses import replace

import numpy as np
import pytest

from pulse_frame.signal.live import LiveHrv
from pulse_frame.signal.rhythm import (
    RhythmTracker,
    TimedReading,
    passes_minute_look,
    rhythm_reading,
)
from pulse_frame.signal.tracker import PulseTracker, Reading, RegionColours
from tests.signal.rhythm_faces import counted_minute, rhythm_face, swinging_face
from tests.signal.synthetic import Recording

SEED = 20261129
BPM = 72.0
STRONG_DEPTH = 0.02
SLOT_RANGE = (59, 61)
STEP_RANGE_MS = (900.0, 1_100.0)
BPM_TOLERANCE = 2.0
MOTION_AT_S = 50.0
WINDOW_MS = 20_000.0
GONE_FROM_S = 40.0
GONE_FOR_S = 6.0
WIRING_S = 62.0
WIRING_MOTION_AT_S = 25.0
WIRING_GONE_FROM_S = 50.0
OLD_MOTION_AT_S = 25.0
LIVE_S = 145.0
STRAY_EVERY = 10
STRAY_LEAD = 5
STRAY_BACK_MS = 20.0
LONG_RUN_S = 300.0
SETTLED_AFTER_S = 180.0
MINUTE_MS = 60_000.0
MAX_MINUTE_READINGS = 61
MAX_GROWTH_BYTES = 128 * 1024
HALVED_BPMS = (124.0, 130.0, 136.0, 140.0)
HALVED_RATIO = 1.5
HALVED_SEED_OFFSET = 10
BREATHING_SWING_BPM = 4.0
ECHO_LIMIT = 0.60

type Frame = tuple[float, RegionColours | None, bool]


def frames_of(
    recording: Recording,
    motion_at_s: float | None = None,
    gone_from_s: float | None = None,
) -> list[Frame]:
    first_ms = float(recording.timestamps_ms[0])
    frames: list[Frame] = []
    moved = False
    for t_ms, colours in recording.samples():
        since_s = (t_ms - first_ms) / 1000.0
        gone = (
            gone_from_s is not None
            and gone_from_s <= since_s < gone_from_s + GONE_FOR_S
        )
        moving = motion_at_s is not None and not moved and since_s >= motion_at_s
        moved = moved or moving
        frames.append((t_ms, None if gone else colours, moving))
    return frames


def recorded(frames: list[Frame]) -> list[TimedReading]:
    tracker = RhythmTracker()
    for t_ms, colours, moving in frames:
        tracker.add(t_ms, colours, moving=moving)
    return tracker.readings()


def live_tracker_readings(frames: list[Frame]) -> dict[float, Reading]:
    tracker = PulseTracker()
    seen: dict[float, Reading] = {}
    for t_ms, colours, moving in frames:
        if colours is None:
            tracker.tick(t_ms)
            continue
        tracker.add(t_ms, colours, moving=moving)
        seen[t_ms] = tracker.reading()
    return seen


def strong_face() -> Recording:
    return rhythm_face(SEED, BPM, depth=STRONG_DEPTH)


@pytest.mark.parametrize(
    "motion_at_s",
    [pytest.param(None, id="still"), pytest.param(MOTION_AT_S, id="moving_once")],
)
def test_each_recorded_reading_is_the_live_tracker_reading_at_its_update(
    motion_at_s: float | None,
) -> None:
    frames = frames_of(strong_face(), motion_at_s=motion_at_s)

    readings = recorded(frames)

    live = live_tracker_readings(frames)
    assert readings
    assert [r for r in readings if live.get(r.t_ms) != r.reading] == []


def test_the_tracker_records_one_reading_a_second() -> None:
    recording = strong_face()

    readings = recorded(frames_of(recording))

    newest_ms = float(recording.timestamps_ms[-1])
    first_ms = float(recording.timestamps_ms[0])
    minute = counted_minute(readings, newest_ms, first_ms)
    oks = [r.reading.bpm for r in minute if r.reading.state == "ok"]
    assert SLOT_RANGE[0] <= len(minute) <= SLOT_RANGE[1], len(minute)
    steps = np.diff([r.t_ms for r in readings])
    assert STEP_RANGE_MS[0] <= steps.min() <= steps.max() <= STEP_RANGE_MS[1], steps
    assert oks
    assert all(abs(bpm - BPM) <= BPM_TOLERANCE for bpm in oks if bpm is not None)


def test_no_ok_reading_is_recorded_while_a_movement_is_inside_the_window() -> None:
    recording = strong_face()
    frames = frames_of(recording, motion_at_s=MOTION_AT_S)
    motion_ms = next(t_ms for t_ms, _, moving in frames if moving)

    readings = recorded(frames)

    inside = [r for r in readings if motion_ms <= r.t_ms < motion_ms + WINDOW_MS]
    before = [r for r in readings if r.t_ms < motion_ms]
    assert inside
    assert any(r.reading.state == "ok" for r in before)
    assert [r for r in inside if r.reading.state == "ok"] == []


def test_no_reading_is_recorded_on_a_frame_without_skin() -> None:
    frames = frames_of(strong_face(), gone_from_s=GONE_FROM_S)
    skinless = {t_ms for t_ms, colours, _ in frames if colours is None}

    readings = recorded(frames)

    assert skinless
    assert [r for r in readings if r.t_ms in skinless] == []


@pytest.mark.parametrize(
    ("motion_at_s", "passes"),
    [
        pytest.param(None, True, id="still_minute"),
        pytest.param(OLD_MOTION_AT_S, False, id="moving_sample_in_the_minute"),
    ],
)
def test_the_tracker_reading_adds_the_minute_look_to_the_counted_readings(
    motion_at_s: float | None, passes: bool
) -> None:
    recording = strong_face()
    tracker = RhythmTracker()
    for t_ms, colours, moving in frames_of(recording, motion_at_s=motion_at_s):
        tracker.add(t_ms, colours, moving=moving)
    newest_ms = float(recording.timestamps_ms[-1])
    first_ms = float(recording.timestamps_ms[0])

    counted = rhythm_reading(tracker.readings(), newest_ms, first_ms)
    result = tracker.reading(newest_ms, first_ms)

    assert counted.bpm is not None
    assert abs(counted.bpm - BPM) <= BPM_TOLERANCE
    assert result == (counted if passes else replace(counted, bpm=None, gate="look"))


def test_the_live_hrv_hands_every_frame_to_its_rhythm_tracker() -> None:
    recording = rhythm_face(SEED + 1, BPM, depth=STRONG_DEPTH, duration_s=WIRING_S)
    frames = frames_of(
        recording, motion_at_s=WIRING_MOTION_AT_S, gone_from_s=WIRING_GONE_FROM_S
    )
    live = LiveHrv()

    for t_ms, colours, moving in frames:
        live.add(t_ms, colours, moving=moving)

    expected = recorded(frames)
    assert any(r.reading.state == "ok" for r in expected)
    assert live.rhythm_readings() == expected


def test_the_live_rhythm_reading_is_its_tracker_reading_over_the_counted_part() -> None:
    face = rhythm_face(SEED + 2, BPM, depth=STRONG_DEPTH, duration_s=LIVE_S)
    live = LiveHrv()
    tracker = RhythmTracker()

    for t_ms, colours, moving in frames_of(face):
        live.add(t_ms, colours, moving=moving)
        tracker.add(t_ms, colours, moving=moving)

    newest_ms = live.newest_ms
    assert newest_ms is not None
    expected = tracker.reading(newest_ms, live.counted_from_ms)
    assert expected.bpm is not None
    assert live.rhythm() == expected


@pytest.mark.parametrize("swing_bpm", [0.0, BREATHING_SWING_BPM])
@pytest.mark.parametrize("off_peak_bpm", [0.7, 1.5])
def test_a_halved_reading_off_the_spectral_peak_is_still_withheld_by_its_echo(
    off_peak_bpm: float, swing_bpm: float
) -> None:
    looks = []
    for k, bpm in enumerate(HALVED_BPMS):
        face = swinging_face(
            SEED + HALVED_SEED_OFFSET + k,
            bpm,
            depth=STRONG_DEPTH,
            half_rate_ratio=HALVED_RATIO,
            swing_bpm=swing_bpm,
        )
        tracker = RhythmTracker()
        for t_ms, colours, moving in frames_of(face):
            tracker.add(t_ms, colours, moving=moving)
        reported_bpm = bpm / 2.0 + off_peak_bpm
        look = tracker.minute_look(float(face.timestamps_ms[-1]), reported_bpm)
        assert look is not None
        looks.append((bpm, look.echo, passes_minute_look(look, reported_bpm)))

    shown = [(bpm, echo) for bpm, echo, passes in looks if passes]
    low = [(bpm, echo) for bpm, echo, _ in looks if echo < ECHO_LIMIT]
    assert low == []
    assert shown == []


def with_strays(frames: list[Frame]) -> list[Frame]:
    strayed: list[Frame] = []
    for k, (t_ms, colours, moving) in enumerate(frames):
        strayed.append((t_ms, colours, moving))
        if k % STRAY_EVERY == STRAY_EVERY - 1 and k + STRAY_LEAD < len(frames):
            other = frames[k + STRAY_LEAD][1]
            strayed.extend(((t_ms, other, True), (t_ms - STRAY_BACK_MS, other, True)))
    return strayed


def test_repeated_and_out_of_order_frames_are_ignored() -> None:
    recording = strong_face()
    frames = frames_of(recording)
    clean = RhythmTracker()
    strayed = RhythmTracker()

    for t_ms, colours, moving in frames:
        clean.add(t_ms, colours, moving=moving)
    for t_ms, colours, moving in with_strays(frames):
        strayed.add(t_ms, colours, moving=moving)

    newest_ms = float(recording.timestamps_ms[-1])
    first_ms = float(recording.timestamps_ms[0])
    expected = clean.reading(newest_ms, first_ms)
    assert expected.bpm is not None
    assert strayed.readings() == clean.readings()
    assert strayed.reading(newest_ms, first_ms) == expected
    assert strayed.minute_look(newest_ms, BPM) == clean.minute_look(newest_ms, BPM)


def test_a_long_run_keeps_only_the_newest_minute_in_memory() -> None:
    recording = rhythm_face(SEED + 3, BPM, depth=STRONG_DEPTH, duration_s=LONG_RUN_S)
    frames = frames_of(recording)
    split_ms = float(recording.timestamps_ms[0]) + SETTLED_AFTER_S * 1000.0
    tracker = RhythmTracker()
    settled_bytes: int | None = None

    tracemalloc.start()
    try:
        for t_ms, colours, moving in frames:
            if settled_bytes is None and t_ms > split_ms:
                settled_bytes = tracemalloc.get_traced_memory()[0]
            tracker.add(t_ms, colours, moving=moving)
        newest_bytes = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()

    assert settled_bytes is not None
    grown_bytes = newest_bytes - settled_bytes

    newest_ms = float(recording.timestamps_ms[-1])
    readings = tracker.readings()
    assert len(readings) <= MAX_MINUTE_READINGS, len(readings)
    assert all(r.t_ms > newest_ms - MINUTE_MS for r in readings)
    assert grown_bytes <= MAX_GROWTH_BYTES, grown_bytes


@pytest.mark.parametrize(
    ("fps", "seconds", "looks"),
    [
        pytest.param(120.0, 0.9, False, id="few_fast_samples"),
        pytest.param(120.0, 2.0, False, id="many_fast_samples_short_span"),
        pytest.param(30.0, 3.5, False, id="short_span"),
        pytest.param(30.0, 5.0, True, id="span_long_enough"),
    ],
)
def test_a_minute_look_over_too_short_a_resampled_span_is_withheld_not_raised(
    fps: float, seconds: float, looks: bool
) -> None:
    recording = rhythm_face(
        SEED + 4, BPM, depth=STRONG_DEPTH, fps=fps, duration_s=seconds
    )
    tracker = RhythmTracker()
    for t_ms, colours, moving in frames_of(recording):
        tracker.add(t_ms, colours, moving=moving)

    look = tracker.minute_look(float(recording.timestamps_ms[-1]), BPM)

    assert (look is not None) is looks
