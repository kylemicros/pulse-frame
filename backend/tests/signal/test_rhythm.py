from collections.abc import Sequence

import pytest

from pulse_frame.signal.rhythm import RhythmReading, TimedReading, rhythm_reading
from pulse_frame.signal.tracker import ReadingState
from tests.signal.rhythm_faces import timed

NEWEST_MS = 200_000.0
COUNTED_MS = 100_000.0
SLOT_MS = 1_000.0
SLOTS = 60
BPM = 72.0
EDGE_COUNTED_MS = NEWEST_MS - 70_000.0


def slot_times(count: int = SLOTS, newest_ms: float = NEWEST_MS) -> list[float]:
    return [newest_ms - k * SLOT_MS for k in range(count - 1, -1, -1)]


def newest_ok(
    ok_count: int, filler: ReadingState = "low_quality", bpms: Sequence[float] = ()
) -> list[TimedReading]:
    times = slot_times()
    fillers = [timed(t, filler) for t in times[: SLOTS - ok_count]]
    values = list(bpms) or [BPM] * ok_count
    oks = [
        timed(t, bpm=bpm)
        for t, bpm in zip(times[SLOTS - ok_count :], values, strict=True)
    ]
    return [*fillers, *oks]


def gated(
    readings: Sequence[TimedReading],
    newest_ms: float = NEWEST_MS,
    counted_ms: float | None = COUNTED_MS,
) -> RhythmReading:
    return rhythm_reading(readings, newest_ms, counted_ms)


@pytest.mark.parametrize("filler", ["low_quality", "acquiring"])
@pytest.mark.parametrize(
    ("ok_count", "passes"),
    [pytest.param(30, True, id="30_ok"), pytest.param(29, False, id="29_ok")],
)
def test_thirty_ok_readings_of_the_sixty_slots_pass_and_twenty_nine_do_not(
    ok_count: int, passes: bool, filler: ReadingState
) -> None:
    result = gated(newest_ok(ok_count, filler))

    assert result.ok_count == ok_count
    assert result.bpm == (BPM if passes else None)
    assert result.gate == ("pass" if passes else "count")


@pytest.mark.parametrize(
    ("present", "passes"),
    [pytest.param(30, True, id="30_present"), pytest.param(29, False, id="29_present")],
)
def test_ok_readings_count_against_sixty_slots_not_the_readings_present(
    present: int, passes: bool
) -> None:
    readings = [timed(t) for t in slot_times(present)]

    result = gated(readings)

    assert result.ok_count == present
    assert result.bpm == (BPM if passes else None)
    assert result.gate == ("pass" if passes else "count")


@pytest.mark.parametrize(
    ("top_bpm", "passes"),
    [
        pytest.param(76.0, True, id="spread_6.0"),
        pytest.param(76.01, False, id="spread_6.01"),
    ],
)
def test_ok_readings_may_spread_six_bpm_and_no_more(
    top_bpm: float, passes: bool
) -> None:
    bpms = [70.0, *[73.0] * 28, top_bpm]

    result = gated(newest_ok(30, bpms=bpms))

    assert result.ok_count == 30
    assert result.bpm == (73.0 if passes else None)
    assert result.gate == ("pass" if passes else "spread")


@pytest.mark.parametrize(
    ("age_ms", "passes"),
    [
        pytest.param(10_000.0, True, id="10000_ms"),
        pytest.param(10_001.0, False, id="10001_ms"),
    ],
)
def test_the_newest_ok_reading_may_be_ten_seconds_old_and_no_older(
    age_ms: float, passes: bool
) -> None:
    newest_ok_ms = NEWEST_MS - age_ms
    oks = [timed(t) for t in slot_times(30, newest_ok_ms)]
    later = [
        timed(newest_ok_ms + k * SLOT_MS, "low_quality")
        for k in range(1, int(age_ms // SLOT_MS) + 1)
    ]

    result = gated([*oks, *later])

    assert result.ok_count == 30
    assert result.bpm == (BPM if passes else None)
    assert result.gate == ("pass" if passes else "age")


@pytest.mark.parametrize(
    ("outlier_ms", "passes"),
    [
        pytest.param(NEWEST_MS - 60_000.0, True, id="exactly_a_minute_old_left_out"),
        pytest.param(NEWEST_MS - 59_999.0, False, id="inside_the_minute_counted"),
    ],
)
def test_only_ok_readings_inside_the_newest_minute_count(
    outlier_ms: float, passes: bool
) -> None:
    readings = [timed(outlier_ms, bpm=95.0), *newest_ok(30)[1:]]

    result = gated(readings)

    assert result.ok_count == (30 if passes else 31)
    assert result.bpm == (BPM if passes else None)
    assert result.gate == ("pass" if passes else "spread")


@pytest.mark.parametrize(
    ("edge_ms", "passes"),
    [
        pytest.param(EDGE_COUNTED_MS + 20_000.0, True, id="window_inside_counting"),
        pytest.param(EDGE_COUNTED_MS + 19_999.0, False, id="window_before_counting"),
    ],
)
def test_a_reading_counts_only_once_its_window_lies_inside_the_counted_part(
    edge_ms: float, passes: bool
) -> None:
    readings = [timed(edge_ms), *[timed(t) for t in slot_times(29)]]

    result = gated(readings, counted_ms=EDGE_COUNTED_MS)

    assert result.ok_count == (30 if passes else 29)
    assert result.bpm == (BPM if passes else None)
    assert result.gate == ("pass" if passes else "count")


@pytest.mark.parametrize(
    ("counted_ms", "expected"),
    [
        pytest.param(
            COUNTED_MS,
            RhythmReading(ok_count=SLOTS, bpm=BPM, gate="pass"),
            id="counting",
        ),
        pytest.param(
            None,
            RhythmReading(ok_count=0, bpm=None, gate="count"),
            id="not_yet_counting",
        ),
    ],
)
def test_a_full_minute_of_ok_readings_passes_only_once_counting_has_begun(
    counted_ms: float | None, expected: RhythmReading
) -> None:
    assert gated(newest_ok(SLOTS), counted_ms=counted_ms) == expected


@pytest.mark.parametrize(
    ("ok_count", "top_bpm", "age_ms", "gate"),
    [
        pytest.param(29, 90.0, 20_000.0, "count", id="count_before_spread_and_age"),
        pytest.param(30, 90.0, 20_000.0, "spread", id="spread_before_age"),
        pytest.param(30, 72.0, 20_000.0, "age", id="age_last"),
    ],
)
def test_the_gate_names_the_first_rule_that_fails_in_the_order_of_the_rules(
    ok_count: int, top_bpm: float, age_ms: float, gate: str
) -> None:
    newest_ok_ms = NEWEST_MS - age_ms
    bpms = [*[BPM] * (ok_count - 1), top_bpm]
    readings = [
        timed(t, bpm=bpm)
        for t, bpm in zip(slot_times(ok_count, newest_ok_ms), bpms, strict=True)
    ]

    assert gated(readings) == RhythmReading(ok_count=ok_count, bpm=None, gate=gate)


@pytest.mark.parametrize("quality_db", [3.0, 5.0, 7.47, 7.99, 8.0, 100.0])
def test_the_gate_never_reads_the_quality_of_an_ok_reading(quality_db: float) -> None:
    readings = [timed(t, quality_db=quality_db) for t in slot_times(30)]

    assert gated(readings) == RhythmReading(ok_count=30, bpm=BPM, gate="pass")


def test_the_reported_number_ignores_quality_when_taking_the_median() -> None:
    times = slot_times(31)
    weak = [timed(t, bpm=71.0, quality_db=3.1) for t in times[:16]]
    strong = [timed(t, bpm=75.0, quality_db=40.0) for t in times[16:]]

    assert gated([*weak, *strong]) == RhythmReading(ok_count=31, bpm=71.0, gate="pass")


def test_the_reported_number_is_the_median_of_the_ok_readings_not_their_mean() -> None:
    bpms = [*[70.0] * 14, 72.0, 72.4, *[76.0] * 14]

    result = gated(newest_ok(30, bpms=bpms))

    assert result == RhythmReading(ok_count=30, bpm=72.2, gate="pass")


def test_the_reported_number_is_rounded_to_one_decimal() -> None:
    bpms = [*[70.0] * 15, 72.37, *[74.0] * 15]

    result = gated(newest_ok(31, bpms=bpms))

    assert result == RhythmReading(ok_count=31, bpm=72.4, gate="pass")
