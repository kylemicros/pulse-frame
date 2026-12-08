import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pulse_frame.signal.cell_selection import (
    CADENCE_MS,
    CellComparison,
    CellRecord,
    CellSummary,
    CellWindow,
    cell_record,
    compare_cells,
    held_out_record,
    summarise,
)
from pulse_frame.signal.hrv import ANALYSIS_MS, segment_beats
from tests.signal.cell_synthetic import (
    CELLS,
    SCORE_S,
    SELECT_S,
    CellRun,
    cell_run,
    no_depths,
    uniform_depths,
)

FS_HZ = 30.0
CHANNELS = 9
SESSION_S = 360.0
CHOSEN_SHARE = 0.5
UNIFORM_BPM = 72.0
SESSION_CONDITIONS: dict[
    str, tuple[float | None, Callable[[], NDArray[np.float64]]]
] = {
    "no_pulse": (None, no_depths),
    "uniform": (UNIFORM_BPM, uniform_depths),
}


def window_of(run: CellRun, baseline: NDArray[np.float64] | None = None) -> CellWindow:
    return CellWindow(
        times_ms=run.times_ms,
        baseline=run.baseline if baseline is None else baseline,
        sums=run.sums,
        counts=run.counts,
        nominal_px=run.nominal_px,
    )


def selection_record(
    run: CellRun, baseline: NDArray[np.float64] | None = None
) -> CellRecord:
    earlier = run.between(*SELECT_S)
    kept = None if baseline is None else baseline[run.keep(*SELECT_S)]
    record = cell_record(window_of(earlier, kept))
    assert record is not None, "The selection window gave no record."
    return record


def scored(
    run: CellRun,
    record: CellRecord,
    seed: int,
    baseline: NDArray[np.float64] | None = None,
) -> CellComparison:
    later = run.between(*SCORE_S)
    kept = None if baseline is None else baseline[run.keep(*SCORE_S)]
    comparison = compare_cells(
        window_of(later, kept), record, np.random.default_rng(seed)
    )
    assert comparison is not None, "The scoring window was not compared."
    return comparison


def held_out_comparison(
    run: CellRun, seed: int, baseline: NDArray[np.float64] | None = None
) -> CellComparison:
    return scored(run, selection_record(run, baseline), seed, baseline)


def session_comparisons(run: CellRun, seed: int) -> list[CellComparison]:
    rng = np.random.default_rng(seed)
    times = run.times_ms
    records: list[CellRecord] = []
    found: list[CellComparison] = []
    next_ms = float(times[0]) + CADENCE_MS
    for t_ms in times.tolist():
        if t_ms < next_ms:
            continue
        next_ms = t_ms + CADENCE_MS
        keep = (times >= t_ms - ANALYSIS_MS) & (times <= t_ms)
        window = window_of(
            CellRun(
                times[keep],
                tuple(sums[keep] for sums in run.sums),
                tuple(counts[keep] for counts in run.counts),
                run.nominal_px[keep],
            )
        )
        record = held_out_record(records, float(times[keep][0]))
        comparison = None if record is None else compare_cells(window, record, rng)
        if comparison is not None:
            found.append(comparison)
        fresh = cell_record(window)
        if fresh is not None:
            records.append(fresh)
    return found


@dataclass(frozen=True)
class SessionBound:
    summaries: tuple[CellSummary, ...]

    @property
    def compared(self) -> list[int]:
        return [summary.compared for summary in self.summaries]

    @property
    def selection_gains_db(self) -> NDArray[np.float64]:
        return np.array([summary.selection_gain_db for summary in self.summaries])

    @property
    def pooled_spreads_db(self) -> NDArray[np.float64]:
        share_db = 10.0 * math.log10(math.ceil(CHOSEN_SHARE * CELLS) / CELLS)
        pooled = np.array([summary.pooled_gain_db for summary in self.summaries])
        return np.abs(pooled - share_db)

    @property
    def selection_p95_db(self) -> float:
        return float(np.percentile(self.selection_gains_db, 95))

    @property
    def pooled_spread_p95_db(self) -> float:
        return float(np.percentile(self.pooled_spreads_db, 95))


def measure_session_bound(
    seeds: Sequence[int], condition: str, session_s: float = SESSION_S
) -> SessionBound:
    bpm, depths = SESSION_CONDITIONS[condition]
    return SessionBound(
        tuple(
            summarise(
                session_comparisons(cell_run(seed, bpm, depths(), session_s), seed)
            )
            for seed in seeds
        )
    )


def recorded_comparison(run: CellRun, seed: int) -> CellComparison | None:
    record = cell_record(window_of(run.between(*SELECT_S)))
    return None if record is None else scored(run, record, seed)


def window_snr_db(times_ms: NDArray[np.float64], colours: NDArray[np.float64]) -> float:
    segments = segment_beats(times_ms, colours.reshape(times_ms.size, CHANNELS), FS_HZ)
    if not segments or not segments[-1].is_open:
        return -math.inf
    return segments[-1].snr_db


def pooled_by_hand(
    run: CellRun, chosen: tuple[NDArray[np.intp], ...]
) -> NDArray[np.float64]:
    return np.stack(
        [
            sums[:, cells].sum(axis=1) / counts[:, cells].sum(axis=1)[:, None]
            for sums, counts, cells in zip(run.sums, run.counts, chosen, strict=True)
        ],
        axis=1,
    )
