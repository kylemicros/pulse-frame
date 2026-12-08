import math
import warnings

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import cycle_snr_db, guide_peaks, rate_band
from pulse_frame.signal.cell_selection import (
    CellComparison,
    CellRecord,
    CellSummary,
    cell_pulses,
    cell_record,
    compare_cells,
    held_out_record,
    pooled_colours,
    summarise,
    surveyed,
)
from pulse_frame.signal.filters import bandpass
from pulse_frame.signal.hrv import beat_rate_hz, region_pulses
from pulse_frame.signal.pos import pos_pulse
from pulse_frame.signal.resample import resample_uniform
from pulse_frame.signal.tracker import POS_WINDOW_S
from tests.frames import SEED
from tests.signal.cell_synthetic import (
    CELL_PX,
    CELLS,
    PARENTS,
    PULSE_DEPTH,
    SCORE_S,
    SELECT_S,
    CellRun,
    cell_run,
    uniform_depths,
    varying_depths,
)
from tests.signal.cell_windows import (
    CHANNELS,
    FS_HZ,
    held_out_comparison,
    pooled_by_hand,
    selection_record,
    window_of,
    window_snr_db,
)

PULSE_RTOL = 1e-12
SNR_RTOL = 1e-9
POOLED_RTOL = 1e-9
SAME_DB = 1e-9
DIFFERENT_DB = 1e-6
BPM = 72.0
SLOW_BPM = 50.0
SHORT_RUN_S = 33.0
SHORT_SCORE_S = (21.5, 33.0)
EXTRA_PARENT = 1
CLIP_AT = 10
DIP_AFTER = 10
CLIPPED_RED = 251.0
ENDS_MS = (10_000.0, 20_000.0, 30_000.0)
DRAW_SEED = SEED + 7


def blocked_depths() -> NDArray[np.float64]:
    return np.tile(np.repeat([2.0 * PULSE_DEPTH, 0.0], CELLS // 2), (PARENTS, 1))


def record_of(
    snrs: list[float] | NDArray[np.float64], cells: int = CELLS
) -> CellRecord:
    values = np.asarray(snrs, dtype=np.float64)
    return CellRecord(
        end_ms=0.0,
        snrs_db=tuple(values.copy() for _ in range(PARENTS)),
        eligible=tuple(np.ones(cells, dtype=np.bool_) for _ in range(PARENTS)),
    )


def first_cells(run: CellRun, cells: int) -> CellRun:
    return run.with_cells(
        tuple(sums[:, :cells] for sums in run.sums),
        tuple(counts[:, :cells] for counts in run.counts),
    )


def cell_means(run: CellRun, parent: int) -> NDArray[np.float64]:
    return run.sums[parent] / run.counts[parent][:, :, None]


def test_cell_pulses_equal_the_per_cell_resample_pos_and_bandpass_chain() -> None:
    run = cell_run(SEED, BPM, varying_depths(SEED)).between(*SELECT_S)
    means = cell_means(run, 0)

    pulses = cell_pulses(run.times_ms, means, FS_HZ)

    assert pulses.shape[0] == CELLS
    for cell in range(CELLS):
        _, rgb = resample_uniform(run.times_ms, means[:, cell, :], FS_HZ)
        expected = bandpass(pos_pulse(rgb, FS_HZ, POS_WINDOW_S), FS_HZ)
        assert pulses[cell].shape == expected.shape
        np.testing.assert_allclose(
            pulses[cell],
            expected,
            rtol=PULSE_RTOL,
            atol=PULSE_RTOL * np.abs(expected).max(),
        )


def test_each_cell_snr_uses_a_guide_from_the_other_two_baseline_parents() -> None:
    run = cell_run(SEED, BPM, varying_depths(SEED)).between(*SELECT_S)

    record = cell_record(window_of(run))

    assert record is not None
    assert record.end_ms == float(run.times_ms[-1])
    pulses = region_pulses(
        run.times_ms, run.baseline.reshape(run.times_ms.size, CHANNELS), FS_HZ
    )
    assert pulses is not None
    _, regions = pulses
    rate_hz = beat_rate_hz(regions, FS_HZ)
    for parent in range(PARENTS):
        others = np.delete(regions, parent, axis=0)
        guide = guide_peaks(
            rate_band(-others.mean(axis=0), rate_hz, FS_HZ), rate_hz, FS_HZ
        )
        means = cell_means(run, parent)
        assert record.eligible[parent].tolist() == [True] * CELLS
        for cell in range(CELLS):
            _, rgb = resample_uniform(run.times_ms, means[:, cell, :], FS_HZ)
            pulse = bandpass(pos_pulse(rgb, FS_HZ, POS_WINDOW_S), FS_HZ)
            expected = cycle_snr_db(-pulse, guide)
            assert record.snrs_db[parent][cell] == pytest.approx(
                expected, rel=SNR_RTOL
            ), (
                parent,
                cell,
            )


def test_a_window_with_a_frame_gap_gives_no_selection_record() -> None:
    run = cell_run(SEED, BPM, uniform_depths()).between(*SELECT_S)
    times = run.times_ms.copy()
    times[times.size // 2 :] += 1_500.0
    holed = CellRun(times, run.sums, run.counts, run.nominal_px)

    assert cell_record(window_of(run)) is not None
    assert cell_record(window_of(holed)) is None


def test_pooling_every_cell_by_its_pixels_reproduces_the_parent_means() -> None:
    run = cell_run(SEED, BPM, varying_depths(SEED))
    every = tuple(np.arange(CELLS) for _ in range(PARENTS))

    pooled = pooled_colours(run.sums, run.counts, every)

    np.testing.assert_allclose(pooled, run.baseline, rtol=POOLED_RTOL)
    some = tuple(np.array([1, 4, 9]) for _ in range(PARENTS))
    np.testing.assert_allclose(
        pooled_colours(run.sums, run.counts, some),
        pooled_by_hand(run, some),
        rtol=POOLED_RTOL,
    )


@pytest.mark.parametrize(
    ("snrs", "chosen"),
    [
        pytest.param(
            [10.0] * 8 + [0.0] * 8, np.arange(8), id="pulsing_cells_ranked_first"
        ),
        pytest.param(
            [0.0] * 8 + [10.0] * 8, np.arange(8, 16), id="flat_cells_ranked_first"
        ),
        pytest.param([5.0] * 16, np.arange(8), id="ties_go_to_the_lower_cell_index"),
    ],
)
def test_the_pooled_cells_are_the_top_half_of_the_earlier_record_not_the_scored_window(
    snrs: list[float], chosen: NDArray[np.intp]
) -> None:
    run = cell_run(SEED, BPM, blocked_depths())
    later = run.between(*SCORE_S)

    comparison = compare_cells(
        window_of(later), record_of(snrs), np.random.default_rng(DRAW_SEED)
    )

    assert comparison is not None
    expected = window_snr_db(
        later.times_ms, pooled_by_hand(later, tuple(chosen for _ in range(PARENTS)))
    )
    assert comparison.pooled_snr_db == pytest.approx(expected, abs=SAME_DB)
    assert comparison.baseline_snr_db == window_snr_db(later.times_ms, later.baseline)


@pytest.mark.parametrize(
    ("cells", "chosen"), [(1, 1), (2, 1), (3, 2), (15, 8), (16, 8)]
)
def test_k_is_half_the_eligible_cells_of_each_parent_rounded_up_and_at_least_one(
    cells: int, chosen: int
) -> None:
    later = first_cells(cell_run(SEED, BPM, varying_depths(SEED)), cells).between(
        *SCORE_S
    )

    comparison = compare_cells(
        window_of(later),
        record_of(-np.arange(cells, dtype=np.float64), cells),
        np.random.default_rng(DRAW_SEED),
    )

    assert comparison is not None
    picked = tuple(np.arange(chosen) for _ in range(PARENTS))
    expected = window_snr_db(later.times_ms, pooled_by_hand(later, picked))
    assert comparison.pooled_snr_db == pytest.approx(expected, abs=SAME_DB)
    assert comparison.eligible_cells == PARENTS * cells


def test_a_chosen_cell_lost_in_the_scored_window_is_dropped_and_random_keeps_k() -> (
    None
):
    later = first_cells(cell_run(SEED, BPM, varying_depths(SEED)), 3).between(*SCORE_S)
    counts = tuple(c.copy() for c in later.counts)
    sums = tuple(s.copy() for s in later.sums)
    for parent in range(PARENTS):
        means = sums[parent][DIP_AFTER, 0] / counts[parent][DIP_AFTER, 0]
        counts[parent][DIP_AFTER, 0] = 0.4 * CELL_PX
        sums[parent][DIP_AFTER, 0] = means * counts[parent][DIP_AFTER, 0]
    holed = later.with_cells(sums, counts)

    comparison = compare_cells(
        window_of(holed, later.baseline),
        record_of(-np.arange(3, dtype=np.float64), 3),
        np.random.default_rng(DRAW_SEED),
    )

    assert comparison is not None
    assert comparison.eligible_cells == PARENTS * 2
    kept = tuple(np.array([1]) for _ in range(PARENTS))
    pooled = window_snr_db(holed.times_ms, pooled_by_hand(holed, kept))
    assert comparison.pooled_snr_db == pytest.approx(pooled, abs=SAME_DB)
    single_draws = [
        window_snr_db(
            holed.times_ms,
            pooled_by_hand(holed, tuple(np.array([cell]) for cell in cells)),
        )
        for cells in np.ndindex(*(3,) * PARENTS)
        if all(cell in {1, 2} for cell in cells)
    ]
    assert len(single_draws) == 2**PARENTS
    assert any(
        comparison.random_snr_db == pytest.approx(snr, abs=SAME_DB)
        for snr in single_draws
    ), (comparison.random_snr_db, single_draws)


def test_a_parent_without_eligible_cells_means_the_window_is_not_compared() -> None:
    later = cell_run(SEED, BPM, uniform_depths()).between(*SCORE_S)
    record = record_of([1.0] * CELLS)
    eligible = list(record.eligible)
    eligible[0] = np.zeros(CELLS, dtype=np.bool_)
    empty = CellRecord(
        end_ms=record.end_ms, snrs_db=record.snrs_db, eligible=tuple(eligible)
    )

    assert (
        compare_cells(window_of(later), empty, np.random.default_rng(DRAW_SEED)) is None
    )


def test_a_window_whose_baseline_snr_is_not_finite_is_not_compared() -> None:
    run = cell_run(SEED, SLOW_BPM, uniform_depths(), run_s=SHORT_RUN_S)
    record = selection_record(run)
    later = run.between(*SHORT_SCORE_S)
    assert window_snr_db(later.times_ms, later.baseline) == -math.inf

    assert (
        compare_cells(window_of(later), record, np.random.default_rng(DRAW_SEED))
        is None
    )


def test_a_window_where_the_parents_have_no_finite_cell_snr_gives_no_record() -> None:
    short = cell_run(SEED, SLOW_BPM, uniform_depths(), run_s=SHORT_RUN_S).between(
        *SHORT_SCORE_S
    )
    assert window_snr_db(short.times_ms, short.baseline) == -math.inf

    assert surveyed(window_of(short), True).guides is not None
    assert cell_record(window_of(short)) is None


def test_each_comparison_reports_its_eligible_cells_and_median_pixels_per_cell() -> (
    None
):
    comparison = held_out_comparison(cell_run(SEED, BPM, varying_depths(SEED)), SEED)

    assert comparison.eligible_cells == PARENTS * CELLS
    assert comparison.cell_px == pytest.approx(float(CELL_PX))
    assert math.isfinite(comparison.baseline_snr_db)


def test_the_same_record_window_and_seed_give_the_same_comparison() -> None:
    run = cell_run(SEED, BPM, uniform_depths())

    first = held_out_comparison(run, DRAW_SEED)
    second = held_out_comparison(run, DRAW_SEED)

    assert first == second


def with_extra_cell(
    run: CellRun, kind: str, count: float, nominal_px: float
) -> CellRun:
    means = cell_means(run, EXTRA_PARENT)[:, 0, :].copy()
    counts = np.full(run.times_ms.size, float(CELL_PX))
    if kind == "flat":
        means[:] = means.mean(axis=0)
    if kind == "clipped":
        means[np.flatnonzero(run.keep(*SELECT_S))[CLIP_AT], 0] = CLIPPED_RED
    if kind == "dip":
        counts[np.flatnonzero(run.keep(*SCORE_S))[DIP_AFTER]] = count
    sums = list(run.sums)
    all_counts = list(run.counts)
    sums[EXTRA_PARENT] = np.concatenate(
        [run.sums[EXTRA_PARENT], (means * counts[:, None])[:, None, :]], axis=1
    )
    all_counts[EXTRA_PARENT] = np.concatenate(
        [run.counts[EXTRA_PARENT], counts[:, None]], axis=1
    )
    nominal = np.full_like(run.nominal_px, nominal_px)
    return CellRun(run.times_ms, tuple(sums), tuple(all_counts), nominal)


def with_nominal(run: CellRun, nominal_px: float) -> CellRun:
    return CellRun(
        run.times_ms, run.sums, run.counts, np.full_like(run.nominal_px, nominal_px)
    )


@pytest.mark.parametrize(
    ("kind", "count", "nominal_px"),
    [
        pytest.param("flat", float(CELL_PX), float(CELL_PX), id="flat_cell"),
        pytest.param(
            "clipped",
            float(CELL_PX),
            float(CELL_PX),
            id="clipped_in_the_earlier_window",
        ),
        pytest.param(
            "dip",
            49.0,
            float(CELL_PX),
            id="under_half_its_area_once_in_the_scored_window",
        ),
        pytest.param("dip", 24.0, 40.0, id="under_25_px_once_in_the_scored_window"),
    ],
)
def test_flat_clipped_and_under_floor_cells_are_never_chosen_or_drawn(
    kind: str, count: float, nominal_px: float
) -> None:
    run = with_nominal(cell_run(SEED, BPM, varying_depths(SEED)), nominal_px)
    extra = with_extra_cell(run, kind, count, nominal_px)

    without = held_out_comparison(run, DRAW_SEED, run.baseline)
    record = selection_record(extra, run.baseline)
    found = held_out_comparison(extra, DRAW_SEED, run.baseline)

    assert record.eligible[EXTRA_PARENT].shape == (CELLS + 1,)
    assert bool(record.eligible[EXTRA_PARENT][CELLS]) == (kind == "dip")
    assert found.eligible_cells == without.eligible_cells == PARENTS * CELLS
    assert found.baseline_snr_db == pytest.approx(without.baseline_snr_db, abs=SAME_DB)
    assert found.pooled_snr_db == pytest.approx(without.pooled_snr_db, abs=SAME_DB)
    assert found.random_snr_db == pytest.approx(without.random_snr_db, abs=SAME_DB)


@pytest.mark.parametrize(
    ("count", "nominal_px"),
    [
        pytest.param(50.0, float(CELL_PX), id="half_its_area"),
        pytest.param(25.0, 40.0, id="25_px"),
    ],
)
def test_a_cell_exactly_at_the_pixel_floor_still_counts(
    count: float, nominal_px: float
) -> None:
    run = with_nominal(cell_run(SEED, BPM, varying_depths(SEED)), nominal_px)
    extra = with_extra_cell(run, "dip", count, nominal_px)

    without = held_out_comparison(run, DRAW_SEED, run.baseline)
    found = held_out_comparison(extra, DRAW_SEED, run.baseline)

    assert found.eligible_cells == PARENTS * CELLS + 1
    assert abs(found.pooled_snr_db - without.pooled_snr_db) > DIFFERENT_DB


@pytest.mark.parametrize(
    ("analysis_start_ms", "expected_end_ms"),
    [
        pytest.param(30_000.0, 20_000.0, id="a_record_ending_at_the_start_overlaps"),
        pytest.param(30_000.5, 30_000.0, id="the_newest_record_ending_before"),
        pytest.param(60_000.0, 30_000.0, id="the_newest_of_several_fresh_records"),
        pytest.param(70_000.0, 30_000.0, id="exactly_40_s_before_still_counts"),
        pytest.param(70_000.5, None, id="every_record_over_40_s_old"),
        pytest.param(9_000.0, None, id="every_record_ends_after_the_start"),
    ],
)
def test_the_held_out_record_is_the_newest_ending_before_and_at_most_40_s_old(
    analysis_start_ms: float, expected_end_ms: float | None
) -> None:
    records = [record_of([float(k)] * CELLS) for k in range(len(ENDS_MS))]
    records = [
        CellRecord(end_ms=end_ms, snrs_db=r.snrs_db, eligible=r.eligible)
        for end_ms, r in zip(ENDS_MS, records, strict=True)
    ]

    found = held_out_record(records, analysis_start_ms)

    if expected_end_ms is None:
        assert found is None
    else:
        assert found is not None
        assert found.end_ms == expected_end_ms
        assert found is records[ENDS_MS.index(expected_end_ms)]
    assert held_out_record([], analysis_start_ms) is None


def comparison(
    baseline: float, pooled: float, random: float, cells: int, cell_px: float
) -> CellComparison:
    return CellComparison(
        t_ms=0.0,
        record_end_ms=-1.0,
        baseline_snr_db=baseline,
        pooled_snr_db=pooled,
        random_snr_db=random,
        eligible_cells=cells,
        cell_px=cell_px,
    )


def test_a_summary_of_no_comparisons_is_zero_compared_and_nan_elsewhere() -> None:
    summary = summarise([])

    assert summary.compared == 0
    for value in (
        summary.cells,
        summary.selection_gain_db,
        summary.pooled_gain_db,
        summary.random_gain_db,
        summary.cell_px,
    ):
        assert math.isnan(value)


def test_a_summary_takes_paired_medians_and_keeps_minus_infinity_windows() -> None:
    comparisons = [
        comparison(3.0, -math.inf, 1.0, 40, 90.0),
        comparison(3.0, 4.0, 2.0, 44, 100.0),
        comparison(1.0, 6.0, 2.0, 48, 120.0),
    ]

    summary = summarise(comparisons)

    assert summary == CellSummary(
        cells=44.0,
        compared=3,
        selection_gain_db=2.0,
        pooled_gain_db=1.0,
        random_gain_db=-1.0,
        cell_px=100.0,
    )


def test_an_even_count_of_gains_takes_the_mean_of_the_two_middle_ones() -> None:
    comparisons = [comparison(0.0, pooled, 0.0, 48, 100.0) for pooled in (1, 2, 4, 10)]

    summary = summarise(comparisons)

    assert summary.selection_gain_db == 3.0
    assert summary.pooled_gain_db == 3.0
    assert summary.random_gain_db == 0.0


def test_opposite_infinities_in_the_middle_give_nan_without_a_warning() -> None:
    comparisons = [
        comparison(0.0, pooled, 0.0, 48, 100.0)
        for pooled in (-math.inf, -math.inf, math.inf, math.inf)
    ]

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        summary = summarise(comparisons)

    assert math.isnan(summary.selection_gain_db)
    assert math.isnan(summary.pooled_gain_db)
    assert summary.random_gain_db == 0.0
    assert summary.compared == len(comparisons)
