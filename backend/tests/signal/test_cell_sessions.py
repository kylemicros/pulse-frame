import numpy as np

from tests.frames import SEED
from tests.signal.cell_windows import SessionBound, measure_session_bound

MIN_COMPARISONS = 60
SESSION_SEEDS = tuple(SEED + k for k in range(3))
MEASURED_NO_PULSE_P95_DB = 1.15
MEASURED_UNIFORM_POOLED_SPREAD_P95_DB = 0.52
READING_BOUND_DB = max(1.0, MEASURED_NO_PULSE_P95_DB)


def assert_whole_sessions(bound: SessionBound) -> None:
    assert len(bound.summaries) == len(SESSION_SEEDS)
    assert all(count >= MIN_COMPARISONS for count in bound.compared), bound.compared


def test_a_no_pulse_session_stays_within_the_reading_bound() -> None:
    bound = measure_session_bound(SESSION_SEEDS, "no_pulse")

    gains = bound.selection_gains_db
    print(f"no pulse sessions: selection {np.round(gains, 2)}, {bound.compared}")
    assert_whole_sessions(bound)
    assert float(np.median(gains)) <= READING_BOUND_DB, gains


def test_a_uniform_depth_session_stays_within_the_reading_bound_and_pixel_share() -> (
    None
):
    bound = measure_session_bound(SESSION_SEEDS, "uniform")

    gains = bound.selection_gains_db
    spreads = bound.pooled_spreads_db
    print(
        f"uniform sessions: selection {np.round(gains, 2)},"
        f" spread {np.round(spreads, 2)}, {bound.compared}"
    )
    assert_whole_sessions(bound)
    assert float(np.median(gains)) <= READING_BOUND_DB, gains
    assert float(np.median(spreads)) <= MEASURED_UNIFORM_POOLED_SPREAD_P95_DB, spreads
