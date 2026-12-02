import json
from typing import Any

from tests.pulse_goldens import (
    CLIP_PREFIX,
    FILE_BYTES_LIMIT,
    FIXTURES,
    LONG_RUN_LIMIT,
    PIN_ABS_TOL,
    PIN_REL_TOL,
    TRACKER_WINDOW_S,
    clip_frames,
    clip_golden,
    file_text,
    files_on_disk,
    golden_mismatches,
    listed_files,
    longest_run,
)

SETTLE_MS = TRACKER_WINDOW_S * 1000.0


def test_clip_golden_files_on_disk_are_exactly_the_listed_parts() -> None:
    assert files_on_disk(CLIP_PREFIX) == sorted(listed_files(CLIP_PREFIX))


def test_each_clip_golden_file_passes_the_scanner_limits_and_reads_back_exactly() -> (
    None
):
    for file_name in listed_files(CLIP_PREFIX):
        text = (FIXTURES / file_name).read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < FILE_BYTES_LIMIT, file_name
        assert longest_run(text) <= LONG_RUN_LIMIT, file_name
        assert file_text(json.loads(text)) == text, file_name


def test_clip_golden_matches_the_frame_processor_at_the_reading_cadence(
    stored_clip_golden: dict[str, Any],
) -> None:
    mismatches = golden_mismatches(
        stored_clip_golden,
        clip_golden(clip_frames(stored_clip_golden)),
        PIN_REL_TOL,
        PIN_ABS_TOL,
    )
    assert not mismatches, "\n".join(mismatches[:10])


def test_clip_golden_acquires_for_twenty_seconds_then_reads_low_quality(
    stored_clip_golden: dict[str, Any],
) -> None:
    case = stored_clip_golden["tracker"][0]
    start_ms = case["frames"]["captureMs"][0]
    early = [u for u in case["updates"] if u["captureMs"] - start_ms < SETTLE_MS]
    late = [u for u in case["updates"] if u["captureMs"] - start_ms >= SETTLE_MS]
    assert all(case["frames"]["face"])
    assert {update["state"] for update in early} == {"acquiring"}
    assert late
    assert all(u["state"] == "low_quality" and u["bpm"] is None for u in late)
    assert "ok" not in case["expected"]["state"]
