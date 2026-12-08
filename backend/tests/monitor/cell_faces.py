from collections.abc import Callable, Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pulse_frame.monitor.processor import FrameResult
from pulse_frame.signal.tracker import Reading, RegionColours
from pulse_frame.vision.regions import region_mask, skin_mean
from tests.signal.cell_synthetic import PIXEL_NOISE_DN, PULSE_DEPTH, frame_steps_ms
from tests.signal.synthetic import PULSE_SIGNATURE, REGION_DC, harmonic_wave
from tests.stream.painted_faces import (
    BACKGROUND,
    FRAME_HEIGHT_PX,
    FRAME_WIDTH_PX,
    REGION_POLYGONS,
)

STRONG_DEPTH = 2.0 * PULSE_DEPTH
HARMONIC = 0.3
ACQUIRING = Reading(state="acquiring", bpm=None, quality_db=None)

type DepthMap = Callable[[NDArray[np.bool_]], NDArray[np.float32]]


def left_half_pulsing(mask: NDArray[np.bool_]) -> NDArray[np.float32]:
    columns = np.flatnonzero(mask.any(axis=0))
    middle = (columns[0] + columns[-1] + 1) / 2.0
    depth = np.zeros(mask.shape, dtype=np.float32)
    depth[:, : int(np.floor(middle))] = STRONG_DEPTH
    return depth


@dataclass(frozen=True)
class PaintedRegion:
    rows: slice
    cols: slice
    mask: NDArray[np.bool_]
    base: NDArray[np.float32]
    depth: NDArray[np.float32]


class CellFacePainter:
    def __init__(self, seed: int, depth_map: DepthMap) -> None:
        self._rng = np.random.default_rng(seed)
        self._frame = np.full(
            (FRAME_HEIGHT_PX, FRAME_WIDTH_PX, 3), BACKGROUND, dtype=np.uint8
        )
        self._background = np.array(BACKGROUND, dtype=np.float32)
        self._regions = [
            painted_region(polygon, colour, depth_map)
            for polygon, colour in zip(REGION_POLYGONS, REGION_DC, strict=True)
        ]

    def paint(self, wave: float) -> NDArray[np.uint8]:
        signature = PULSE_SIGNATURE.astype(np.float32)
        for region in self._regions:
            gain = 1.0 + region.depth[:, :, None] * np.float32(wave) * signature
            noise = self._rng.standard_normal(region.base.shape, dtype=np.float32)
            values = region.base * gain + noise * np.float32(PIXEL_NOISE_DN)
            values = np.where(region.mask[:, :, None], values, self._background)
            self._frame[region.rows, region.cols] = np.clip(
                np.rint(values), 0, 255
            ).astype(np.uint8)
        return self._frame.copy()


def painted_region(
    polygon: NDArray[np.float64], colour: NDArray[np.float64], depth_map: DepthMap
) -> PaintedRegion:
    full = region_mask(FRAME_HEIGHT_PX, FRAME_WIDTH_PX, [polygon]) > 0
    ys, xs = np.nonzero(full)
    rows = slice(int(ys.min()), int(ys.max()) + 1)
    cols = slice(int(xs.min()), int(xs.max()) + 1)
    mask = full[rows, cols]
    base = np.broadcast_to(colour.astype(np.float32), (*mask.shape, 3)).copy()
    return PaintedRegion(rows, cols, mask, base, depth_map(mask))


def frame_result(rgb: NDArray[np.uint8]) -> FrameResult:
    means = [skin_mean(rgb, [polygon]) for polygon in REGION_POLYGONS]
    forehead, left_cheek, right_cheek = means
    assert forehead is not None and left_cheek is not None and right_cheek is not None
    return FrameResult(
        face=True,
        regions=list(REGION_POLYGONS),
        moving=False,
        motion_share=0.0,
        reading=ACQUIRING,
        colours=RegionColours(
            forehead=forehead, left_cheek=left_cheek, right_cheek=right_cheek
        ),
    )


@dataclass(frozen=True)
class PaintedFrame:
    timestamp_ms: int
    rgb: NDArray[np.uint8]
    result: FrameResult


def painted_frames(
    seed: int, bpm: float, run_s: float, depth_map: DepthMap = left_half_pulsing
) -> Iterator[PaintedFrame]:
    rng = np.random.default_rng(seed)
    times = np.round(frame_steps_ms(rng, run_s)).astype(np.int64)
    seconds = (times - times[0]) / 1000.0
    phase = rng.uniform(0.0, 2.0 * np.pi)
    waves = harmonic_wave(2.0 * np.pi * bpm / 60.0 * seconds + phase, HARMONIC)
    painter = CellFacePainter(seed, depth_map)
    for t_ms, wave in zip(times.tolist(), waves.tolist(), strict=True):
        rgb = painter.paint(wave)
        yield PaintedFrame(t_ms, rgb, frame_result(rgb))


def colour_rows(result: FrameResult) -> NDArray[np.float64]:
    assert result.colours is not None
    return np.array([list(triple) for triple in result.colours.triples()])
