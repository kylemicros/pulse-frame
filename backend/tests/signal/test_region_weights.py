import math
from dataclasses import dataclass

import numpy as np
import pytest
from numpy.typing import NDArray

from pulse_frame.signal.beats import (
    SNR_FLOOR_DB,
    cross_region_snr_db,
    region_snrs_db,
    region_weights,
    timing_pulse,
)
from pulse_frame.signal.errors import SignalError
from pulse_frame.signal.hrv import (
    ANALYSIS_MS,
    MIN_SEGMENT_MS,
    HrvTracker,
    agreeing_mask,
    beat_rate_hz,
    kept_shares,
    region_pulses,
    segment_beats,
)
from tests.frames import SEED
from tests.signal.beat_scoring import colours_of
from tests.signal.beat_synthetic import (
    asymmetric_blood_volume,
    beat_cycles,
    frame_times,
    known_beats,
    offset_regions_recording,
    reflected_light_wave,
    systolic_midpoints,
)
from tests.signal.hrv_tracking import beat_times, feed
from tests.signal.synthetic import FPS, Recording

STEADY_BPM = 72.0
WINDOW_S = 20.0
SEGMENT_S = 20.5
TRACKED_S = 60.0
STRONG_SNR_DB = 20.0
WEAK_SNR_DB = 10.0
DRIFT_RATE_SHARE = 1.08
TONE_SHARE = 0.5
CLEAN_SNR_DB = 15.0
DELAY_MS = 90.0
SEGMENT_DELAY_TOLERANCE_MS = 15.0
PULSELESS_WEIGHT_CEILING = 0.1
PULSED_WEIGHT_FLOOR = 0.3
UNEQUAL_SPREAD = 0.05
NO_WEIGHT_CEILING = 1e-6
EARLIEST_WEIGHTS_MS = ANALYSIS_MS + MIN_SEGMENT_MS
CHANGED_TAIL_S = 19.5
WEIGHT_SEED = SEED + 41_000
LOSS_AT_S = 40.0
LOSS_TRACKED_S = 100.0
STALE_RECORD_MS = 2.0 * ANALYSIS_MS
BEFORE_GAP_S = 50.0
AFTER_GAP_S = 5.0
FRESH_GAP_MS = 25_000.0
STALE_GAP_MS = 60_000.0
BAD_WEIGHTS = {
    "short": np.array([0.5, 0.5]),
    "two_rows": np.full((1, 3), 1.0 / 3.0),
    "empty": np.empty(0),
    "negative": np.array([0.6, 0.6, -0.2]),
    "infinite": np.array([math.inf, 0.0, 0.0]),
    "nan": np.array([math.nan, 0.5, 0.5]),
    "all_zero": np.zeros(3),
}
BAD_SNRS = {
    "empty": np.empty(0),
    "two_rows": np.zeros((1, 3)),
    "nan": np.array([math.nan, 3.0, 3.0]),
}


def test_weights_are_shares_that_rise_with_held_out_snr() -> None:
    weights = region_weights(np.array([12.0, 3.0, -2.0]))

    assert weights.shape == (3,)
    assert np.all(weights >= 0.0)
    assert float(weights.sum()) == pytest.approx(1.0)
    assert weights[0] > weights[1] > weights[2]


def test_equal_held_out_snrs_give_equal_weights() -> None:
    weights = region_weights(np.array([4.0, 4.0, 4.0]))

    assert weights == pytest.approx(np.full(3, 1.0 / 3.0))


def test_a_region_with_no_measured_snr_gets_almost_no_weight() -> None:
    weights = region_weights(np.array([5.0, 5.0, -math.inf]))

    assert weights[2] <= NO_WEIGHT_CEILING
    assert weights[0] == pytest.approx(weights[1])
    assert float(weights.sum()) == pytest.approx(1.0)


def test_no_measured_region_falls_back_to_equal_weights() -> None:
    weights = region_weights(np.full(3, -math.inf))

    assert weights == pytest.approx(np.full(3, 1.0 / 3.0))


def drifting_tone_regions() -> NDArray[np.float64]:
    rng = np.random.default_rng(WEIGHT_SEED)
    times = frame_times(WINDOW_S)
    beats = known_beats(STEADY_BPM, WINDOW_S, swing_ms=0.0)
    pulse = reflected_light_wave(asymmetric_blood_volume(beat_cycles(times, beats)))
    noise_sd = pulse.std() / 10.0 ** (CLEAN_SNR_DB / 20.0)
    seconds = (times - times[0]) / 1000.0
    tone = (
        TONE_SHARE
        * pulse.std()
        * np.sin(2.0 * np.pi * DRIFT_RATE_SHARE * STEADY_BPM / 60.0 * seconds)
    )
    return np.stack(
        [
            pulse + rng.normal(0.0, noise_sd, pulse.size),
            pulse + rng.normal(0.0, noise_sd, pulse.size),
            tone + rng.normal(0.0, noise_sd, pulse.size),
        ]
    )


def test_each_region_snr_is_held_out_against_the_other_regions() -> None:
    regions = drifting_tone_regions()
    rate_hz = STEADY_BPM / 60.0

    snrs = region_snrs_db(regions, rate_hz, FPS)

    assert snrs.shape == (3,)
    assert snrs[2] < SNR_FLOOR_DB < min(snrs[0], snrs[1])
    assert float(snrs.max()) == pytest.approx(
        cross_region_snr_db(regions, rate_hz, FPS)
    )


def segment_beats_with(
    recording: Recording, weights: NDArray[np.float64]
) -> NDArray[np.float64]:
    times = recording.timestamps_ms
    segments = segment_beats(
        times, recording.regions.reshape(times.size, 9), FPS, weights=weights
    )
    assert len(segments) == 1
    return segments[0].beats_ms


def test_segment_beats_are_timed_on_the_weighted_regions() -> None:
    recording, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED,
        SEGMENT_S,
        (0.0, 0.0, DELAY_MS),
        (STRONG_SNR_DB, STRONG_SNR_DB, STRONG_SNR_DB),
    )

    first = segment_beats_with(recording, np.array([1.0, 0.0, 0.0]))
    delayed = segment_beats_with(recording, np.array([0.0, 0.0, 1.0]))

    nearest = np.abs(delayed[:, None] - first[None, :]).argmin(axis=1)
    shift_ms = float(np.median(delayed - first[nearest]))
    assert first.size > 0
    assert shift_ms == pytest.approx(DELAY_MS, abs=SEGMENT_DELAY_TOLERANCE_MS)


def tracker_after(recording: Recording) -> HrvTracker:
    tracker = HrvTracker()
    feed(tracker, recording)
    return tracker


def test_the_tracker_gives_a_region_without_a_pulse_almost_no_weight() -> None:
    recording, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 1,
        TRACKED_S,
        (0.0, 0.0, 0.0),
        (CLEAN_SNR_DB, CLEAN_SNR_DB, None),
    )

    weights = tracker_after(recording).region_weights()

    assert weights[2] <= PULSELESS_WEIGHT_CEILING
    assert min(weights[0], weights[1]) >= PULSED_WEIGHT_FLOOR


def test_the_newest_window_never_feeds_its_own_region_weights() -> None:
    snrs_db = (STRONG_SNR_DB, CLEAN_SNR_DB, WEAK_SNR_DB)
    kept, _ = offset_regions_recording(
        STEADY_BPM, WEIGHT_SEED + 2, TRACKED_S, (0.0, 0.0, 0.0), snrs_db
    )
    pulseless, _ = offset_regions_recording(
        STEADY_BPM, WEIGHT_SEED + 3, TRACKED_S, (0.0, 0.0, 0.0), (None, None, None)
    )
    newest_ms = float(kept.timestamps_ms[-1])
    tail = kept.timestamps_ms > newest_ms - CHANGED_TAIL_S * 1000.0
    changed_regions = kept.regions.copy()
    changed_regions[tail, 0] = pulseless.regions[tail, 0]
    changed = Recording(kept.timestamps_ms, changed_regions)

    kept_weights = tracker_after(kept).region_weights()
    changed_weights = tracker_after(changed).region_weights()

    assert float(np.ptp(kept_weights)) >= UNEQUAL_SPREAD
    assert changed_weights == pytest.approx(kept_weights)


@dataclass(frozen=True)
class WeightedRun:
    tracker: HrvTracker
    start_ms: float
    weights_at: list[tuple[float, NDArray[np.float64]]]

    def first_weighted_ms(self) -> float | None:
        for t_ms, weights in self.weights_at:
            if not weights[0] == weights[1] == weights[2]:
                return t_ms
        return None


def weighted_run(recording: Recording) -> WeightedRun:
    tracker = HrvTracker()
    weights_at = []
    for t_ms, regions in recording.samples():
        tracker.add(t_ms, regions)
        weights_at.append((t_ms, tracker.region_weights()))
    return WeightedRun(
        tracker=tracker,
        start_ms=float(recording.timestamps_ms[0]),
        weights_at=weights_at,
    )


def offset_run(delays_ms: tuple[float, float, float]) -> tuple[WeightedRun, NDArray]:
    recording, beats = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 4,
        TRACKED_S,
        delays_ms,
        (STRONG_SNR_DB, STRONG_SNR_DB, WEAK_SNR_DB),
    )
    return weighted_run(recording), beats


def test_weights_stay_exactly_equal_until_an_earlier_window_has_fully_ended() -> None:
    run, _ = offset_run((0.0, 0.0, DELAY_MS))
    earliest_ms = run.start_ms + EARLIEST_WEIGHTS_MS

    early = [weights for t_ms, weights in run.weights_at if t_ms < earliest_ms]
    first_ms = run.first_weighted_ms()

    assert early
    assert all(weights[0] == weights[1] == weights[2] for weights in early)
    assert first_ms is not None
    assert first_ms >= earliest_ms


def tracked_offset_ms(delays_ms: tuple[float, float, float]) -> float:
    run, beats = offset_run(delays_ms)
    first_ms = run.first_weighted_ms()
    assert first_ms is not None
    found = beat_times(run.tracker.intervals())
    found = found[found > first_ms]
    truth = systolic_midpoints(beats, asymmetric_blood_volume)
    nearest = np.abs(found[:, None] - truth[None, :]).argmin(axis=1)
    assert found.size > 0
    return float(np.median(found - truth[nearest]))


def test_the_tracker_times_beats_on_the_stronger_regions() -> None:
    aligned_ms = tracked_offset_ms((0.0, 0.0, 0.0))
    delayed_ms = tracked_offset_ms((0.0, 0.0, DELAY_MS))

    assert delayed_ms - aligned_ms < DELAY_MS / 6.0


def test_one_unbounded_snr_takes_all_the_weight() -> None:
    weights = region_weights(np.array([math.inf, 5.0, -math.inf]))

    assert np.array_equal(weights, np.array([1.0, 0.0, 0.0]))


def test_two_unbounded_snrs_split_the_weight_equally() -> None:
    weights = region_weights(np.array([math.inf, math.inf, 3.0]))

    assert np.array_equal(weights, np.array([0.5, 0.5, 0.0]))


def dropped_region_recording() -> Recording:
    recording, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 5,
        SEGMENT_S,
        (0.0, 0.0, 0.0),
        (CLEAN_SNR_DB, CLEAN_SNR_DB, None),
    )
    return recording


def test_weights_on_a_dropped_region_fall_back_to_equal_kept_regions() -> None:
    recording = dropped_region_recording()
    pulses = region_pulses(recording.timestamps_ms, colours_of(recording), FPS)
    assert pulses is not None
    kept = agreeing_mask(pulses[1], beat_rate_hz(pulses[1], FPS), FPS)
    assert kept.tolist() == [True, True, False]
    only_dropped = region_weights(np.array([-math.inf, -math.inf, math.inf]))

    dropped = segment_beats_with(recording, only_dropped)
    equal = segment_beats_with(recording, np.full(3, 1.0 / 3.0))

    assert equal.size > 0
    assert dropped == pytest.approx(equal)


@pytest.mark.parametrize("weights", list(BAD_WEIGHTS.values()), ids=list(BAD_WEIGHTS))
def test_timing_pulse_rejects_bad_weights_with_a_coded_error(
    weights: NDArray[np.float64],
) -> None:
    with pytest.raises(SignalError) as caught:
        timing_pulse(drifting_tone_regions(), weights, STEADY_BPM / 60.0, FPS)

    assert caught.value.code == "BAD_VALUES"


@pytest.mark.parametrize("weights", list(BAD_WEIGHTS.values()), ids=list(BAD_WEIGHTS))
def test_segment_beats_rejects_bad_weights_with_a_coded_error(
    weights: NDArray[np.float64],
) -> None:
    recording = dropped_region_recording()

    with pytest.raises(SignalError) as caught:
        segment_beats(
            recording.timestamps_ms, colours_of(recording), FPS, weights=weights
        )

    assert caught.value.code == "BAD_VALUES"


@pytest.mark.parametrize("snrs", list(BAD_SNRS.values()), ids=list(BAD_SNRS))
def test_region_weights_rejects_bad_snrs_with_a_coded_error(
    snrs: NDArray[np.float64],
) -> None:
    with pytest.raises(SignalError) as caught:
        region_weights(snrs)

    assert caught.value.code == "BAD_VALUES"


def test_a_region_that_loses_its_pulse_midway_loses_its_weight() -> None:
    pulsed, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 6,
        LOSS_TRACKED_S,
        (0.0, 0.0, 0.0),
        (CLEAN_SNR_DB, CLEAN_SNR_DB, CLEAN_SNR_DB),
    )
    pulseless, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 7,
        LOSS_TRACKED_S,
        (0.0, 0.0, 0.0),
        (None, None, None),
    )
    lost = pulsed.timestamps_ms - pulsed.timestamps_ms[0] >= LOSS_AT_S * 1000.0
    regions = pulsed.regions.copy()
    regions[lost, 0] = pulseless.regions[lost, 0]

    weights = tracker_after(Recording(pulsed.timestamps_ms, regions)).region_weights()

    assert weights[0] <= PULSELESS_WEIGHT_CEILING
    assert min(weights[1], weights[2]) >= PULSED_WEIGHT_FLOOR


def weights_after_gap(gap_ms: float) -> NDArray[np.float64]:
    recording, _ = offset_regions_recording(
        STEADY_BPM,
        WEIGHT_SEED + 8,
        BEFORE_GAP_S + AFTER_GAP_S + 1.0,
        (0.0, 0.0, 0.0),
        (STRONG_SNR_DB, CLEAN_SNR_DB, WEAK_SNR_DB),
    )
    tracker = HrvTracker()
    feed(tracker, recording.until(BEFORE_GAP_S))
    feed(tracker, recording.after(BEFORE_GAP_S).until(AFTER_GAP_S).shifted(gap_ms))
    return tracker.region_weights()


def test_weights_from_a_window_that_ended_recently_still_count_after_a_gap() -> None:
    assert FRESH_GAP_MS < STALE_RECORD_MS

    weights = weights_after_gap(FRESH_GAP_MS)

    assert float(np.ptp(weights)) >= UNEQUAL_SPREAD


def test_weights_from_a_window_too_old_for_the_buffer_are_ignored() -> None:
    assert STALE_GAP_MS > STALE_RECORD_MS

    weights = weights_after_gap(STALE_GAP_MS)

    assert weights[0] == weights[1] == weights[2]


def test_kept_shares_sum_to_one_over_the_kept_regions_in_their_ratio() -> None:
    shares = kept_shares(np.array([0.2, 0.6, 0.2]), np.array([True, True, False]))

    assert shares == pytest.approx(np.array([0.25, 0.75]))
    assert float(shares.sum()) == pytest.approx(1.0)


def test_kept_shares_with_no_kept_weight_are_equal() -> None:
    shares = kept_shares(np.array([0.0, 0.0, 1.0]), np.array([True, True, False]))

    assert shares == pytest.approx(np.array([0.5, 0.5]))
