from typing import Any

import pytest

from tests.pulse_goldens import (
    MOTION_TRACK_NAMES,
    PIN_ABS_TOL,
    PIN_REL_TOL,
    golden_mismatches,
    motion_tracks,
)


@pytest.fixture(scope="module")
def rebuilt_tracks() -> dict[str, dict[str, Any]]:
    return {track["name"]: track for track in motion_tracks()}


def test_motion_goldens_hold_every_track_in_order(
    stored_goldens: dict[str, Any],
) -> None:
    assert tuple(track["name"] for track in stored_goldens["motion"]) == (
        MOTION_TRACK_NAMES
    )


@pytest.mark.parametrize("name", MOTION_TRACK_NAMES, ids=list(MOTION_TRACK_NAMES))
def test_motion_golden_matches_the_motion_gate(
    stored_goldens: dict[str, Any],
    rebuilt_tracks: dict[str, dict[str, Any]],
    name: str,
) -> None:
    stored = next(track for track in stored_goldens["motion"] if track["name"] == name)
    mismatches = golden_mismatches(
        stored, rebuilt_tracks[name], PIN_REL_TOL, PIN_ABS_TOL
    )
    assert not mismatches, "\n".join(mismatches[:10])


def test_motion_goldens_hold_both_moving_and_still_frames(
    stored_goldens: dict[str, Any],
) -> None:
    flags = [
        frame["moving"]
        for track in stored_goldens["motion"]
        for frame in track["expected"]
    ]
    assert True in flags
    assert False in flags
