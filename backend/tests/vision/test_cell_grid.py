from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.vision.cell_grid import (
    CELL_SIDES_PX,
    FACE_SPAN_PX,
    REGION_SHARES,
    cell_sums,
    grid_shape,
)
from pulse_frame.vision.landmarks import FaceTracker
from pulse_frame.vision.regions import (
    REGION_NAMES,
    named_region_polygons,
    region_mask,
    skin_mean,
)
from tests.frames import SEED
from tests.stream.painted_faces import FRAME_HEIGHT_PX, FRAME_WIDTH_PX, REGION_POLYGONS
from tests.vision.faces import detect_face

SIDES_PX = (10, 14, 20)
REFERENCE_SPAN_PX = 155
SIDE_SLACK = 0.25
NOMINAL_SLACK = 0.10
POOLED_RTOL = 1e-9
SHARE_RTOL = 0.02
SLANTED = np.array(
    [[0.30, 0.40], [0.52, 0.36], [0.61, 0.58], [0.41, 0.66], [0.27, 0.55]]
)
TRIANGLE = np.array([[0.20, 0.20], [0.45, 0.24], [0.28, 0.47]])
RECTANGLES = dict(zip(REGION_NAMES, REGION_POLYGONS, strict=True))


def noisy_image(seed: int) -> NDArray[np.uint8]:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (FRAME_HEIGHT_PX, FRAME_WIDTH_PX, 3), dtype=np.uint8)


def mask_of(rgb: NDArray[np.uint8], polygon: NDArray[np.float64]) -> NDArray[np.bool_]:
    return region_mask(rgb.shape[0], rgb.shape[1], [polygon]) > 0


@pytest.fixture(scope="module")
def astronaut_polygons(
    face_model: Path, astronaut_rgb: NDArray[np.uint8]
) -> Iterator[dict[str, NDArray[np.float64]]]:
    with FaceTracker(face_model) as tracker:
        yield named_region_polygons(detect_face(tracker, astronaut_rgb, 0))


def test_the_measured_sizes_are_10_14_and_20_px_at_a_155_px_face_span() -> None:
    assert tuple(CELL_SIDES_PX) == SIDES_PX
    assert FACE_SPAN_PX == REFERENCE_SPAN_PX
    assert set(REGION_SHARES) == set(REGION_NAMES)
    for name in REGION_NAMES:
        width_share, height_share = REGION_SHARES[name]
        assert 0.0 < width_share <= 1.0, (name, width_share)
        assert 0.0 < height_share <= 1.0, (name, height_share)


@pytest.mark.parametrize("name", REGION_NAMES)
def test_the_region_shares_are_the_hull_boxes_over_the_patch_span_on_the_fixture(
    astronaut_rgb: NDArray[np.uint8],
    astronaut_polygons: dict[str, NDArray[np.float64]],
    name: str,
) -> None:
    scale = np.array([astronaut_rgb.shape[1], astronaut_rgb.shape[0]], dtype=float)
    pixels = {key: polygon * scale for key, polygon in astronaut_polygons.items()}
    every_x = np.concatenate([points[:, 0] for points in pixels.values()])
    span_px = float(np.ptp(every_x))
    width_px, height_px = np.ptp(pixels[name], axis=0)

    width_share, height_share = REGION_SHARES[name]

    assert width_share == pytest.approx(width_px / span_px, rel=SHARE_RTOL)
    assert height_share == pytest.approx(height_px / span_px, rel=SHARE_RTOL)


@pytest.mark.parametrize("side_px", SIDES_PX)
@pytest.mark.parametrize("name", REGION_NAMES)
def test_each_grid_has_rows_and_columns_whose_nominal_side_is_within_a_quarter(
    name: str, side_px: int
) -> None:
    width_share, height_share = REGION_SHARES[name]
    rows, cols = grid_shape(name, side_px)

    assert rows == max(1, round(height_share * REFERENCE_SPAN_PX / side_px))
    assert cols == max(1, round(width_share * REFERENCE_SPAN_PX / side_px))
    box_area = width_share * height_share * REFERENCE_SPAN_PX**2
    nominal_side = float(np.sqrt(box_area / (rows * cols)))
    assert abs(nominal_side - side_px) <= SIDE_SLACK * side_px, (
        rows,
        cols,
        nominal_side,
    )


@pytest.mark.parametrize("name", REGION_NAMES)
def test_smaller_cells_give_more_cells_per_region(name: str) -> None:
    counts = [int(np.prod(grid_shape(name, side_px))) for side_px in SIDES_PX]

    assert counts == sorted(counts, reverse=True), counts
    assert len(set(counts)) == len(counts), counts


def polygon_cases() -> list[tuple[str, NDArray[np.float64], int, int]]:
    return [
        (label, polygon, rows, cols)
        for label, polygon in (
            *RECTANGLES.items(),
            ("slanted", SLANTED),
            ("triangle", TRIANGLE),
        )
        for rows, cols in ((4, 7), (6, 6), (3, 5), (1, 1))
    ]


@pytest.mark.parametrize(
    ("label", "polygon", "rows", "cols"),
    polygon_cases(),
    ids=[f"{case[0]}_{case[2]}x{case[3]}" for case in polygon_cases()],
)
def test_a_regions_cells_together_cover_exactly_its_mask(
    label: str, polygon: NDArray[np.float64], rows: int, cols: int
) -> None:
    rgb = noisy_image(SEED)
    mask = mask_of(rgb, polygon)

    cells = cell_sums(rgb, polygon, rows, cols)

    assert cells.sums.shape == (rows * cols, 3), label
    assert cells.counts.shape == (rows * cols,), label
    assert np.all(np.asarray(cells.counts) >= 0)
    assert int(np.sum(cells.counts)) == cv2.countNonZero(mask.astype(np.uint8))
    covered = rgb[mask].astype(np.float64).sum(axis=0)
    assert np.array_equal(np.asarray(cells.sums).sum(axis=0), covered), label


@pytest.mark.parametrize(
    ("label", "polygon", "rows", "cols"),
    polygon_cases(),
    ids=[f"{case[0]}_{case[2]}x{case[3]}" for case in polygon_cases()],
)
def test_pooling_every_cell_by_its_pixels_gives_the_region_skin_mean(
    label: str, polygon: NDArray[np.float64], rows: int, cols: int
) -> None:
    rgb = noisy_image(SEED + 1)
    expected = skin_mean(rgb, [polygon])
    assert expected is not None, label

    cells = cell_sums(rgb, polygon, rows, cols)

    pooled = np.asarray(cells.sums).sum(axis=0) / float(np.sum(cells.counts))
    assert pooled == pytest.approx(np.array(expected), rel=POOLED_RTOL), label


@pytest.mark.parametrize("side_px", SIDES_PX)
@pytest.mark.parametrize("name", REGION_NAMES)
def test_pooling_every_cell_of_a_real_face_region_gives_its_skin_mean(
    astronaut_rgb: NDArray[np.uint8],
    astronaut_polygons: dict[str, NDArray[np.float64]],
    name: str,
    side_px: int,
) -> None:
    polygon = astronaut_polygons[name]
    rows, cols = grid_shape(name, side_px)
    expected = skin_mean(astronaut_rgb, [polygon])
    assert expected is not None

    cells = cell_sums(astronaut_rgb, polygon, rows, cols)

    mask = mask_of(astronaut_rgb, polygon)
    assert int(np.sum(cells.counts)) == int(mask.sum())
    pooled = np.asarray(cells.sums).sum(axis=0) / float(np.sum(cells.counts))
    assert pooled == pytest.approx(np.array(expected), rel=POOLED_RTOL)


@pytest.mark.parametrize("side_px", SIDES_PX)
@pytest.mark.parametrize("name", REGION_NAMES)
def test_every_cell_of_a_rectangular_region_holds_at_least_half_its_nominal_area(
    name: str, side_px: int
) -> None:
    polygon = RECTANGLES[name]
    rgb = noisy_image(SEED + 2)
    rows, cols = grid_shape(name, side_px)
    mask_px = int(mask_of(rgb, polygon).sum())

    cells = cell_sums(rgb, polygon, rows, cols)

    nominal = float(cells.nominal_px)
    assert abs(nominal * rows * cols - mask_px) <= NOMINAL_SLACK * mask_px, (
        nominal,
        rows,
        cols,
        mask_px,
    )
    assert float(np.min(cells.counts)) >= 0.5 * nominal, (cells.counts, nominal)
