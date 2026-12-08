from collections.abc import Mapping

from pulse_frame.signal.cell_selection import CellSummary
from pulse_frame.stream.beat_signal import number
from pulse_frame.vision.cell_grid import CELL_SIDES_PX

CELL_PLACES = 2
CELL_STEMS = (
    "cells",
    "compared",
    "selection_gain_db",
    "pooled_gain_db",
    "random_gain_db",
    "cell_px",
)
CELL_FIELDS = tuple(
    f"{stem}_{side_px}" for side_px in CELL_SIDES_PX for stem in CELL_STEMS
)
CELL_SIGNAL_CLOSE_FORMAT = " ".join(
    ("event=cell_signal_close", *(f"{name}=%s" for name in CELL_FIELDS))
)


def size_fields(summary: CellSummary) -> dict[str, str]:
    return {
        "cells": number(summary.cells, CELL_PLACES),
        "compared": str(summary.compared),
        "selection_gain_db": number(summary.selection_gain_db, CELL_PLACES),
        "pooled_gain_db": number(summary.pooled_gain_db, CELL_PLACES),
        "random_gain_db": number(summary.random_gain_db, CELL_PLACES),
        "cell_px": number(summary.cell_px, CELL_PLACES),
    }


def cell_close_args(summaries: Mapping[int, CellSummary]) -> tuple[str, ...]:
    fields = {
        f"{stem}_{side_px}": text
        for side_px in CELL_SIDES_PX
        for stem, text in size_fields(summaries[side_px]).items()
    }
    return tuple(fields[name] for name in CELL_FIELDS)
