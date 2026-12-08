import numpy as np
import pytest

from pulse_frame.signal.cell_selection import CellComparison, CellSelector
from pulse_frame.signal.hrv import ANALYSIS_MS, STALE_WEIGHTS_MS
from tests.frames import SEED
from tests.signal.cell_synthetic import CellRun, cell_run, varying_depths
from tests.signal.cell_windows import session_comparisons, window_snr_db

SELECTOR_SEED = 5
BPM = 72.0
LONG_RUN_S = 60.0
BEFORE_GAP_S = 25.0
AFTER_GAP_S = 50.0
GAP_MS = 50_000.0
CADENCE_MS = (4_900.0, 5_100.0)
MIN_COMPARISONS = 3


def fed(run: CellRun, seed: int = SELECTOR_SEED) -> CellSelector:
    selector = CellSelector(seed)
    for index, t_ms in enumerate(run.times_ms):
        selector.add(
            float(t_ms),
            run.baseline[index],
            tuple(sums[index] for sums in run.sums),
            tuple(counts[index] for counts in run.counts),
            run.nominal_px[index],
        )
    return selector


def joined(first: CellRun, second: CellRun, gap_ms: float) -> CellRun:
    shift = float(first.times_ms[-1]) + gap_ms - float(second.times_ms[0])
    return CellRun(
        np.concatenate([first.times_ms, second.times_ms + shift]),
        tuple(
            np.concatenate(pair) for pair in zip(first.sums, second.sums, strict=True)
        ),
        tuple(
            np.concatenate(pair)
            for pair in zip(first.counts, second.counts, strict=True)
        ),
        np.concatenate([first.nominal_px, second.nominal_px]),
    )


def analysis_start_ms(run: CellRun, t_ms: float) -> float:
    times = run.times_ms
    return float(times[times >= t_ms - ANALYSIS_MS][0])


def assert_held_out(run: CellRun, comparisons: list[CellComparison]) -> None:
    for found in comparisons:
        age_ms = analysis_start_ms(run, found.t_ms) - found.record_end_ms
        assert 0.0 < age_ms <= STALE_WEIGHTS_MS, (found.t_ms, found.record_end_ms)


@pytest.fixture(scope="module")
def long_run() -> CellRun:
    return cell_run(SEED, BPM, varying_depths(SEED), run_s=LONG_RUN_S)


@pytest.fixture(scope="module")
def long_comparisons(long_run: CellRun) -> list[CellComparison]:
    return fed(long_run).comparisons()


def test_a_minute_of_cells_gives_comparisons_every_5_s_each_scored_on_a_held_out_record(
    long_run: CellRun, long_comparisons: list[CellComparison]
) -> None:
    assert len(long_comparisons) >= MIN_COMPARISONS, long_comparisons
    assert_held_out(long_run, long_comparisons)
    stamps = [found.t_ms for found in long_comparisons]
    assert set(stamps) <= set(long_run.times_ms.tolist())
    steps = np.diff(stamps)
    assert np.all((steps >= CADENCE_MS[0]) & (steps <= CADENCE_MS[1])), steps


def test_the_baseline_snr_of_each_comparison_is_the_live_window_snr_of_the_same_window(
    long_run: CellRun, long_comparisons: list[CellComparison]
) -> None:
    times = long_run.times_ms
    assert long_comparisons
    for found in long_comparisons:
        inside = (times >= found.t_ms - ANALYSIS_MS) & (times <= found.t_ms)
        expected = window_snr_db(times[inside], long_run.baseline[inside])
        assert found.baseline_snr_db == expected, found


def test_where_pulse_depth_varies_the_streamed_pooled_cells_beat_the_random_cells(
    long_comparisons: list[CellComparison],
) -> None:
    gains = [c.pooled_snr_db - c.random_snr_db for c in long_comparisons]

    assert gains
    assert float(np.median(gains)) > 0.0, gains


def test_the_seeded_random_control_repeats_on_replay(
    long_run: CellRun, long_comparisons: list[CellComparison]
) -> None:
    assert fed(long_run).comparisons() == long_comparisons


def test_a_record_from_before_a_long_gap_is_never_used_after_it() -> None:
    run = joined(
        cell_run(SEED, BPM, varying_depths(SEED), run_s=BEFORE_GAP_S),
        cell_run(SEED + 1, BPM, varying_depths(SEED), run_s=AFTER_GAP_S),
        GAP_MS,
    )
    resumed_ms = float(run.times_ms[0]) + BEFORE_GAP_S * 1000.0 + GAP_MS - 1_000.0

    comparisons = fed(run).comparisons()

    after = [found for found in comparisons if found.t_ms > resumed_ms]
    assert after, comparisons
    assert_held_out(run, comparisons)
    assert all(found.record_end_ms > resumed_ms for found in comparisons), comparisons


def test_the_session_copy_used_for_the_bounds_matches_the_selector_exactly(
    long_run: CellRun, long_comparisons: list[CellComparison]
) -> None:
    copied = session_comparisons(long_run, SELECTOR_SEED)

    assert len(long_comparisons) >= MIN_COMPARISONS
    assert copied == long_comparisons
