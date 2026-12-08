import numpy as np
from numpy.typing import NDArray

from pulse_frame.monitor.processor import FrameResult
from pulse_frame.signal.cell_selection import (
    CellComparison,
    CellSelector,
    CellSummary,
    summarise,
)
from pulse_frame.vision.cell_grid import (
    CELL_SIDES_PX,
    CellSums,
    grid_shape,
    region_cells,
)
from pulse_frame.vision.regions import REGION_NAMES

CONTROL_SEED = 20261208


class CellProbe:
    def __init__(self) -> None:
        self._selectors = {
            side_px: CellSelector(CONTROL_SEED + side_px) for side_px in CELL_SIDES_PX
        }
        self._turn = 0

    def add(
        self, rgb: NDArray[np.uint8], timestamp_ms: int, result: FrameResult
    ) -> None:
        if result.colours is None or len(result.regions) != len(REGION_NAMES):
            return
        baseline = np.array(result.colours.triples(), dtype=np.float64)
        per_region = [
            region_cells(
                rgb,
                polygon,
                [grid_shape(name, side_px) for side_px in CELL_SIDES_PX],
            )
            for name, polygon in zip(REGION_NAMES, result.regions, strict=True)
        ]
        for size, selector in enumerate(self._selectors.values()):
            cells = [region[size] for region in per_region]
            selector.keep(
                float(timestamp_ms),
                baseline,
                tuple(found.sums for found in cells),
                tuple(found.counts for found in cells),
                nominal_pixels(cells),
            )
        self._work_one()

    def comparisons(self, side_px: int) -> list[CellComparison]:
        return self._selectors[side_px].comparisons()

    def summary(self) -> dict[int, CellSummary]:
        return {
            side_px: summarise(selector.comparisons())
            for side_px, selector in self._selectors.items()
        }

    def _work_one(self) -> None:
        selectors = list(self._selectors.values())
        for offset in range(len(selectors)):
            index = (self._turn + offset) % len(selectors)
            if selectors[index].work():
                self._turn = (index + 1) % len(selectors)
                return


def nominal_pixels(cells: list[CellSums]) -> NDArray[np.float64]:
    return np.array([found.nominal_px for found in cells], dtype=np.float64)
