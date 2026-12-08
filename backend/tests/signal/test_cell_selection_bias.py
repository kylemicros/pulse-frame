import math

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.cell_selection import CellComparison
from tests.frames import SEED
from tests.signal.cell_synthetic import (
    CELLS,
    PARENTS,
    PULSE_DEPTH,
    Artefact,
    CellRun,
    cell_run,
    no_depths,
    uniform_depths,
    varying_depths,
)
from tests.signal.cell_windows import held_out_comparison, recorded_comparison

SEEDS = tuple(SEED + k for k in range(16))
NULL_SEEDS = tuple(SEED + k for k in range(128))
VARYING_BPMS = (50.0, 72.0, 110.0)
UNIFORM_BPM = 72.0
POOLED_OVER_BASELINE_DB = 1.5
POOLED_OVER_RANDOM_DB = 3.0
UNIFORM_SLACK_DB = 1.0
RANDOM_SHARE_SLACK_DB = 1.5
CHOSEN_SHARE = 0.5
SELECTION_BIAS_LIMIT_DB = 1.0
MAX_SKIPPED_SHARE = 0.05
FLICKER_1_3_HZ_AT_PULSE_DEPTH = Artefact(rate_hz=1.3, depth=PULSE_DEPTH)


def gains(
    comparisons: list[CellComparison],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    baseline = np.array([c.baseline_snr_db for c in comparisons])
    pooled = np.array([c.pooled_snr_db for c in comparisons])
    random = np.array([c.random_snr_db for c in comparisons])
    assert np.all(np.isfinite(baseline)), baseline
    return pooled - baseline, pooled - random, random - baseline


def shown(values: NDArray[np.float64]) -> str:
    return (
        f"median {np.median(values):.2f} dB, p90 {np.percentile(values, 90):.2f} dB,"
        f" min {np.min(values):.2f} dB, max {np.max(values):.2f} dB"
    )


@pytest.mark.parametrize("bpm", VARYING_BPMS)
def test_where_depth_varies_the_pooled_cells_beat_the_baseline_and_random(
    bpm: float,
) -> None:
    comparisons = [
        held_out_comparison(cell_run(seed, bpm, varying_depths(seed)), seed)
        for seed in SEEDS
    ]

    over_baseline, over_random, _ = gains(comparisons)
    print(f"pooled minus baseline: {shown(over_baseline)}")
    print(f"pooled minus random: {shown(over_random)}")
    assert float(np.median(over_baseline)) >= POOLED_OVER_BASELINE_DB, shown(
        over_baseline
    )
    assert float(np.median(over_random)) >= POOLED_OVER_RANDOM_DB, shown(over_random)
    assert np.all(over_random > 0.0), over_random


def test_with_uniform_depth_pooled_matches_random_and_both_lose_the_pixel_share() -> (
    None
):
    comparisons = [
        held_out_comparison(cell_run(seed, UNIFORM_BPM, uniform_depths()), seed)
        for seed in SEEDS
    ]

    _, over_random, random_over_baseline = gains(comparisons)
    chosen = math.ceil(CHOSEN_SHARE * CELLS)
    share_db = 10.0 * math.log10(chosen / CELLS)
    print(f"pooled minus random: {shown(over_random)}")
    print(f"random minus baseline: {shown(random_over_baseline)}")
    assert abs(float(np.median(over_random))) <= UNIFORM_SLACK_DB, shown(over_random)
    assert (
        abs(float(np.median(random_over_baseline)) - share_db) <= RANDOM_SHARE_SLACK_DB
    ), shown(random_over_baseline)
    assert all(c.eligible_cells == PARENTS * CELLS for c in comparisons)


def no_pulse_comparisons(
    runs: list[tuple[int, CellRun]],
) -> tuple[list[CellComparison], int]:
    found = [recorded_comparison(run, seed) for seed, run in runs]
    kept = [comparison for comparison in found if comparison is not None]
    return kept, len(found) - len(kept)


def test_without_a_pulse_the_selection_bias_stays_within_a_decibel() -> None:
    comparisons, skipped = no_pulse_comparisons(
        [(seed, cell_run(seed, None, no_depths())) for seed in NULL_SEEDS]
    )

    _, over_random, _ = gains(comparisons)
    print(f"no pulse, {skipped} seeds without a record, pooled minus random:")
    print(shown(over_random))
    assert skipped <= MAX_SKIPPED_SHARE * len(NULL_SEEDS), skipped
    assert float(np.median(over_random)) <= SELECTION_BIAS_LIMIT_DB, shown(over_random)


def test_a_1_3_hz_flicker_at_pulse_depth_keeps_the_bias_within_a_decibel() -> None:
    comparisons, skipped = no_pulse_comparisons(
        [
            (
                seed,
                cell_run(
                    seed, None, no_depths(), artefact=FLICKER_1_3_HZ_AT_PULSE_DEPTH
                ),
            )
            for seed in SEEDS
        ]
    )

    _, over_random, _ = gains(comparisons)
    print(f"flicker, {skipped} seeds without a record, pooled minus random:")
    print(shown(over_random))
    assert skipped <= MAX_SKIPPED_SHARE * len(SEEDS), skipped
    assert float(np.median(over_random)) <= SELECTION_BIAS_LIMIT_DB, shown(over_random)
