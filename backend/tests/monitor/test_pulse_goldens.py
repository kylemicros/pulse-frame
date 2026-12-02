from itertools import pairwise
from typing import Any

import pytest

from tests.pulse_goldens import (
    PIN_ABS_TOL,
    PIN_REL_TOL,
    REGION_NAMES,
    TRACKER_CASE_NAMES,
    TRACKER_WINDOW_S,
    golden_mismatches,
    run_tracker_case,
    stored_case,
    tracker_case,
)

RATE_CASES = ("rate_54", "rate_90", "rate_150")
RATE_WITHIN_BPM = 1.0
SETTLE_MS = TRACKER_WINDOW_S * 1000.0


def is_sampled(frames: dict[str, list[Any]], index: int) -> bool:
    return all(frames[name][index] is not None for name in REGION_NAMES)


@pytest.mark.parametrize("name", TRACKER_CASE_NAMES, ids=list(TRACKER_CASE_NAMES))
def test_tracker_golden_matches_the_frame_processor_at_the_reading_cadence(
    stored_goldens: dict[str, Any], name: str
) -> None:
    mismatches = golden_mismatches(
        stored_case(stored_goldens, name),
        run_tracker_case(tracker_case(name)),
        PIN_REL_TOL,
        PIN_ABS_TOL,
    )
    assert not mismatches, "\n".join(mismatches[:10])


@pytest.mark.parametrize("name", RATE_CASES, ids=list(RATE_CASES))
def test_rate_golden_acquires_for_twenty_seconds_then_reads_ok_near_the_true_rate(
    stored_goldens: dict[str, Any], name: str
) -> None:
    case = stored_case(stored_goldens, name)
    start_ms = case["frames"]["captureMs"][0]
    early = [u for u in case["updates"] if u["captureMs"] - start_ms < SETTLE_MS]
    late = [u for u in case["updates"] if u["captureMs"] - start_ms >= SETTLE_MS]
    assert {update["state"] for update in early} == {"acquiring"}
    assert late
    assert all(update["state"] == "ok" for update in late)
    assert all(abs(u["bpm"] - case["trueBpm"]) <= RATE_WITHIN_BPM for u in late)
    assert late[-1]["waveformSamples"] == len(late[-1]["waveform"])


def test_no_pulse_golden_never_reads_ok_and_reads_low_quality_once_settled(
    stored_goldens: dict[str, Any],
) -> None:
    case = stored_case(stored_goldens, "no_pulse")
    start_ms = case["frames"]["captureMs"][0]
    late = [u for u in case["updates"] if u["captureMs"] - start_ms >= SETTLE_MS]
    assert "ok" not in case["expected"]["state"]
    assert late
    assert all(u["state"] == "low_quality" and u["bpm"] is None for u in late)
    assert all(u["qualityDb"] is not None for u in late)


def test_motion_golden_latches_motion_from_a_frame_without_a_sample(
    stored_goldens: dict[str, Any],
) -> None:
    frames = stored_case(stored_goldens, "motion")["frames"]
    expected = stored_case(stored_goldens, "motion")["expected"]
    latched = [
        index
        for index in range(1, len(frames["captureMs"]))
        if frames["moved"][index - 1]
        and not is_sampled(frames, index - 1)
        and frames["face"][index - 1]
    ]
    assert latched
    carried = next(
        index
        for index in range(latched[0], len(frames["captureMs"]))
        if is_sampled(frames, index)
    )
    assert not frames["moved"][carried]
    assert expected["moving"][carried]


def test_motion_golden_holds_low_quality_until_the_motion_leaves_the_window(
    stored_goldens: dict[str, Any],
) -> None:
    case = stored_case(stored_goldens, "motion")
    frames = case["frames"]
    first_sample = next(
        index for index in range(len(frames["captureMs"])) if is_sampled(frames, index)
    )
    start_ms = frames["captureMs"][first_sample]
    late = [
        u["state"] for u in case["updates"] if u["captureMs"] - start_ms >= SETTLE_MS
    ]
    assert first_sample > 0
    assert late[0] == "low_quality"
    assert "ok" in late
    assert late[-1] == "low_quality"


def test_motion_golden_drops_ok_on_the_moving_frame_and_never_ok_without_a_sample(
    stored_goldens: dict[str, Any],
) -> None:
    case = stored_case(stored_goldens, "motion")
    frames = case["frames"]
    states = case["expected"]["state"]
    dropped = [
        index
        for index in range(1, len(states))
        if frames["moved"][index]
        and is_sampled(frames, index)
        and states[index - 1] == "ok"
    ]
    assert dropped
    assert states[dropped[0]] == "low_quality"
    unsampled_while_ok = [
        index
        for index in range(1, len(states))
        if not is_sampled(frames, index) and "ok" in states[:index]
    ]
    assert unsampled_while_ok
    assert all(states[index] == "low_quality" for index in unsampled_while_ok)
    assert states[unsampled_while_ok[-1] + 1] == "ok"


def test_gaps_golden_keeps_its_buffer_inside_the_gap_limit_and_restarts_past_it(
    stored_goldens: dict[str, Any],
) -> None:
    case = stored_case(stored_goldens, "gaps")
    times = case["frames"]["captureMs"]
    counts = [update["waveformSamples"] for update in case["updates"]]
    assert any(later == earlier for earlier, later in pairwise(times))
    assert any(later < earlier for earlier, later in pairwise(times))
    restarts = [
        index
        for index in range(1, len(counts))
        if counts[index - 1] > 0 and counts[index] == 0
    ]
    assert len(restarts) == 2
    assert counts[: restarts[0]] == sorted(counts[: restarts[0]])
    assert {update["state"] for update in case["updates"]} == {"acquiring"}


def test_flat_cheek_golden_steps_the_left_cheek_once_and_still_reads_ok(
    stored_goldens: dict[str, Any],
) -> None:
    case = stored_case(stored_goldens, "flat_cheek")
    cheek = case["frames"]["left_cheek"]
    changes = sum(1 for before, after in pairwise(cheek) if before != after)
    last = case["updates"][-1]
    assert changes == 1
    assert last["state"] == "ok"
    assert abs(last["bpm"] - case["trueBpm"]) <= RATE_WITHIN_BPM
    assert last["qualityDb"] is not None
