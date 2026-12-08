import math
import statistics
from collections import deque
from collections.abc import Generator, Iterator, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from scipy.signal import sosfiltfilt

from pulse_frame.signal.beats import cycle_snr_db, guide_peaks, rate_band
from pulse_frame.signal.filters import (
    BUTTERWORTH_ORDER,
    PASS_HIGH_HZ,
    PASS_LOW_HZ,
    bandpass_sections,
)
from pulse_frame.signal.hrv import (
    ANALYSIS_MS,
    MIN_SEGMENT_MS,
    STALE_WEIGHTS_MS,
    beat_rate_hz,
    region_pulses,
    segment_beats,
)
from pulse_frame.signal.pos import pos_pulse, safe_divide
from pulse_frame.signal.resample import resample_uniform
from pulse_frame.signal.tracker import (
    MAX_GAP_MS,
    MAX_INPUT_FPS,
    POS_WINDOW_S,
    REGION_COUNT,
)

FS_HZ = 30.0
CADENCE_MS = 5_000.0
CELL_AREA_SHARE = 0.5
MIN_CELL_PX = 25.0
CLIPPED_LEVEL = 250.0
FLAT_SD = 1e-9
CHOSEN_SHARE = 0.5
CELLS_PER_STEP = 4
SAMPLE_CAPACITY = math.ceil(ANALYSIS_MS / 1000.0 * MAX_INPUT_FPS) + 1

type Cells = tuple[NDArray[np.intp], ...]
type Masks = tuple[NDArray[np.bool_], ...]


@dataclass(frozen=True)
class CellWindow:
    times_ms: NDArray[np.float64]
    baseline: NDArray[np.float64]
    sums: tuple[NDArray[np.float64], ...]
    counts: tuple[NDArray[np.float64], ...]
    nominal_px: NDArray[np.float64]

    @property
    def span_ms(self) -> float:
        return float(self.times_ms[-1] - self.times_ms[0])

    @property
    def gap_free(self) -> bool:
        return not bool(np.any(np.diff(self.times_ms) > MAX_GAP_MS))

    def means(self, parent: int, cells: NDArray[np.intp]) -> NDArray[np.float64]:
        return self.sums[parent][:, cells] / self.counts[parent][:, cells, None]


@dataclass(frozen=True, eq=False)
class CellRecord:
    end_ms: float
    snrs_db: tuple[NDArray[np.float64], ...]
    eligible: Masks


@dataclass(frozen=True)
class CellComparison:
    t_ms: float
    record_end_ms: float
    baseline_snr_db: float
    pooled_snr_db: float
    random_snr_db: float
    eligible_cells: int
    cell_px: float


@dataclass(frozen=True)
class CellSummary:
    cells: float
    compared: int
    selection_gain_db: float
    pooled_gain_db: float
    random_gain_db: float
    cell_px: float


NO_SUMMARY = CellSummary(
    cells=math.nan,
    compared=0,
    selection_gain_db=math.nan,
    pooled_gain_db=math.nan,
    random_gain_db=math.nan,
    cell_px=math.nan,
)


def cell_pulses(
    times_ms: NDArray[np.float64], means: NDArray[np.float64], fs_hz: float
) -> NDArray[np.float64]:
    samples, cells, _ = means.shape
    if cells == 0:
        return np.empty((0, 0))
    _, rows = resample_uniform(times_ms, means.reshape(samples, -1), fs_hz)
    pulses = np.stack(
        [pos_pulse(rgb, fs_hz, POS_WINDOW_S) for rgb in np.split(rows, cells, axis=1)]
    )
    return band_passed(pulses, fs_hz)


def band_passed(pulses: NDArray[np.float64], fs_hz: float) -> NDArray[np.float64]:
    sos = bandpass_sections(fs_hz, PASS_LOW_HZ, PASS_HIGH_HZ, BUTTERWORTH_ORDER)
    length = pulses.shape[1]
    if length < 2:
        return pulses - pulses.mean(axis=1, keepdims=True)
    padlen = min(3 * (2 * sos.shape[0] + 1), length - 1)
    return sosfiltfilt(sos, pulses, axis=1, padlen=padlen)


def steady_cells(window: CellWindow, parent: int) -> NDArray[np.bool_]:
    counts = window.counts[parent]
    floor = np.maximum(CELL_AREA_SHARE * window.nominal_px[:, parent], MIN_CELL_PX)
    counted = np.all(counts >= floor[:, None], axis=0)
    means = safe_divide(window.sums[parent], counts[:, :, None])
    unclipped = np.all(means < CLIPPED_LEVEL, axis=(0, 2))
    return counted & unclipped


def parent_guides(window: CellWindow) -> tuple[NDArray[np.intp], ...] | None:
    times = window.times_ms
    pulses = region_pulses(times, window.baseline.reshape(times.size, -1), FS_HZ)
    if pulses is None:
        return None
    _, regions = pulses
    rate_hz = beat_rate_hz(regions, FS_HZ)
    return tuple(
        guide_peaks(
            rate_band(-np.delete(regions, parent, axis=0).mean(axis=0), rate_hz, FS_HZ),
            rate_hz,
            FS_HZ,
        )
        for parent in range(regions.shape[0])
    )


def can_record(window: CellWindow) -> bool:
    return window.span_ms > MIN_SEGMENT_MS and window.gap_free


@dataclass
class CellSurvey:
    window: CellWindow
    with_snrs: bool
    guides: tuple[NDArray[np.intp], ...] | None = None
    eligible: list[NDArray[np.bool_]] = field(default_factory=list)
    snrs_db: list[NDArray[np.float64]] = field(default_factory=list)

    def steps(self) -> Iterator[None]:
        if self.with_snrs and can_record(self.window):
            self.guides = parent_guides(self.window)
        steady = [
            steady_cells(self.window, parent) for parent in range(len(self.window.sums))
        ]
        self.eligible = [np.zeros(cells.size, dtype=np.bool_) for cells in steady]
        self.snrs_db = [np.full(cells.size, -math.inf) for cells in steady]
        yield
        for parent, cells in chunks(steady):
            self.score(parent, cells)
            yield

    def score(self, parent: int, cells: NDArray[np.intp]) -> None:
        window = self.window
        pulses = cell_pulses(window.times_ms, window.means(parent, cells), FS_HZ)
        self.eligible[parent][cells] = pulses.std(axis=1) > FLAT_SD
        if self.guides is None:
            return
        guide = self.guides[parent]
        self.snrs_db[parent][cells] = [cycle_snr_db(-pulse, guide) for pulse in pulses]

    def finish(self) -> None:
        for _ in self.steps():
            pass

    def record(self) -> CellRecord | None:
        if self.guides is None or not every_parent_scored(self.snrs_db, self.eligible):
            return None
        return CellRecord(
            end_ms=float(self.window.times_ms[-1]),
            snrs_db=tuple(self.snrs_db),
            eligible=tuple(self.eligible),
        )

    def scored_eligible(self) -> Masks:
        return tuple(self.eligible)


def every_parent_scored(
    snrs_db: Sequence[NDArray[np.float64]], eligible: Sequence[NDArray[np.bool_]]
) -> bool:
    return all(
        bool(np.any(np.isfinite(snrs[cells])))
        for snrs, cells in zip(snrs_db, eligible, strict=True)
    )


def chunks(
    steady: Sequence[NDArray[np.bool_]],
) -> Iterator[tuple[int, NDArray[np.intp]]]:
    for parent, mask in enumerate(steady):
        cells = np.flatnonzero(mask)
        for first in range(0, cells.size, CELLS_PER_STEP):
            yield parent, cells[first : first + CELLS_PER_STEP]


def surveyed(window: CellWindow, with_snrs: bool) -> CellSurvey:
    survey = CellSurvey(window, with_snrs)
    survey.finish()
    return survey


def cell_record(window: CellWindow) -> CellRecord | None:
    if not can_record(window):
        return None
    return surveyed(window, with_snrs=True).record()


def held_out_record(
    records: Sequence[CellRecord], analysis_start_ms: float
) -> CellRecord | None:
    for record in reversed(records):
        age_ms = analysis_start_ms - record.end_ms
        if 0.0 < age_ms <= STALE_WEIGHTS_MS:
            return record
    return None


def window_snr_db(times_ms: NDArray[np.float64], colours: NDArray[np.float64]) -> float:
    segments = segment_beats(times_ms, colours.reshape(times_ms.size, -1), FS_HZ)
    if not segments or not segments[-1].is_open:
        return -math.inf
    return segments[-1].snr_db


def shared_cells(record: CellRecord, scored: Masks) -> Cells | None:
    if len(record.eligible) != len(scored):
        return None
    shared: list[NDArray[np.intp]] = []
    for earlier, later in zip(record.eligible, scored, strict=True):
        if earlier.shape != later.shape:
            return None
        cells = np.flatnonzero(earlier & later)
        if cells.size == 0:
            return None
        shared.append(cells)
    return tuple(shared)


def chosen_count(cells: NDArray[np.intp]) -> int:
    return max(1, math.ceil(CHOSEN_SHARE * cells.size))


def top_cells(record: CellRecord, shared: Cells) -> Cells:
    chosen: list[NDArray[np.intp]] = []
    for snrs, cells in zip(record.snrs_db, shared, strict=True):
        order = np.lexsort((cells, -snrs[cells]))
        chosen.append(np.sort(cells[order[: chosen_count(cells)]]))
    return tuple(chosen)


def drawn_cells(shared: Cells, rng: np.random.Generator) -> Cells:
    return tuple(
        np.sort(rng.choice(cells, size=chosen_count(cells), replace=False))
        for cells in shared
    )


def pooled_colours(
    sums: Sequence[NDArray[np.float64]],
    counts: Sequence[NDArray[np.float64]],
    chosen: Cells,
) -> NDArray[np.float64]:
    return np.stack(
        [
            parent_sums[:, cells].sum(axis=1)
            / parent_counts[:, cells].sum(axis=1)[:, None]
            for parent_sums, parent_counts, cells in zip(
                sums, counts, chosen, strict=True
            )
        ],
        axis=1,
    )


def median_cell_px(window: CellWindow, shared: Cells) -> float:
    pixels = np.concatenate(
        [
            counts[:, cells].mean(axis=0)
            for counts, cells in zip(window.counts, shared, strict=True)
        ]
    )
    return float(np.median(pixels))


@dataclass(frozen=True)
class Draw:
    record: CellRecord
    shared: Cells
    chosen: Cells
    drawn: Cells


def drawn_for(record: CellRecord, shared: Cells, rng: np.random.Generator) -> Draw:
    return Draw(record, shared, top_cells(record, shared), drawn_cells(shared, rng))


def comparison_of(
    window: CellWindow,
    draw: Draw,
    baseline_db: float,
    pooled_db: float,
    random_db: float,
) -> CellComparison:
    return CellComparison(
        t_ms=float(window.times_ms[-1]),
        record_end_ms=draw.record.end_ms,
        baseline_snr_db=baseline_db,
        pooled_snr_db=pooled_db,
        random_snr_db=random_db,
        eligible_cells=int(sum(cells.size for cells in draw.shared)),
        cell_px=median_cell_px(window, draw.shared),
    )


def pooled_snr_db(window: CellWindow, cells: Cells) -> float:
    return window_snr_db(
        window.times_ms, pooled_colours(window.sums, window.counts, cells)
    )


def comparison_steps(
    window: CellWindow,
    record: CellRecord,
    scored: Masks,
    rng: np.random.Generator,
) -> Generator[None, None, CellComparison | None]:
    shared = shared_cells(record, scored)
    if shared is None:
        return None
    baseline_db = window_snr_db(window.times_ms, window.baseline)
    if not math.isfinite(baseline_db):
        return None
    yield
    draw = drawn_for(record, shared, rng)
    pooled_db = pooled_snr_db(window, draw.chosen)
    yield
    random_db = pooled_snr_db(window, draw.drawn)
    return comparison_of(window, draw, baseline_db, pooled_db, random_db)


def run_to_end[T](steps: Generator[None, None, T]) -> T:
    while True:
        try:
            next(steps)
        except StopIteration as finished:
            return finished.value


def compare_cells(
    window: CellWindow, record: CellRecord, rng: np.random.Generator
) -> CellComparison | None:
    if window.span_ms <= MIN_SEGMENT_MS:
        return None
    scored = surveyed(window, with_snrs=False).scored_eligible()
    return run_to_end(comparison_steps(window, record, scored, rng))


def paired_gain_db(first: float, second: float) -> float:
    return 0.0 if first == second else first - second


def median_gain_db(first: Sequence[float], second: Sequence[float]) -> float:
    return statistics.median(
        [paired_gain_db(a, b) for a, b in zip(first, second, strict=True)]
    )


def summarise(comparisons: Sequence[CellComparison]) -> CellSummary:
    if not comparisons:
        return NO_SUMMARY
    baseline = [c.baseline_snr_db for c in comparisons]
    pooled = [c.pooled_snr_db for c in comparisons]
    random = [c.random_snr_db for c in comparisons]
    return CellSummary(
        cells=float(np.median([c.eligible_cells for c in comparisons])),
        compared=len(comparisons),
        selection_gain_db=median_gain_db(pooled, random),
        pooled_gain_db=median_gain_db(pooled, baseline),
        random_gain_db=median_gain_db(random, baseline),
        cell_px=float(np.median([c.cell_px for c in comparisons])),
    )


@dataclass(frozen=True)
class CellSample:
    t_ms: float
    baseline: NDArray[np.float64]
    sums: tuple[NDArray[np.float64], ...]
    counts: tuple[NDArray[np.float64], ...]
    nominal_px: NDArray[np.float64]


def window_from(samples: Sequence[CellSample]) -> CellWindow:
    parents = len(samples[0].sums)
    return CellWindow(
        times_ms=np.array([sample.t_ms for sample in samples]),
        baseline=np.stack([sample.baseline for sample in samples]),
        sums=tuple(
            np.stack([sample.sums[parent] for sample in samples])
            for parent in range(parents)
        ),
        counts=tuple(
            np.stack([sample.counts[parent] for sample in samples])
            for parent in range(parents)
        ),
        nominal_px=np.stack([sample.nominal_px for sample in samples]),
    )


class CellSelector:
    def __init__(self, seed: int) -> None:
        self._rng = np.random.default_rng(seed)
        self._samples: deque[CellSample] = deque(maxlen=SAMPLE_CAPACITY)
        self._records: deque[CellRecord] = deque()
        self._comparisons: list[CellComparison] = []
        self._next_due_ms: float | None = None
        self._job: Iterator[None] | None = None

    def add(
        self,
        t_ms: float,
        baseline: NDArray[np.float64],
        sums: tuple[NDArray[np.float64], ...],
        counts: tuple[NDArray[np.float64], ...],
        nominal_px: NDArray[np.float64],
    ) -> None:
        self.keep(t_ms, baseline, sums, counts, nominal_px)
        self.work()

    def keep(
        self,
        t_ms: float,
        baseline: NDArray[np.float64],
        sums: tuple[NDArray[np.float64], ...],
        counts: tuple[NDArray[np.float64], ...],
        nominal_px: NDArray[np.float64],
    ) -> None:
        if self._samples and t_ms <= self._samples[-1].t_ms:
            return
        self._samples.append(
            CellSample(
                float(t_ms),
                np.asarray(baseline, dtype=np.float64).reshape(REGION_COUNT, -1),
                sums,
                counts,
                np.asarray(nominal_px, dtype=np.float64),
            )
        )
        self._drop_old(float(t_ms))
        if self._next_due_ms is None:
            self._next_due_ms = t_ms + CADENCE_MS
        elif self._job is None and t_ms >= self._next_due_ms:
            self._next_due_ms = t_ms + CADENCE_MS
            self._job = self._measure(list(self._samples))

    def work(self) -> bool:
        if self._job is None:
            return False
        try:
            next(self._job)
        except StopIteration:
            self._job = None
        return True

    def comparisons(self) -> list[CellComparison]:
        return list(self._comparisons)

    def _drop_old(self, newest_ms: float) -> None:
        while self._samples[0].t_ms < newest_ms - ANALYSIS_MS:
            self._samples.popleft()
        oldest_useful_ms = newest_ms - ANALYSIS_MS - STALE_WEIGHTS_MS
        while self._records and self._records[0].end_ms < oldest_useful_ms:
            self._records.popleft()

    def _measure(self, samples: list[CellSample]) -> Iterator[None]:
        held = held_out_record(self._records, samples[0].t_ms)
        if samples[-1].t_ms - samples[0].t_ms <= MIN_SEGMENT_MS:
            return
        window = window_from(samples)
        if held is None and not can_record(window):
            return
        yield
        survey = CellSurvey(window, with_snrs=True)
        yield from survey.steps()
        record = survey.record()
        if record is not None:
            self._records.append(record)
        if held is None:
            return
        found = yield from comparison_steps(
            window, held, survey.scored_eligible(), self._rng
        )
        if found is not None:
            self._comparisons.append(found)
