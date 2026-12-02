import re
from pathlib import Path

import cv2
import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.vision.landmarks import FaceLandmarks
from pulse_frame.vision.regions import (
    FOREHEAD,
    LEFT_CHEEK,
    RIGHT_CHEEK,
    region_hull,
    region_mask,
    skin_mean,
)

FILL_GOLDENS_FILE = (
    Path(__file__).resolve().parents[3]
    / "frontend"
    / "tests"
    / "support"
    / "region-fill.ts"
)
FILL_WIDTH_PX = 640
FILL_HEIGHT_PX = 480
FACE_LANDMARK_COUNT = 478
FIXED_LANDMARK_COUNT = 59
FILL_MEAN_TOLERANCE = 0.001
REGIONS = {"forehead": FOREHEAD, "left_cheek": LEFT_CHEEK, "right_cheek": RIGHT_CHEEK}
NUMBER = r"-?\d+(?:\.\d+)?"


def goldens_block(source: str, opening: str) -> str:
    start = source.index(opening) + len(opening)
    return source[start : source.index("};", start)]


def fixed_landmarks(source: str) -> dict[int, tuple[float, float]]:
    block = goldens_block(
        source, "const FIXED_LANDMARKS: Record<number, [number, number]> = {"
    )
    pattern = rf"(\d+):\s*\[\s*({NUMBER})\s*,\s*({NUMBER})\s*\]"
    return {
        int(index): (float(x), float(y)) for index, x, y in re.findall(pattern, block)
    }


def backend_fill(source: str) -> dict[str, tuple[int, tuple[float, float, float]]]:
    block = goldens_block(
        source, "export const BACKEND_FILL: Record<PatchName, FilledRegion> = {"
    )
    pattern = (
        rf"(\w+):\s*\{{\s*count:\s*(\d+),\s*mean:\s*"
        rf"\[\s*({NUMBER})\s*,\s*({NUMBER})\s*,\s*({NUMBER})\s*\]\s*\}}"
    )
    return {
        name: (int(count), (float(red), float(green), float(blue)))
        for name, count, red, green, blue in re.findall(pattern, block)
    }


def gradient_frame() -> NDArray[np.uint8]:
    y, x = np.mgrid[0:FILL_HEIGHT_PX, 0:FILL_WIDTH_PX]
    return np.stack((x % 256, y % 256, (3 * x + 5 * y) % 256), axis=-1).astype(np.uint8)


def fixed_face(marks: dict[int, tuple[float, float]]) -> FaceLandmarks:
    points = np.zeros((FACE_LANDMARK_COUNT, 2), dtype=np.float64)
    for index, point in marks.items():
        points[index] = point
    return FaceLandmarks(
        points=points,
        width=FILL_WIDTH_PX,
        height=FILL_HEIGHT_PX,
        in_frame=np.ones(FACE_LANDMARK_COUNT, dtype=np.bool_),
    )


@pytest.fixture(scope="module")
def goldens_source() -> str:
    return FILL_GOLDENS_FILE.read_text(encoding="utf-8")


def test_fill_goldens_list_every_fixed_landmark_and_region(goldens_source: str) -> None:
    assert len(fixed_landmarks(goldens_source)) == FIXED_LANDMARK_COUNT
    assert set(backend_fill(goldens_source)) == set(REGIONS)


@pytest.mark.parametrize("name", list(REGIONS))
def test_region_fill_matches_the_shared_fill_goldens(
    goldens_source: str, name: str
) -> None:
    face = fixed_face(fixed_landmarks(goldens_source))
    expected_count, expected_mean = backend_fill(goldens_source)[name]
    hull = region_hull(face, REGIONS[name])
    assert hull is not None
    mask = region_mask(FILL_HEIGHT_PX, FILL_WIDTH_PX, [hull])
    mean = skin_mean(gradient_frame(), [hull])
    assert mean is not None
    assert cv2.countNonZero(mask) == expected_count
    assert mean == pytest.approx(expected_mean, abs=FILL_MEAN_TOLERANCE)
