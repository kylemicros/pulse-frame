import json
from collections import Counter
from typing import Any

import numpy as np
import pytest
from scipy.signal import find_peaks

from pulse_frame.signal.beats import MIN_IBI_MS, SNR_FLOOR_DB, Interval
from pulse_frame.signal.bpm_range import RANGE_SEED
from pulse_frame.signal.errors import SignalError
from pulse_frame.signal.hrv import BLOCK_MS, MIN_BLOCK_RUNS, numbered_runs
from pulse_frame.signal.pos import pos_pulse
from pulse_frame.signal.resample import resample_uniform
from pulse_frame.signal.tracker import MAX_GAP_MS, POS_WINDOW_S, REGION_NAMES
from tests.hrv_goldens import (
    FS_HZ,
    GOLDENS_PREFIX,
    STAGE_BUILDERS,
    STAGE_NAMES,
    UINT32_MASK,
    WIDE_HIGHS,
    WINDOW_PICKS,
    call_fault,
    constants_golden,
    fault_goldens,
    file_text,
    files_on_disk,
    lemire_draws,
    listed_files,
    stored_hrv_case,
    uint32_stream,
    window_arrays,
    window_golden,
)
from tests.pulse_goldens import (
    FILE_BYTES_LIMIT,
    FIXTURES,
    LONG_RUN_LIMIT,
    PIN_ABS_TOL,
    PIN_REL_TOL,
    RESIDUE_PEAK,
    golden_mismatches,
    longest_run,
)

WINDOW_NAMES = tuple(WINDOW_PICKS)
FAULTS = fault_goldens()
DENSE_CHAIN_INTERVALS = 400
FLAT_REGION = REGION_NAMES.index("left_cheek")
NEAR_DB = 1.5
FIVE_DB = 5.0
TIE_CASES = ("ties_within_distance", "ties_over_distance", "plateaus_within_distance")


def assert_matches(expected: Any, actual: Any) -> None:
    mismatches = golden_mismatches(expected, actual, PIN_REL_TOL, PIN_ABS_TOL)
    assert not mismatches, "\n".join(mismatches[:10])


def stored_window(stored_hrv_goldens: dict[str, Any], name: str) -> dict[str, Any]:
    return next(w for w in stored_hrv_goldens["windows"] if w["name"] == name)


def test_hrv_golden_files_on_disk_are_exactly_the_listed_parts() -> None:
    on_disk = files_on_disk()
    assert on_disk == sorted(listed_files())
    assert all(name.startswith(GOLDENS_PREFIX) for name in on_disk)


def test_each_hrv_golden_file_passes_the_scanner_limits_and_reads_back_exactly() -> (
    None
):
    for file_name in listed_files():
        text = (FIXTURES / file_name).read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < FILE_BYTES_LIMIT, file_name
        assert longest_run(text) <= LONG_RUN_LIMIT, file_name
        assert file_text(json.loads(text)) == text, file_name


def test_hrv_golden_constants_equal_the_python_constants(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    assert stored_hrv_goldens["constants"] == constants_golden()


def without_ties(stage: str, golden: dict[str, Any]) -> dict[str, Any]:
    if stage != "peaks":
        return golden
    kept = [case for case in golden["findPeaks"] if case["name"] not in TIE_CASES]
    return {**golden, "findPeaks": kept}


def stored_peak_case(stored_hrv_goldens: dict[str, Any], name: str) -> dict[str, Any]:
    cases = stored_hrv_goldens["stages"]["peaks"]["findPeaks"]
    return next(case for case in cases if case["name"] == name)


@pytest.mark.parametrize("stage", STAGE_NAMES, ids=list(STAGE_NAMES))
def test_hrv_stage_golden_matches_the_python_stage(
    stored_hrv_goldens: dict[str, Any], stage: str
) -> None:
    assert_matches(
        without_ties(stage, stored_hrv_goldens["stages"][stage]),
        without_ties(stage, STAGE_BUILDERS[stage]()),
    )


@pytest.mark.parametrize("name", TIE_CASES, ids=list(TIE_CASES))
def test_peak_tie_golden_matches_scipy_find_peaks(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    case = stored_peak_case(stored_hrv_goldens, name)
    peaks, _ = find_peaks(case["input"], distance=case["distance"])
    assert peaks.tolist() == case["peaks"]


@pytest.mark.parametrize("name", WINDOW_NAMES, ids=list(WINDOW_NAMES))
def test_beat_window_golden_matches_the_python_beat_path_on_the_stored_frames(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    expected = stored_window(stored_hrv_goldens, name)
    case = stored_hrv_case(stored_hrv_goldens, expected["case"])
    assert_matches(expected, window_golden(name, case))


def test_t_table_covers_every_run_count_one_alternation_block_can_hold(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    table = stored_hrv_goldens["stages"]["tTable"]
    dense = [
        Interval(start_ms=k * MIN_IBI_MS, end_ms=(k + 1) * MIN_IBI_MS, flag="ok")
        for k in range(DENSE_CHAIN_INTERVALS)
    ]
    newest_end_ms = dense[-1].end_ms
    blocks = Counter(
        int((newest_end_ms - run[-1].end_ms) // BLOCK_MS)
        for _, run in numbered_runs(dense, 3)
    )
    assert table["firstRunCount"] == MIN_BLOCK_RUNS - 1
    assert table["lastRunCount"] == max(blocks.values())
    assert len(table["limits"]) == table["lastRunCount"] - table["firstRunCount"] + 1


def test_every_alternation_limit_in_the_goldens_is_inside_the_t_table(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    table = stored_hrv_goldens["stages"]["tTable"]
    labels = stored_hrv_goldens["stages"]["labels"]
    rows = [(len(case["values"]), case["limit"]) for case in labels["alternation"]]
    rows += [
        (block["runs"], block["limit"])
        for gate in labels["alternationGate"]
        for block in gate["blocks"]
    ]
    for runs, limit in rows:
        inside = table["firstRunCount"] <= runs <= table["lastRunCount"]
        assert (limit is not None) == inside
        if inside:
            assert limit == table["limits"][runs - table["firstRunCount"]]


def test_beat_windows_cover_the_dropped_blocked_released_doubled_and_halved_guesses(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    windows = {w["name"]: w for w in stored_hrv_goldens["windows"]}
    pulseless = windows["pulseless_54"]
    assert pulseless["agreeing"] == [True, False, True]
    assert abs(pulseless["firstRateHz"] - pulseless["rateHz"]) * 60.0 > 10.0
    assert not pulseless["halfInSearch"]
    assert not pulseless["segments"][-1]["unverified"]
    blocked = windows["blocked_110"]
    assert blocked["halfInSearch"] and blocked["lock"] is None
    assert not blocked["holdsTrueRate"]
    released = windows["released_110"]
    assert released["holdsTrueRate"]
    assert released["lock"] < stored_hrv_goldens["constants"]["doubledLockLimit"]
    doubled = windows["doubled_60"]
    assert doubled["doubled"] and doubled["segments"][-1]["doubled"]
    assert doubled["lock"] >= stored_hrv_goldens["constants"]["doubledLockLimit"]
    halved = windows["halved_100"]
    truth = stored_hrv_case(stored_hrv_goldens, "halved_100")["truth"]["bpm"]
    assert halved["rateHz"] * 60.0 == pytest.approx(truth / 2.0, abs=3.0)


def test_beat_windows_cover_a_window_near_the_beat_floor_and_one_near_five_db(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    windows = {w["name"]: w for w in stored_hrv_goldens["windows"]}
    near_floor = windows["near_0db_110"]["snrDb"]
    near_five = windows["near_5db_54"]["snrDb"]
    assert SNR_FLOOR_DB < near_floor < SNR_FLOOR_DB + NEAR_DB
    assert abs(near_five - FIVE_DB) < NEAR_DB
    assert windows["near_0db_110"]["beatsMs"]


def test_lock_gap_golden_blocks_the_guess_while_its_minute_holds_the_gap(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    held, cleared = stored_hrv_goldens["stages"]["lockGap"]["checks"]
    limit = stored_hrv_goldens["constants"]["doubledLockLimit"]
    assert held["segment"]["unverified"] and cleared["segment"]["unverified"]
    assert held["widestStepMs"] > MAX_GAP_MS
    assert held["lock"] < limit
    assert not held["holdsTrueRate"]
    assert cleared["widestStepMs"] <= MAX_GAP_MS
    assert cleared["holdsTrueRate"]


def test_alternation_gate_golden_drops_the_reading_only_for_the_strong_swing(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    gates = {
        gate["name"]: gate
        for gate in stored_hrv_goldens["stages"]["labels"]["alternationGate"]
    }
    assert gates["strong"]["alternates"] and gates["strong"]["reading"] is None
    assert any(block["swings"] for block in gates["strong"]["blocks"])
    assert not gates["mild"]["alternates"] and gates["mild"]["reading"] is not None
    assert all(block["runs"] >= MIN_BLOCK_RUNS for block in gates["mild"]["blocks"])


def test_flat_cheek_window_holds_a_rounding_residue_region(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    window = stored_window(stored_hrv_goldens, "flat_cheek")
    case = stored_hrv_case(stored_hrv_goldens, "flat_cheek")
    first, last = window["frames"]
    indices = [
        i
        for i in range(first, last + 1)
        if all(case["frames"][name][i] is not None for name in REGION_NAMES)
    ]
    times, colours = window_arrays(case, indices)
    _, rows = resample_uniform(times, colours, FS_HZ)
    flat = rows[:, 3 * FLAT_REGION : 3 * FLAT_REGION + 3]
    peak = float(np.max(np.abs(pos_pulse(flat, FS_HZ, POS_WINDOW_S))))
    assert 0.0 < peak < RESIDUE_PEAK
    assert not window["agreeing"][FLAT_REGION]


@pytest.mark.parametrize(
    "index",
    list(range(len(FAULTS))),
    ids=[f"{fault['call']}-{index}" for index, fault in enumerate(FAULTS)],
)
def test_hrv_fault_golden_raises_the_same_code_as_the_python_checks(
    stored_hrv_goldens: dict[str, Any], index: int
) -> None:
    fault = stored_hrv_goldens["faults"][index]
    assert {key: value for key, value in fault.items() if key != "code"} == (
        FAULTS[index]
    )
    with pytest.raises(SignalError) as raised:
        call_fault(fault)
    assert raised.value.code == fault["code"]


def consumed_leftovers(size: int, draws: int) -> set[int]:
    stream = uint32_stream(RANGE_SEED)
    seen: set[int] = set()
    threshold = (UINT32_MASK - (size - 1)) % size
    for _ in range(draws):
        leftover = next(stream) * size & UINT32_MASK
        seen.add(leftover)
        if leftover < size:
            while leftover < threshold:
                leftover = next(stream) * size & UINT32_MASK
                seen.add(leftover)
    return seen


def test_bounded_rejection_golden_holds_leftovers_at_and_just_under_the_threshold(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    cases = stored_hrv_goldens["stages"]["boundedRejection"]["cases"]
    at_threshold = under_threshold = False
    for case in cases:
        seen = consumed_leftovers(case["size"], len(case["draws"]))
        at_threshold = at_threshold or case["threshold"] in seen
        under_threshold = under_threshold or case["threshold"] - 1 in seen
    assert at_threshold and under_threshold
    assert all(case["totalRejected"] == sum(case["rejected"]) for case in cases)
    assert sum(case["totalRejected"] > 0 for case in cases) >= len(cases) - 1


def test_wide_random_draws_follow_the_rejecting_lemire_rule(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    wide = stored_hrv_goldens["stages"]["random"]["wide"]
    rejected = 0
    for case in wide:
        draws, retries = lemire_draws(RANGE_SEED, case["high"], len(case["draws"]))
        assert case["draws"] == draws
        rejected += sum(retries)
    assert [case["high"] for case in wide] == list(WIDE_HIGHS)
    assert rejected > len(wide[0]["draws"])
