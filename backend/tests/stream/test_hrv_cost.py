import gc
import time
from collections.abc import Callable

import numpy as np
import pytest

from pulse_frame.signal.live import LiveHrv
from pulse_frame.signal.rhythm import MinuteLook, RhythmTracker
from pulse_frame.signal.summary import SAMPLE_HOLE_MS
from pulse_frame.signal.tracker import RegionColours
from pulse_frame.stream.replies import hrv_message
from tests.counted_runs import WARMED_UP_RUNS
from tests.frames import SEED
from tests.signal.face_synthetic import realistic_face
from tests.signal.synthetic import Recording

RUN_S = 150.0
READING_INTERVAL_MS = 1_000
P99_LIMIT_MS = 20.0
RHYTHM_RUN = "no_window_clears"
MIN_FORCED_LOOKS = 40


def face(bpm: float, snr_db: float) -> Callable[[], Recording]:
    return lambda: realistic_face(bpm, snr_db, SEED, RUN_S).recording


CASES = [
    pytest.param(face(72.0, 10.0), False, id="72_bpm_at_10_db"),
    pytest.param(face(72.0, 5.0), False, id="72_bpm_at_5_db"),
    pytest.param(face(50.0, 5.0), False, id="50_bpm_at_5_db"),
    pytest.param(face(72.0, 10.0), True, id="72_bpm_at_10_db_rhythm_forced"),
    pytest.param(
        WARMED_UP_RUNS[RHYTHM_RUN], True, id="beats_fail_rhythm_passes_forced"
    ),
]


def per_frame_ms(recording: Recording, force_rhythm: bool) -> list[float]:
    samples = recording.samples()
    collector_was_on = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        return timed_frames(samples, force_rhythm)
    finally:
        if collector_was_on:
            gc.enable()


def timed_frames(
    samples: list[tuple[float, RegionColours]], force_rhythm: bool
) -> list[float]:
    live = LiveHrv()
    costs: list[float] = []
    last_reading_ms: int | None = None
    for timestamp, colours in samples:
        t_ms = round(timestamp)
        due = last_reading_ms is None or t_ms - last_reading_ms >= READING_INTERVAL_MS
        started = time.thread_time()
        live.add(t_ms, colours, moving=False)
        if due:
            hrv_message(t_ms, live.summary(), live.no_reading())
            if force_rhythm:
                live.rhythm()
        costs.append((time.thread_time() - started) * 1_000.0)
        if due:
            last_reading_ms = t_ms
    return costs


@pytest.fixture
def minute_looks(monkeypatch: pytest.MonkeyPatch) -> list[MinuteLook]:
    computed: list[MinuteLook] = []
    original = RhythmTracker.minute_look

    def counted(
        tracker: RhythmTracker, newest_ms: float, reported_bpm: float
    ) -> MinuteLook | None:
        look = original(tracker, newest_ms, reported_bpm)
        if look is not None:
            computed.append(look)
        return look

    monkeypatch.setattr(RhythmTracker, "minute_look", counted)
    return computed


@pytest.mark.parametrize(("recording", "force_rhythm"), CASES)
def test_live_hrv_keeps_its_p99_frame_cost_low_and_every_frame_inside_the_hole(
    recording: Callable[[], Recording],
    force_rhythm: bool,
    minute_looks: list[MinuteLook],
) -> None:
    costs = per_frame_ms(recording(), force_rhythm)

    worst = max(costs)
    p99 = float(np.percentile(costs, 99))
    looks = len(minute_looks)
    shown = f"p99 {p99:.2f} ms, max {worst:.2f} ms, minute looks {looks}"
    print(shown)
    assert not force_rhythm or looks >= MIN_FORCED_LOOKS, shown
    assert p99 <= P99_LIMIT_MS, shown
    assert worst <= SAMPLE_HOLE_MS, shown
