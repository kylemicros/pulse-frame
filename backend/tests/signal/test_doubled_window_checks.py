import math

import pytest

from pulse_frame.signal.hrv import READING_FLOOR_DB, WindowCheck, clears_reading_floor
from pulse_frame.signal.summary import (
    clear_percent,
    is_too_weak,
    is_unmeasured,
    measured_under_floor,
)
from tests.frames import SEED
from tests.signal.face_synthetic import harmonic_face
from tests.signal.hrv_tracking import tracked

CLEAR_DB = READING_FLOOR_DB + 7.0
UNDER_BEAT_FLOOR_DB = -1.0
STEP_MS = 1_000.0
BLOCKED_BPM = 60.0
BLOCKED_RATIO = 1.0
BLOCKED_FACE_SNR_DB = 15.0
BLOCKED_FACE_S = 90.0
BLOCKED_SEED = SEED + 61_000


def check(index: int, snr_db: float, doubled: bool) -> WindowCheck:
    return WindowCheck(t_ms=index * STEP_MS, snr_db=snr_db, doubled=doubled)


def test_a_window_check_is_not_doubled_unless_told() -> None:
    assert WindowCheck(t_ms=0.0, snr_db=CLEAR_DB).doubled is False


def test_doubled_checks_never_clear_the_reading_floor() -> None:
    doubled = [check(index, CLEAR_DB, True) for index in range(5)]
    mostly_doubled = [check(index, CLEAR_DB, index >= 2) for index in range(5)]
    mostly_clear = [check(index, CLEAR_DB, index >= 3) for index in range(5)]

    assert not clears_reading_floor(doubled)
    assert not clears_reading_floor(mostly_doubled)
    assert clears_reading_floor(mostly_clear)


def test_a_doubled_check_counts_as_not_clear_in_the_clear_share() -> None:
    checks = [check(0, CLEAR_DB, True), check(1, CLEAR_DB, False)]

    assert clear_percent(checks) == pytest.approx(50.0)


def test_a_doubled_check_is_never_measured_under_the_beat_floor() -> None:
    checks = [check(index, UNDER_BEAT_FLOOR_DB, True) for index in range(4)]

    assert measured_under_floor(checks) == 0
    assert not is_too_weak(checks)


def test_a_doubled_check_is_not_an_unmeasured_window() -> None:
    assert not is_unmeasured(check(0, CLEAR_DB, True))


def test_the_tracker_flags_blocked_windows_and_keeps_their_snr_finite() -> None:
    face = harmonic_face(
        BLOCKED_BPM,
        BLOCKED_RATIO,
        BLOCKED_FACE_SNR_DB,
        BLOCKED_SEED,
        BLOCKED_FACE_S,
    )

    checks = tracked(face.recording).window_checks()

    doubled = [c for c in checks if c.doubled]
    assert doubled
    assert all(math.isfinite(c.snr_db) for c in doubled)
