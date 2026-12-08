from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from pulse_frame.vision.landmarks import RGB_CHANNELS
from pulse_frame.vision.regions import region_mask

CELL_SIDES_PX = (10, 14, 20)
FACE_SPAN_PX = 155
REGION_SHARES: dict[str, tuple[float, float]] = {
    "forehead": (0.7424, 0.1820),
    "left_cheek": (0.3654, 0.3927),
    "right_cheek": (0.3497, 0.3985),
}

type GridShape = tuple[int, int]


@dataclass(frozen=True)
class CellSums:
    sums: NDArray[np.float64]
    counts: NDArray[np.float64]
    nominal_px: float


@dataclass(frozen=True)
class PixelBox:
    left: int
    top: int
    width: int
    height: int


def grid_shape(name: str, side_px: int) -> GridShape:
    width_share, height_share = REGION_SHARES[name]
    rows = max(1, round(height_share * FACE_SPAN_PX / side_px))
    cols = max(1, round(width_share * FACE_SPAN_PX / side_px))
    return rows, cols


def cell_sums(
    rgb: NDArray[np.uint8], polygon: NDArray[np.float64], rows: int, cols: int
) -> CellSums:
    return region_cells(rgb, polygon, ((rows, cols),))[0]


def region_cells(
    rgb: NDArray[np.uint8],
    polygon: NDArray[np.float64],
    shapes: Sequence[GridShape],
) -> list[CellSums]:
    height, width = rgb.shape[:2]
    box = pixel_box(polygon, width, height)
    mask = region_mask(height, width, [polygon])
    top, left = max(box.top, 0), max(box.left, 0)
    bottom = min(box.top + box.height, height)
    right = min(box.left + box.width, width)
    inside = mask[top:bottom, left:right] > 0
    ys, xs = np.nonzero(inside)
    pixels = rgb[top:bottom, left:right][inside].astype(np.float64)
    rows_from_top = ys + (top - box.top)
    cols_from_left = xs + (left - box.left)
    return [
        grid_cells(rows_from_top, cols_from_left, pixels, box, shape)
        for shape in shapes
    ]


def pixel_box(polygon: NDArray[np.float64], width: int, height: int) -> PixelBox:
    scale = np.array([width, height], dtype=np.float64)
    corners = np.round(polygon * scale).astype(np.int32)
    left, top, box_width, box_height = cv2.boundingRect(corners)
    return PixelBox(left, top, box_width, box_height)


def grid_cells(
    rows_from_top: NDArray[np.intp],
    cols_from_left: NDArray[np.intp],
    pixels: NDArray[np.float64],
    box: PixelBox,
    shape: GridShape,
) -> CellSums:
    rows, cols = shape
    cells = rows * cols
    labels = (rows_from_top * rows // box.height) * cols + (
        cols_from_left * cols // box.width
    )
    counts = np.bincount(labels, minlength=cells).astype(np.float64)
    sums = np.stack(
        [
            np.bincount(labels, weights=pixels[:, channel], minlength=cells)
            for channel in range(RGB_CHANNELS)
        ],
        axis=1,
    )
    return CellSums(sums, counts, box.width * box.height / cells)
