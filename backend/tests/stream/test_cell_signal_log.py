import math
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.errors import SignalError
from pulse_frame.vision.errors import VisionError
from tests.monitor.cell_faces import colour_rows
from tests.signal.cell_windows import window_snr_db
from tests.stream.beat_signal import CLOSE_EVENT, close_records
from tests.stream.cell_lines import (
    CELL_EVENT,
    COUNT_FIELDS,
    FAILED_EVENT,
    SIDES_PX,
    CellSession,
    ProbeSpy,
    assert_cell_values,
    cell_fields,
    cell_records,
    failed_records,
    pulsed_session,
    run_cell_session,
    sent_outline_points,
)
from tests.stream.wire import (
    STANDARD_RECORD_FIELDS,
    byte_needles,
    event_names,
    frame_message,
    leaked_points,
    rendered,
)

SESSION_S = 50.0
WINDOW_MS = 20_000.0
FAIL_RUN_FRAMES = 300
FAIL_AT_ADD = 50
COLOUR_PLACES = 4
BLANK_FRAMES = 1850
BLANK_STEP_MS = 66
COMPARED_SIDE_PX = 20
GAIN_STEMS = ("selection_gain_db", "pooled_gain_db", "random_gain_db")
FAILURES = [
    pytest.param(
        SignalError("BAD_VALUES", "detail", "action"), "BAD_VALUES", id="signal_error"
    ),
    pytest.param(
        VisionError("DETECTION_FAILED", "detail", "action"),
        "DETECTION_FAILED",
        id="vision_error",
    ),
]

type Frames = tuple[list[int], list[bytes]]


@pytest.fixture(scope="module")
def frames(astronaut_rgb: NDArray[np.uint8]) -> Frames:
    return pulsed_session(astronaut_rgb, SESSION_S)


@pytest.fixture(scope="module")
def quiet(face_model: Path, frames: Frames) -> CellSession:
    times, jpegs = frames
    return run_cell_session(face_model, times, jpegs, diagnostics=False)


@pytest.fixture(scope="module")
def measured(face_model: Path, frames: Frames) -> CellSession:
    times, jpegs = frames
    return run_cell_session(face_model, times, jpegs, diagnostics=True)


def with_colours(session: CellSession) -> list[int]:
    return [k for k, result in enumerate(session.results) if result.colours is not None]


def the_cell_line(session: CellSession) -> dict[str, str]:
    found = cell_records(session.records)
    assert len(found) == 1, [record.getMessage() for record in found]
    return cell_fields(found[0].getMessage())


def test_with_diagnostics_off_no_cell_probe_is_built_or_called(
    quiet: CellSession,
) -> None:
    assert quiet.turns
    assert with_colours(quiet), "The session measured no face colours."
    assert quiet.spy.built == 0
    assert quiet.spy.adds == 0
    assert cell_records(quiet.records) == []
    assert failed_records(quiet.records) == []


def test_with_diagnostics_on_every_reply_is_byte_identical_to_diagnostics_off(
    quiet: CellSession, measured: CellSession
) -> None:
    assert len(measured.turns) == len(quiet.turns)
    for index, (on, off) in enumerate(zip(measured.turns, quiet.turns, strict=True)):
        assert on == off, f"turn {index} differs"


def test_on_a_small_face_the_probe_sees_every_coloured_frame_and_compares_only_20_px(
    measured: CellSession, frames: Frames
) -> None:
    times, _ = frames
    coloured = with_colours(measured)
    colours = np.array([colour_rows(measured.results[k]) for k in coloured])
    stamps = np.array([float(times[k]) for k in coloured])
    newest = stamps >= stamps[-1] - WINDOW_MS
    assert math.isfinite(window_snr_db(stamps[newest], colours[newest]))

    assert measured.spy.built == 1
    assert measured.spy.adds == len(coloured)
    assert measured.spy.seen == [times[k] for k in coloured]
    fields = the_cell_line(measured)
    assert int(fields[f"compared_{COMPARED_SIDE_PX}"]) >= 1, fields
    for side_px in SIDES_PX:
        if side_px == COMPARED_SIDE_PX:
            continue
        assert fields[f"compared_{side_px}"] == "0", fields
        for stem in GAIN_STEMS:
            assert fields[f"{stem}_{side_px}"] == "nan", fields


def test_the_cell_close_line_comes_once_with_only_aggregate_numbers(
    measured: CellSession,
) -> None:
    (record,) = cell_records(measured.records)
    fields = cell_fields(record.getMessage())

    assert_cell_values(fields)
    assert set(record.__dict__) <= STANDARD_RECORD_FIELDS, record.__dict__
    assert record.exc_info is None
    assert record.stack_info is None
    args = record.args if isinstance(record.args, tuple) else ()
    assert all(isinstance(arg, str) and len(arg.split()) == 1 for arg in args), args
    assert failed_records(measured.records) == []
    names = event_names(measured.records)
    assert names.index(CELL_EVENT) < names.index("connection_closed"), names[-4:]


def test_the_cell_close_line_carries_no_frame_bytes_outline_points_or_colours(
    measured: CellSession, frames: Frames
) -> None:
    times, jpegs = frames
    (record,) = cell_records(measured.records)
    line = rendered(record)

    sent_points = sent_outline_points(measured.turns)
    raw_points = [
        [float(value) for value in point]
        for result in measured.results
        for patch in result.patches.values()
        if patch.outline is not None
        for point in patch.outline
    ]
    assert sent_points, "The session sent no outline to leak."
    assert leaked_points(line, sent_points) == [], line
    assert leaked_points(line, raw_points) == [], line
    colours = [
        value
        for result in measured.results
        if result.colours is not None
        for triple in result.colours.triples()
        for value in triple
    ]
    assert colours, "The session measured no colour to leak."
    for value in colours:
        assert repr(value) not in line, line
        assert f"{value:.{COLOUR_PLACES}f}" not in line, line
    needles = [
        needle
        for t_ms, jpeg in zip(times[:2], jpegs[:2], strict=True)
        for needle in byte_needles(frame_message(t_ms, jpeg))
    ]
    assert not [needle for needle in needles if needle in line], line
    assert "array(" not in line
    assert "[" not in record.getMessage()


@pytest.mark.parametrize(("error", "code"), FAILURES)
def test_a_failing_probe_logs_one_coded_line_turns_off_and_leaves_every_reply_unchanged(
    face_model: Path,
    frames: Frames,
    quiet: CellSession,
    error: SignalError | VisionError,
    code: str,
) -> None:
    times, jpegs = frames
    spy = ProbeSpy(fail_at=FAIL_AT_ADD, error=error)

    session = run_cell_session(
        face_model,
        times[:FAIL_RUN_FRAMES],
        jpegs[:FAIL_RUN_FRAMES],
        diagnostics=True,
        spy=spy,
    )

    assert len(with_colours(session)) > FAIL_AT_ADD
    assert session.turns == quiet.turns[:FAIL_RUN_FRAMES]
    assert spy.adds == FAIL_AT_ADD
    found = failed_records(session.records)
    assert [record.getMessage() for record in found] == [
        f"event={FAILED_EVENT} code={code}"
    ]
    assert found[0].exc_info is None
    assert set(found[0].__dict__) <= STANDARD_RECORD_FIELDS, found[0].__dict__


def test_a_faceless_session_logs_one_cell_close_line_of_nan_after_the_beat_signal_close(
    face_model: Path, blank_jpeg: bytes
) -> None:
    times = [1_000 + k * BLANK_STEP_MS for k in range(BLANK_FRAMES)]

    session = run_cell_session(
        face_model, times, [blank_jpeg] * len(times), diagnostics=True
    )

    assert session.spy.built == 1
    assert session.spy.adds == 0
    assert len(close_records(session.records)) == 1
    names = [
        name
        for name in event_names(session.records)
        if name in {CLOSE_EVENT, CELL_EVENT, "connection_closed"}
    ]
    assert names == [CLOSE_EVENT, CELL_EVENT, "connection_closed"], names
    fields = the_cell_line(session)
    assert_cell_values(fields)
    for name, text in fields.items():
        if name == "event":
            continue
        assert text == ("0" if name in COUNT_FIELDS else "nan"), fields
