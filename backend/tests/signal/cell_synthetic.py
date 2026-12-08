from dataclasses import dataclass
from typing import Self

import numpy as np
from numpy.typing import NDArray

from tests.signal.synthetic import PULSE_SIGNATURE, REGION_DC, harmonic_wave

PARENTS = 3
CELLS = 16
CELL_PX = 100
PIXEL_NOISE_DN = 4.0
PULSE_DEPTH = 0.0018
HARMONIC = 0.3
STEP_RANGE_MS = (28.0, 38.0)
START_MS = 50_000.0
SELECT_S = (0.0, 20.0)
SCORE_S = (21.0, 41.0)
RUN_S = 41.0
ARTEFACT_DIRECTION = np.array([1.0, -0.5, -0.5])
ARTEFACT_GAINS = (0.2, 1.8)


@dataclass(frozen=True)
class Artefact:
    rate_hz: float
    depth: float


@dataclass(frozen=True)
class CellRun:
    times_ms: NDArray[np.float64]
    sums: tuple[NDArray[np.float64], ...]
    counts: tuple[NDArray[np.float64], ...]
    nominal_px: NDArray[np.float64]

    @property
    def baseline(self) -> NDArray[np.float64]:
        return np.stack(
            [
                sums.sum(axis=1) / counts.sum(axis=1)[:, None]
                for sums, counts in zip(self.sums, self.counts, strict=True)
            ],
            axis=1,
        )

    def keep(self, first_s: float, last_s: float) -> NDArray[np.bool_]:
        seconds = (self.times_ms - self.times_ms[0]) / 1000.0
        return (seconds >= first_s) & (seconds <= last_s)

    def between(self, first_s: float, last_s: float) -> Self:
        keep = self.keep(first_s, last_s)
        return type(self)(
            self.times_ms[keep],
            tuple(sums[keep] for sums in self.sums),
            tuple(counts[keep] for counts in self.counts),
            self.nominal_px[keep],
        )

    def with_cells(
        self,
        sums: tuple[NDArray[np.float64], ...],
        counts: tuple[NDArray[np.float64], ...],
    ) -> Self:
        return type(self)(self.times_ms, sums, counts, self.nominal_px)


def frame_steps_ms(rng: np.random.Generator, run_s: float) -> NDArray[np.float64]:
    count = int(run_s * 1000.0 / STEP_RANGE_MS[0]) + 2
    steps = rng.uniform(*STEP_RANGE_MS, count)
    times = START_MS + np.concatenate(([0.0], np.cumsum(steps)))
    return times[times - START_MS <= run_s * 1000.0 + STEP_RANGE_MS[1]]


def cell_run(
    seed: int,
    bpm: float | None,
    depths: NDArray[np.float64],
    run_s: float = RUN_S,
    artefact: Artefact | None = None,
) -> CellRun:
    rng = np.random.default_rng(seed)
    times = frame_steps_ms(rng, run_s)
    seconds = (times - times[0]) / 1000.0
    wave = np.zeros_like(seconds)
    if bpm is not None:
        phase = rng.uniform(0.0, 2.0 * np.pi)
        wave = harmonic_wave(2.0 * np.pi * bpm / 60.0 * seconds + phase, HARMONIC)
    shared = np.zeros_like(seconds)
    gains = rng.uniform(*ARTEFACT_GAINS, (PARENTS, CELLS))
    if artefact is not None:
        phase = rng.uniform(0.0, 2.0 * np.pi)
        shared = artefact.depth * np.sin(
            2.0 * np.pi * artefact.rate_hz * seconds + phase
        )
    noise_sd = PIXEL_NOISE_DN / np.sqrt(CELL_PX)
    sums = []
    counts = []
    for parent in range(PARENTS):
        pulse = (
            depths[parent][None, :, None]
            * wave[:, None, None]
            * PULSE_SIGNATURE[None, None, :]
        )
        flicker = (
            gains[parent][None, :, None]
            * shared[:, None, None]
            * ARTEFACT_DIRECTION[None, None, :]
        )
        clean = REGION_DC[parent][None, None, :] * (1.0 + pulse + flicker)
        means = clean + rng.normal(0.0, noise_sd, clean.shape)
        sums.append(means * CELL_PX)
        counts.append(np.full(means.shape[:2], float(CELL_PX)))
    nominal = np.full((times.size, PARENTS), float(CELL_PX))
    return CellRun(times, tuple(sums), tuple(counts), nominal)


def varying_depths(seed: int) -> NDArray[np.float64]:
    rng = np.random.default_rng(seed + 1)
    half = np.repeat([2.0 * PULSE_DEPTH, 0.0], CELLS // 2)
    return np.stack([rng.permutation(half) for _ in range(PARENTS)])


def uniform_depths() -> NDArray[np.float64]:
    return np.full((PARENTS, CELLS), PULSE_DEPTH)


def no_depths() -> NDArray[np.float64]:
    return np.zeros((PARENTS, CELLS))
