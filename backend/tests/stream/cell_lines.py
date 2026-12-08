import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.monitor.cell_probe import CellProbe
from pulse_frame.monitor.processor import FrameResult
from pulse_frame.signal.errors import SignalError
from pulse_frame.stream.app import create_app
from pulse_frame.vision.errors import VisionError
from tests.frames import SEED, TRUE_BPM, pulse_timestamps, pulsed_frame
from tests.stream.beat_signal import caught_app_records, line_fields
from tests.stream.jpegs import encode_jpeg
from tests.stream.wire import (
    FakeClock,
    Turn,
    app_records,
    open_stream,
    outline_points,
    recording_factory,
)

CELL_EVENT = "cell_signal_close"
FAILED_EVENT = "cell_probe_failed"
SIDES_PX = (10, 14, 20)
FIELD_STEMS = (
    "cells",
    "compared",
    "selection_gain_db",
    "pooled_gain_db",
    "random_gain_db",
    "cell_px",
)
CELL_FIELDS = frozenset(f"{stem}_{side}" for stem in FIELD_STEMS for side in SIDES_PX)
COUNT_FIELDS = frozenset(f"compared_{side}" for side in SIDES_PX)
PULSE_PHASE = 0.3
JPEG_QUALITY = 90
SECOND_MS = 1000.0
NUMBER = re.compile(r"nan|-?inf|-?\d+(\.\d+)?")


@dataclass
class ProbeSpy:
    fail_at: int | None = None
    error: SignalError | VisionError | None = None
    built: int = 0
    adds: int = 0
    seen: list[int] = field(default_factory=list)

    def install(self, patch: pytest.MonkeyPatch) -> None:
        original_init = CellProbe.__init__
        original_add = CellProbe.add
        spy = self

        def init(probe: CellProbe) -> None:
            spy.built += 1
            original_init(probe)

        def add(
            probe: CellProbe,
            rgb: NDArray[np.uint8],
            timestamp_ms: int,
            result: FrameResult,
        ) -> None:
            spy.adds += 1
            spy.seen.append(timestamp_ms)
            if spy.adds == spy.fail_at and spy.error is not None:
                raise spy.error
            original_add(probe, rgb, timestamp_ms, result)

        patch.setattr(CellProbe, "__init__", init)
        patch.setattr(CellProbe, "add", add)


@dataclass(frozen=True)
class CellSession:
    turns: list[list[str]]
    records: list[logging.LogRecord]
    results: list[FrameResult]
    spy: ProbeSpy


def pulsed_session(
    rgb: NDArray[np.uint8], run_s: float
) -> tuple[list[int], list[bytes]]:
    rng = np.random.default_rng(SEED)
    times = pulse_timestamps(rng, run_s)
    jpegs = [
        encode_jpeg(
            pulsed_frame(rgb, rng, TRUE_BPM, PULSE_PHASE, t / SECOND_MS), JPEG_QUALITY
        )
        for t in times
    ]
    return times, jpegs


def run_cell_session(
    model: Path,
    times: Sequence[int],
    jpegs: Sequence[bytes],
    diagnostics: bool,
    spy: ProbeSpy | None = None,
) -> CellSession:
    watcher = ProbeSpy() if spy is None else spy
    factory = recording_factory(model)
    clock = FakeClock()
    app = create_app(processor_factory=factory, clock=clock, diagnostics=diagnostics)
    with pytest.MonkeyPatch.context() as patch:
        watcher.install(patch)
        with caught_app_records() as records, open_stream(app, clock) as stream:
            previous = times[0]
            for t_ms, jpeg in zip(times, jpegs, strict=True):
                stream.send_frame(t_ms, jpeg, (t_ms - previous) / SECOND_MS)
                previous = t_ms
            turns = [turn.texts for turn in stream.turns]
        caught = list(records)
    return CellSession(turns, caught, list(factory.latest.results), watcher)


def sent_outline_points(turns: list[list[str]]) -> list[list[float]]:
    return outline_points([Turn(texts) for texts in turns])


def cell_records(records: list[logging.LogRecord]) -> list[logging.LogRecord]:
    return app_records(records, CELL_EVENT)


def failed_records(records: list[logging.LogRecord]) -> list[logging.LogRecord]:
    return app_records(records, FAILED_EVENT)


def cell_fields(message: str) -> dict[str, str]:
    return line_fields(message, CELL_EVENT)


def assert_cell_values(fields: dict[str, str]) -> None:
    allowed = CELL_FIELDS | {"event"}
    assert set(fields) == allowed, sorted(set(fields) ^ allowed)
    for name in CELL_FIELDS:
        text = fields[name]
        if name in COUNT_FIELDS:
            assert text.isdigit(), f"{name}={text} is not a whole number"
        else:
            assert NUMBER.fullmatch(text), f"{name}={text} is not a plain number"
