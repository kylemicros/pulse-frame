import math

import pytest

from pulse_frame.signal.cell_selection import CellSummary, summarise
from pulse_frame.stream.cell_signal import CELL_SIGNAL_CLOSE_FORMAT, cell_close_args
from tests.stream.cell_lines import (
    CELL_FIELDS,
    COUNT_FIELDS,
    SIDES_PX,
    assert_cell_values,
    cell_fields,
)

PLACES_SLACK = 0.0051
MEASURED = {
    10: CellSummary(
        cells=97.5,
        compared=61,
        selection_gain_db=1.234,
        pooled_gain_db=0.5,
        random_gain_db=-2.75,
        cell_px=98.25,
    ),
    14: CellSummary(
        cells=44.0,
        compared=7,
        selection_gain_db=-math.inf,
        pooled_gain_db=-math.inf,
        random_gain_db=0.125,
        cell_px=187.0,
    ),
    20: summarise([]),
}


def line_of(summary: dict[int, CellSummary]) -> str:
    return CELL_SIGNAL_CLOSE_FORMAT % cell_close_args(summary)


def test_the_close_line_names_exactly_the_aggregate_fields_of_each_size() -> None:
    fields = cell_fields(line_of(MEASURED))

    assert_cell_values(fields)
    assert set(fields) == CELL_FIELDS | {"event"}


@pytest.mark.parametrize("side_px", SIDES_PX)
def test_the_close_line_carries_the_summary_numbers_of_each_size(side_px: int) -> None:
    fields = cell_fields(line_of(MEASURED))
    summary = MEASURED[side_px]

    assert fields[f"compared_{side_px}"] == str(summary.compared)
    for stem, value in (
        ("cells", summary.cells),
        ("selection_gain_db", summary.selection_gain_db),
        ("pooled_gain_db", summary.pooled_gain_db),
        ("random_gain_db", summary.random_gain_db),
        ("cell_px", summary.cell_px),
    ):
        logged = float(fields[f"{stem}_{side_px}"])
        if math.isnan(value):
            assert math.isnan(logged), (stem, fields)
        elif math.isinf(value):
            assert logged == value, (stem, fields)
        else:
            assert logged == pytest.approx(value, abs=PLACES_SLACK), (stem, fields)


def test_a_session_without_comparisons_logs_zero_compared_and_nan_everywhere_else() -> (
    None
):
    empty = summarise([])

    fields = cell_fields(line_of(dict.fromkeys(SIDES_PX, empty)))

    for name in CELL_FIELDS:
        if name in COUNT_FIELDS:
            assert fields[name] == "0", fields
        else:
            assert fields[name] == "nan", fields


def test_every_close_argument_is_one_plain_token() -> None:
    args = cell_close_args(MEASURED)

    assert len(args) == len(CELL_FIELDS)
    assert all(isinstance(arg, str) for arg in args), args
    assert all(len(arg.split()) == 1 for arg in args), args
    assert "[" not in line_of(MEASURED)
