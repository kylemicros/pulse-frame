import math
from dataclasses import dataclass

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.monitor.cell_probe import CellProbe
from pulse_frame.signal.cell_selection import CellSummary, summarise
from pulse_frame.signal.hrv import ANALYSIS_MS, STALE_WEIGHTS_MS
from pulse_frame.vision.cell_grid import grid_shape
from pulse_frame.vision.regions import REGION_NAMES, region_mask
from tests.frames import SEED
from tests.monitor.cell_faces import colour_rows, painted_frames
from tests.signal.cell_windows import window_snr_db
from tests.stream.painted_faces import FRAME_HEIGHT_PX, FRAME_WIDTH_PX, REGION_POLYGONS

SIDES_PX = (10, 14, 20)
BPM = 72.0
RUN_S = 55.0
SHORT_RUN_S = 15.0
NOMINAL_RANGE = (0.5, 1.5)


@dataclass(frozen=True)
class ProbeRun:
    times_ms: NDArray[np.float64]
    colours: NDArray[np.float64]
    probe: CellProbe


def probed(seed: int, run_s: float) -> ProbeRun:
    probe = CellProbe()
    times: list[float] = []
    colours: list[NDArray[np.float64]] = []
    for frame in painted_frames(seed, BPM, run_s):
        probe.add(frame.rgb, frame.timestamp_ms, frame.result)
        times.append(float(frame.timestamp_ms))
        colours.append(colour_rows(frame.result))
    return ProbeRun(np.array(times), np.array(colours), probe)


@pytest.fixture(scope="module")
def run() -> ProbeRun:
    return probed(SEED, RUN_S)


def region_pixels() -> dict[str, int]:
    return {
        name: int(np.count_nonzero(region_mask(FRAME_HEIGHT_PX, FRAME_WIDTH_PX, [p])))
        for name, p in zip(REGION_NAMES, REGION_POLYGONS, strict=True)
    }


def grid_cells(side_px: int) -> int:
    return sum(int(np.prod(grid_shape(name, side_px))) for name in REGION_NAMES)


def same_summary(first: CellSummary, second: CellSummary) -> bool:
    return all(
        (math.isnan(a) and math.isnan(b)) or a == b
        for a, b in zip(
            (
                first.cells,
                first.compared,
                first.selection_gain_db,
                first.pooled_gain_db,
                first.random_gain_db,
                first.cell_px,
            ),
            (
                second.cells,
                second.compared,
                second.selection_gain_db,
                second.pooled_gain_db,
                second.random_gain_db,
                second.cell_px,
            ),
            strict=True,
        )
    )


def test_the_probe_compares_every_cell_size_on_records_held_out_in_time(
    run: ProbeRun,
) -> None:
    summary = run.probe.summary()

    assert set(summary) == set(SIDES_PX)
    for side_px in SIDES_PX:
        comparisons = run.probe.comparisons(side_px)
        assert comparisons, side_px
        assert summary[side_px].compared == len(comparisons)
        for found in comparisons:
            start_ms = float(run.times_ms[run.times_ms >= found.t_ms - ANALYSIS_MS][0])
            assert 0.0 < start_ms - found.record_end_ms <= STALE_WEIGHTS_MS, found


def test_the_probe_baseline_snr_equals_the_live_window_snr_for_the_same_window(
    run: ProbeRun,
) -> None:
    times = run.times_ms
    for side_px in SIDES_PX:
        comparisons = run.probe.comparisons(side_px)
        assert comparisons, side_px
        for found in comparisons:
            inside = (times >= found.t_ms - ANALYSIS_MS) & (times <= found.t_ms)
            expected = window_snr_db(times[inside], run.colours[inside])
            assert found.baseline_snr_db == expected, (side_px, found)


def test_every_cell_of_the_painted_regions_counts_with_about_its_nominal_pixels(
    run: ProbeRun,
) -> None:
    pixels = region_pixels()
    summary = run.probe.summary()
    for side_px in SIDES_PX:
        nominal = [
            pixels[name] / int(np.prod(grid_shape(name, side_px)))
            for name in REGION_NAMES
        ]
        low = NOMINAL_RANGE[0] * min(nominal)
        high = NOMINAL_RANGE[1] * max(nominal)
        comparisons = run.probe.comparisons(side_px)
        assert comparisons, side_px
        assert all(found.eligible_cells == grid_cells(side_px) for found in comparisons)
        assert summary[side_px].cells == grid_cells(side_px)
        assert low <= summary[side_px].cell_px <= high, (side_px, summary[side_px])


def test_where_one_side_pulses_harder_the_pooled_cells_beat_the_random_ones(
    run: ProbeRun,
) -> None:
    summary = run.probe.summary()

    for side_px in SIDES_PX:
        assert summary[side_px].selection_gain_db > 0.0, (side_px, summary[side_px])


def test_the_probe_summary_is_the_paired_medians_of_its_comparisons(
    run: ProbeRun,
) -> None:
    summary = run.probe.summary()

    for side_px in SIDES_PX:
        expected = summarise(run.probe.comparisons(side_px))
        assert same_summary(summary[side_px], expected), (side_px, summary[side_px])


def test_the_seeded_random_control_gives_the_same_summary_on_replay(
    run: ProbeRun,
) -> None:
    again = probed(SEED, RUN_S)

    for side_px in SIDES_PX:
        assert again.probe.comparisons(side_px) == run.probe.comparisons(side_px)
        assert same_summary(
            again.probe.summary()[side_px], run.probe.summary()[side_px]
        )


def test_a_probe_that_saw_too_little_for_a_held_out_record_compares_nothing() -> None:
    short = probed(SEED, SHORT_RUN_S)

    summary = short.probe.summary()

    assert set(summary) == set(SIDES_PX)
    for side_px in SIDES_PX:
        assert short.probe.comparisons(side_px) == []
        assert summary[side_px].compared == 0
        assert math.isnan(summary[side_px].selection_gain_db)
        assert math.isnan(summary[side_px].cells)
