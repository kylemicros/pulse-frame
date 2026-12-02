import json
from typing import Any

from tests.hrv_goldens import (
    CLIP_CASE_NAME,
    CLIP_PREFIX,
    clip_frames,
    clip_golden,
    expanded_updates,
    file_text,
    files_on_disk,
    listed_files,
)
from tests.pulse_goldens import (
    FILE_BYTES_LIMIT,
    FIXTURES,
    LONG_RUN_LIMIT,
    PIN_ABS_TOL,
    PIN_REL_TOL,
    golden_mismatches,
    longest_run,
)

FACELESS_LEAD_FRAMES = 2


def test_hrv_clip_files_on_disk_are_exactly_the_listed_parts() -> None:
    assert files_on_disk(CLIP_PREFIX) == sorted(listed_files(CLIP_PREFIX))


def test_each_hrv_clip_file_passes_the_scanner_limits_and_reads_back_exactly() -> None:
    for file_name in listed_files(CLIP_PREFIX):
        text = (FIXTURES / file_name).read_text(encoding="utf-8")
        assert len(text.encode("utf-8")) < FILE_BYTES_LIMIT, file_name
        assert longest_run(text) <= LONG_RUN_LIMIT, file_name
        assert file_text(json.loads(text)) == text, file_name


def test_hrv_clip_frames_without_skin_rows_are_its_leading_no_face_frames(
    stored_hrv_clip_golden: dict[str, Any],
) -> None:
    stored_clip = stored_hrv_clip_golden["cases"][0]
    faces = stored_clip["frames"]["face"]
    assert stored_clip["name"] == CLIP_CASE_NAME
    assert faces[:FACELESS_LEAD_FRAMES] == [False] * FACELESS_LEAD_FRAMES
    assert all(faces[FACELESS_LEAD_FRAMES:])
    captures = stored_clip["frames"]["captureMs"]
    assert all(
        update["reply"]["t"] == captures[update["frame"]]
        for update in stored_clip["updates"]
    )


def test_hrv_clip_golden_matches_the_python_replies_at_every_update(
    stored_hrv_clip_golden: dict[str, Any],
) -> None:
    stored_clip = stored_hrv_clip_golden["cases"][0]
    rebuilt = clip_golden(clip_frames(stored_clip))
    assert stored_clip["frames"] == rebuilt["frames"]
    mismatches = golden_mismatches(
        expanded_updates(stored_clip["updates"]),
        expanded_updates(rebuilt["updates"]),
        PIN_REL_TOL,
        PIN_ABS_TOL,
    )
    assert not mismatches, "\n".join(mismatches[:10])
