import json
import math
from collections.abc import Callable
from typing import Any

import pytest

from pulse_frame.signal.cross import HALVES_AGREEMENT_BPM
from pulse_frame.signal.errors import SignalError
from pulse_frame.signal.tracker import MAX_INPUT_FPS
from tests.pulse_goldens import (
    FILE_BYTES_LIMIT,
    FIXTURES,
    GATE_NAMES,
    GOLDENS_PREFIX,
    LONG_RUN_LIMIT,
    PIN_ABS_TOL,
    PIN_REL_TOL,
    WINDOW_CASE_NAMES,
    bandpass_goldens,
    call_fault,
    chain_golden,
    constants_golden,
    fault_goldens,
    file_text,
    files_on_disk,
    filter_golden,
    gate_golden,
    golden_mismatches,
    listed_files,
    longest_run,
    pos_cases,
    pos_golden,
    resample_goldens,
    stored_case,
    unit_variance_goldens,
    window_estimate,
)

STAGE_BUILDERS: dict[str, Callable[[], list[dict[str, Any]]]] = {
    "resample": resample_goldens,
    "bandpass": bandpass_goldens,
    "unitVariance": unit_variance_goldens,
}
POS_CASES = pos_cases()
FAULTS = fault_goldens()
PAIRWISE_UNROLL_ROWS = 8
PAIRWISE_BLOCK_ROWS = 128
RESIDUE_PEAK = 1e-12
LOOKS = ("full", "firstHalf", "secondHalf")


def assert_matches(expected: Any, actual: Any, abs_tol: float = PIN_ABS_TOL) -> None:
    mismatches = golden_mismatches(expected, actual, PIN_REL_TOL, abs_tol)
    assert not mismatches, "\n".join(mismatches[:10])


def gate(stored_goldens: dict[str, Any], name: str) -> dict[str, Any]:
    return next(gate for gate in stored_goldens["gates"] if gate["name"] == name)


def test_golden_files_on_disk_are_exactly_the_listed_parts() -> None:
    assert files_on_disk(GOLDENS_PREFIX) == sorted(listed_files(GOLDENS_PREFIX))


def test_each_golden_file_passes_the_scanner_limits_and_reads_back_exactly() -> None:
    for file_name in listed_files(GOLDENS_PREFIX):
        text = (FIXTURES / file_name).read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < FILE_BYTES_LIMIT, file_name
        assert longest_run(text) <= LONG_RUN_LIMIT, file_name
        assert file_text(json.loads(text)) == text, file_name


def test_golden_constants_equal_the_python_constants(
    stored_goldens: dict[str, Any],
) -> None:
    assert stored_goldens["constants"] == constants_golden()
    assert stored_goldens["constants"]["maxInputFps"] == MAX_INPUT_FPS


def test_stored_band_filter_sections_and_gain_match_scipy(
    stored_goldens: dict[str, Any],
) -> None:
    assert_matches(stored_goldens["filter"], filter_golden())


@pytest.mark.parametrize("stage", list(STAGE_BUILDERS), ids=list(STAGE_BUILDERS))
def test_stage_golden_matches_the_python_stage(
    stored_goldens: dict[str, Any], stage: str
) -> None:
    assert_matches(stored_goldens["stages"][stage], STAGE_BUILDERS[stage]())


@pytest.mark.parametrize("index", list(range(len(POS_CASES))))
def test_pos_golden_matches_the_python_pos_relative_to_each_case_peak(
    stored_goldens: dict[str, Any], index: int
) -> None:
    expected = stored_goldens["stages"]["pos"][index]
    peak = max((abs(value) for value in expected["pulse"]), default=0.0)
    assert_matches(
        expected, pos_golden(*POS_CASES[index]), PIN_ABS_TOL * min(peak, 1.0)
    )


def test_pos_goldens_hold_rounding_residue_windows_past_both_summation_blocks(
    stored_goldens: dict[str, Any],
) -> None:
    residue_windows = [
        min(len(case["rgb"]), math.ceil(case["windowS"] * case["fsHz"]))
        for case in stored_goldens["stages"]["pos"]
        if 0.0 < max(abs(value) for value in case["pulse"]) < RESIDUE_PEAK
    ]
    assert any(
        PAIRWISE_UNROLL_ROWS < rows <= PAIRWISE_BLOCK_ROWS for rows in residue_windows
    )
    assert any(rows > PAIRWISE_BLOCK_ROWS for rows in residue_windows)


def test_chain_golden_matches_the_python_stages_on_the_stored_frames(
    stored_goldens: dict[str, Any],
) -> None:
    assert_matches(
        stored_goldens["stages"]["chain"],
        chain_golden(stored_case(stored_goldens, "rate_90")),
    )


@pytest.mark.parametrize("name", WINDOW_CASE_NAMES, ids=list(WINDOW_CASE_NAMES))
def test_window_estimate_golden_matches_the_python_estimate_on_the_stored_frames(
    stored_goldens: dict[str, Any], name: str
) -> None:
    expected = next(
        window
        for window in stored_goldens["stages"]["windows"]
        if window["case"] == name
    )
    assert_matches(expected, window_estimate(stored_case(stored_goldens, name)))


@pytest.mark.parametrize("name", GATE_NAMES, ids=list(GATE_NAMES))
def test_gate_golden_matches_the_python_estimate_and_gates(
    stored_goldens: dict[str, Any], name: str
) -> None:
    assert_matches(gate(stored_goldens, name), gate_golden(name))


def test_flank_golden_is_unreliable_through_the_flank_check_alone(
    stored_goldens: dict[str, Any],
) -> None:
    flank = gate(stored_goldens, "flank_decides")
    assert flank["full"]["flank"]
    assert not flank["reliable"]
    for look in LOOKS:
        gates = flank[look]["gates"]
        assert gates["regionsAgree"] and gates["prominent"] and gates["unambiguous"]
    halves_gap = abs(flank["firstHalf"]["bpm"] - flank["secondHalf"]["bpm"])
    assert halves_gap <= HALVES_AGREEMENT_BPM


def test_halves_golden_is_unreliable_through_the_halves_rule_alone(
    stored_goldens: dict[str, Any],
) -> None:
    halves = gate(stored_goldens, "halves_disagree")
    assert all(halves[look]["passes"] for look in LOOKS)
    halves_gap = abs(halves["firstHalf"]["bpm"] - halves["secondHalf"]["bpm"])
    assert halves_gap > HALVES_AGREEMENT_BPM
    assert not halves["reliable"]


@pytest.mark.parametrize(
    "index",
    list(range(len(FAULTS))),
    ids=[f"{fault['call']}-{index}" for index, fault in enumerate(FAULTS)],
)
def test_fault_golden_raises_the_same_code_as_the_python_checks(
    stored_goldens: dict[str, Any], index: int
) -> None:
    fault = stored_goldens["faults"][index]
    assert {key: value for key, value in fault.items() if key != "code"} == (
        FAULTS[index]
    )
    with pytest.raises(SignalError) as raised:
        call_fault(fault)
    assert raised.value.code == fault["code"]
