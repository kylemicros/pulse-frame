import gc
import time
from dataclasses import dataclass

import numpy as np

from pulse_frame.monitor.cell_probe import CellProbe
from pulse_frame.signal.live import LiveHrv
from pulse_frame.signal.summary import SAMPLE_HOLE_MS
from pulse_frame.stream.replies import hrv_message
from pulse_frame.vision.motion import REFERENCE_FRAME_MS
from tests.frames import SEED
from tests.monitor.cell_faces import painted_frames

RUN_S = 70.0
BPM = 72.0
READING_INTERVAL_MS = 1_000
FRAME_INTERVAL_MS = REFERENCE_FRAME_MS
SIDES_PX = (10, 14, 20)


@dataclass(frozen=True)
class FrameCosts:
    frame_ms: list[float]
    cell_ms: list[float]
    probe: CellProbe


def timed_frames() -> FrameCosts:
    live = LiveHrv()
    probe = CellProbe()
    frame_ms: list[float] = []
    cell_ms: list[float] = []
    last_reading_ms: int | None = None
    for frame in painted_frames(SEED, BPM, RUN_S):
        t_ms = frame.timestamp_ms
        due = last_reading_ms is None or t_ms - last_reading_ms >= READING_INTERVAL_MS
        started = time.thread_time()
        live.add(t_ms, frame.result.colours, moving=False)
        cells_from = time.thread_time()
        probe.add(frame.rgb, t_ms, frame.result)
        cells_to = time.thread_time()
        if due:
            hrv_message(t_ms, live.summary(), live.no_reading())
        ended = time.thread_time()
        frame_ms.append((ended - started) * 1_000.0)
        cell_ms.append((cells_to - cells_from) * 1_000.0)
        if due:
            last_reading_ms = t_ms
    return FrameCosts(frame_ms, cell_ms, probe)


def collected_without_pauses() -> FrameCosts:
    collector_was_on = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        return timed_frames()
    finally:
        if collector_was_on:
            gc.enable()


def test_with_cells_on_the_frame_cost_stays_low_and_inside_the_hole() -> None:
    costs = collected_without_pauses()

    worst = max(costs.frame_ms)
    p99 = float(np.percentile(costs.frame_ms, 99))
    cell_p99 = float(np.percentile(costs.cell_ms, 99))
    cell_worst = max(costs.cell_ms)
    compared = {side: len(costs.probe.comparisons(side)) for side in SIDES_PX}
    shown = (
        f"frame p99 {p99:.2f} ms, max {worst:.2f} ms;"
        f" cell work p99 {cell_p99:.2f} ms, max {cell_worst:.2f} ms;"
        f" comparisons {compared}"
    )
    print(shown)
    assert all(count >= 1 for count in compared.values()), shown
    assert p99 <= FRAME_INTERVAL_MS, shown
    assert worst <= SAMPLE_HOLE_MS, shown
