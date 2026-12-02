from itertools import pairwise
from typing import Any

import pytest

from pulse_frame.signal.summary import SAMPLE_HOLE_MS
from pulse_frame.signal.tracker import MAX_GAP_MS, REGION_NAMES, UPDATE_INTERVAL_MS
from pulse_frame.stream.app import READING_INTERVAL_MS
from tests.hrv_goldens import (
    CASE_NAMES,
    HOLE_TICK_S,
    PROCESSOR_CASES,
    expanded_updates,
    hrv_case,
    joined_frames,
    run_case,
    run_frames,
    stored_hrv_case,
)
from tests.pulse_goldens import PIN_ABS_TOL, PIN_REL_TOL, golden_mismatches

TRUE_RATE_CASES = ("rate_54", "fast_110", "rate_150", "motion_gaps", "flat_cheek")
TRUE_RATE_TOLERANCE_BPM = 1.0
HALVED_CASE = "halved_100"
RHYTHM_CASE = "motion_gaps"


def assert_matches(expected: Any, actual: Any) -> None:
    mismatches = golden_mismatches(expected, actual, PIN_REL_TOL, PIN_ABS_TOL)
    assert not mismatches, "\n".join(mismatches[:10])


def all_replies(stored_hrv_goldens: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        update["reply"]
        for case in stored_hrv_goldens["cases"]
        for update in case["updates"]
    ]


@pytest.mark.parametrize("name", CASE_NAMES, ids=list(CASE_NAMES))
def test_hrv_case_golden_matches_the_python_replies_at_every_update(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    stored = stored_hrv_case(stored_hrv_goldens, name)
    rebuilt = run_case(hrv_case(name))
    assert stored["frames"] == rebuilt["frames"]
    assert_matches(
        {key: value for key, value in stored.items() if key != "updates"},
        {key: value for key, value in rebuilt.items() if key != "updates"},
    )
    assert_matches(
        expanded_updates(stored["updates"]), expanded_updates(rebuilt["updates"])
    )


@pytest.mark.parametrize("name", PROCESSOR_CASES, ids=list(PROCESSOR_CASES))
def test_joined_frame_results_give_the_processor_built_golden(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    stored = stored_hrv_case(stored_hrv_goldens, name)
    case = hrv_case(name)
    joined = run_frames(case, joined_frames(case))
    assert stored["frames"] == joined["frames"]
    assert_matches(
        expanded_updates(stored["updates"]), expanded_updates(joined["updates"])
    )


def sample_times(case: dict[str, Any]) -> list[int]:
    frames = case["frames"]
    times: list[int] = []
    for index, capture_ms in enumerate(frames["captureMs"]):
        whole = all(frames[name][index] is not None for name in REGION_NAMES)
        if whole and (not times or capture_ms > times[-1]):
            times.append(capture_ms)
    return times


def test_motion_gaps_step_after_its_update_tick_is_a_sample_hole(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    case = stored_hrv_case(stored_hrv_goldens, "motion_gaps")
    times = sample_times(case)
    hole_from_ms = case["frames"]["captureMs"][0] + HOLE_TICK_S * 1000.0
    next_update_ms = times[0] + UPDATE_INTERVAL_MS
    steps: list[int] = []
    for before, after in pairwise(times):
        if before >= next_update_ms:
            next_update_ms = before + UPDATE_INTERVAL_MS
            if before >= hole_from_ms:
                steps.append(after - before)
    assert SAMPLE_HOLE_MS < steps[0] < MAX_GAP_MS


@pytest.mark.parametrize("name", CASE_NAMES, ids=list(CASE_NAMES))
def test_hrv_case_updates_follow_the_server_reading_cadence(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    case = stored_hrv_case(stored_hrv_goldens, name)
    captures = case["frames"]["captureMs"]
    due: list[int] = []
    for index, capture_ms in enumerate(captures):
        if not due or capture_ms - captures[due[-1]] >= READING_INTERVAL_MS:
            due.append(index)
    assert [update["frame"] for update in case["updates"]] == due
    assert all(
        update["reply"]["t"] == captures[update["frame"]] for update in case["updates"]
    )


def test_hrv_cases_cover_every_reply_path(stored_hrv_goldens: dict[str, Any]) -> None:
    replies = all_replies(stored_hrv_goldens)
    paths = {(reply["no_reading"], reply["why"]) for reply in replies}
    assert ("SIGNAL_TOO_WEAK", None) in paths
    assert ("READING_FLOOR_NOT_CLEARED", "face_left_view") in paths
    assert ("READING_FLOOR_NOT_CLEARED", "faint_pulse") in paths
    faint_shares = {
        reply["clear_percent"] for reply in replies if reply["why"] == "faint_pulse"
    }
    assert 0.0 in faint_shares
    assert any(0.0 < share < 100.0 for share in faint_shares)
    full = [
        reply
        for reply in replies
        if reply["basis"] == "beats"
        and reply["rmssd_ms"] is not None
        and reply["bpm_low"] is not None
    ]
    assert full
    assert any(
        reply["basis"] == "beats" and reply["rmssd_ms"] is None for reply in replies
    )


def test_rhythm_based_updates_are_the_ones_the_c1_comparison_skips_by_basis(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    skipped = stored_hrv_goldens["comparison"]["c1SkipsBasis"]
    marked = [
        (case["name"], update["summary"]["basis"], update["reply"])
        for case in stored_hrv_goldens["cases"]
        for update in case["updates"]
        if update["summary"]["basis"] == skipped
    ]
    assert skipped == "rhythm"
    assert marked
    assert {name for name, _, _ in marked} == {RHYTHM_CASE}
    assert all(
        reply["basis"] == skipped
        and reply["minute_bpm"] is not None
        and reply["rmssd_ms"] is None
        for _, _, reply in marked
    )


@pytest.mark.parametrize("name", TRUE_RATE_CASES, ids=list(TRUE_RATE_CASES))
def test_hrv_case_reads_its_true_minute_rate_at_the_last_update(
    stored_hrv_goldens: dict[str, Any], name: str
) -> None:
    case = stored_hrv_case(stored_hrv_goldens, name)
    reply = case["updates"][-1]["reply"]
    assert reply["basis"] == "beats"
    assert reply["minute_bpm"] == pytest.approx(
        case["truth"]["bpm"], abs=TRUE_RATE_TOLERANCE_BPM
    )
    assert reply["bpm_low"] <= reply["minute_bpm"] <= reply["bpm_high"]
    assert reply["rmssd_ms"] is not None and reply["sdnn_ms"] is not None


def test_halved_case_keeps_the_known_half_rate_reading(
    stored_hrv_goldens: dict[str, Any],
) -> None:
    case = stored_hrv_case(stored_hrv_goldens, HALVED_CASE)
    reply = case["updates"][-1]["reply"]
    assert reply["minute_bpm"] == pytest.approx(
        case["truth"]["bpm"] / 2.0, abs=TRUE_RATE_TOLERANCE_BPM
    )
