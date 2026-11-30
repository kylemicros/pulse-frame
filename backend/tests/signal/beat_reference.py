import math

import numpy as np
from numpy.typing import NDArray
from scipy.signal import butter, find_peaks, sosfiltfilt

GUIDE_HALF_WIDTH_HZ = 0.4
GUIDE_FLOOR_HZ = 0.3
GUIDE_ORDER = 2
SPACING_SHARE = 0.6
APEX_REACH_SHARE = 0.3
FOOT_REACH_SHARE = 0.6
TEMPLATE_LEAD_SHARE = 0.3
MIN_TEMPLATE_CORRELATION = 0.6
MIN_TEMPLATE_BEATS = 3
MIN_CYCLES = 12
CYCLE_POINTS = 64
TODAYS_SNR_FLOOR_DB = 0.0
TODAYS_READING_FLOOR_DB = 3.0


def zero_phase_band(
    values: NDArray[np.float64], fs_hz: float, low_hz: float, high_hz: float, order: int
) -> NDArray[np.float64]:
    sections = butter(
        order, [low_hz, high_hz], btype="bandpass", fs=fs_hz, output="sos"
    )
    padlen = min(3 * (2 * sections.shape[0] + 1), values.shape[-1] - 1)
    return sosfiltfilt(sections, values, padlen=padlen)


def guide_band(
    values: NDArray[np.float64], rate_hz: float, fs_hz: float
) -> NDArray[np.float64]:
    low_hz = max(GUIDE_FLOOR_HZ, rate_hz - GUIDE_HALF_WIDTH_HZ)
    return zero_phase_band(
        values, fs_hz, low_hz, rate_hz + GUIDE_HALF_WIDTH_HZ, GUIDE_ORDER
    )


def guide_peaks(
    guide: NDArray[np.float64], rate_hz: float, fs_hz: float
) -> NDArray[np.intp]:
    shortest = math.ceil(SPACING_SHARE * fs_hz / rate_hz)
    peaks, _ = find_peaks(guide, distance=max(1, shortest))
    return peaks


def cycle_snr_db(blood: NDArray[np.float64], peaks: NDArray[np.intp]) -> float:
    if peaks.size < MIN_CYCLES + 1:
        return -math.inf
    starts = peaks[:-1].astype(np.float64)
    lengths = np.diff(peaks).astype(np.float64)
    phases = np.arange(CYCLE_POINTS) / CYCLE_POINTS
    positions = starts[:, None] + lengths[:, None] * phases[None, :]
    cycles = np.interp(positions, np.arange(blood.size), blood)
    cycles -= cycles.mean(axis=1, keepdims=True)
    template = cycles.mean(axis=0)
    clean = float(template.var())
    noise = float((cycles - template).var())
    if clean <= 0.0:
        return -math.inf
    if noise <= 0.0:
        return math.inf
    return 10.0 * math.log10(clean / noise)


def todays_window_snr_db(
    regions: NDArray[np.float64], rate_hz: float, fs_hz: float
) -> float:
    if regions.shape[0] < 2:
        return -math.inf
    blood = -regions
    return max(
        cycle_snr_db(
            held_out,
            guide_peaks(
                guide_band(
                    np.delete(blood, index, axis=0).mean(axis=0), rate_hz, fs_hz
                ),
                rate_hz,
                fs_hz,
            ),
        )
        for index, held_out in enumerate(blood)
    )


def todays_timing_pulse(regions: NDArray[np.float64]) -> NDArray[np.float64]:
    return regions.mean(axis=0)


def todays_beats(
    timestamps_ms: NDArray[np.float64],
    pulse: NDArray[np.float64],
    rate_hz: float,
    fs_hz: float,
) -> NDArray[np.float64]:
    grid_ms, rows = resampled(timestamps_ms, pulse, fs_hz)
    blood = rows.mean() - rows
    if blood.size < 3 or not np.ptp(blood) > 0.0:
        return np.empty(0)
    period = fs_hz / rate_hz
    peaks = guide_peaks(guide_band(blood, rate_hz, fs_hz), rate_hz, fs_hz)
    times = upstroke_midpoints(grid_ms, blood, peaks, period)
    kept = times[matches_template(grid_ms, blood, times, period)]
    return spaced(kept, SPACING_SHARE * 1000.0 / rate_hz)


def upstroke_midpoints(
    grid_ms: NDArray[np.float64],
    shape: NDArray[np.float64],
    peaks: NDArray[np.intp],
    period: float,
) -> NDArray[np.float64]:
    last = shape.size - 1
    times: list[float] = []
    for peak in peaks:
        low = max(0, int(peak - APEX_REACH_SHARE * period))
        high = min(last, int(peak + APEX_REACH_SHARE * period))
        apex = low + int(np.argmax(shape[low : high + 1]))
        reach = max(0, int(apex - FOOT_REACH_SHARE * period))
        foot = reach + int(np.argmin(shape[reach : apex + 1]))
        if not shape[apex] > shape[foot]:
            continue
        rise = shape[foot : apex + 1]
        level = 0.5 * (rise[0] + rise[-1])
        below = np.flatnonzero((rise[:-1] < level) & (rise[1:] >= level))
        step = foot + int(below[-1])
        share = (level - shape[step]) / (shape[step + 1] - shape[step])
        times.append(float(grid_ms[step] + share * (grid_ms[step + 1] - grid_ms[step])))
    return np.array(times, dtype=np.float64)


def matches_template(
    grid_ms: NDArray[np.float64],
    shape: NDArray[np.float64],
    times_ms: NDArray[np.float64],
    period: float,
) -> NDArray[np.bool_]:
    length = round(period)
    indices = np.arange(shape.size, dtype=np.float64)
    centres = np.interp(times_ms, grid_ms, indices)
    positions = (centres - TEMPLATE_LEAD_SHARE * length)[:, None] + np.arange(length)
    inside = (positions[:, 0] >= 0.0) & (positions[:, -1] <= shape.size - 1)
    matches = np.ones(times_ms.size, dtype=np.bool_)
    if np.count_nonzero(inside) < MIN_TEMPLATE_BEATS:
        return matches
    beats = np.interp(positions[inside], indices, shape)
    template = np.median(beats, axis=0)
    centred = beats - beats.mean(axis=1, keepdims=True)
    template_centred = template - template.mean()
    norms = np.linalg.norm(centred, axis=1) * np.linalg.norm(template_centred)
    correlations = np.divide(
        centred @ template_centred,
        norms,
        out=np.zeros(beats.shape[0]),
        where=norms > 0.0,
    )
    matches[inside] = correlations >= MIN_TEMPLATE_CORRELATION
    return matches


def spaced(times_ms: NDArray[np.float64], shortest_ms: float) -> NDArray[np.float64]:
    kept: list[float] = []
    for time_ms in np.sort(times_ms):
        if not kept or time_ms - kept[-1] >= shortest_ms:
            kept.append(float(time_ms))
    return np.array(kept, dtype=np.float64)


def resampled(
    timestamps_ms: NDArray[np.float64], values: NDArray[np.float64], fs_hz: float
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    times = np.asarray(timestamps_ms, dtype=np.float64)
    samples = np.asarray(values, dtype=np.float64)
    largest_before = np.maximum.accumulate(times)[:-1]
    keep = np.concatenate(([True], times[1:] > largest_before))
    kept_times = times[keep]
    span_ms = kept_times[-1] - kept_times[0]
    count = int(np.floor(span_ms * fs_hz / 1000.0)) + 1
    grid = np.minimum(
        kept_times[0] + np.arange(count) * (1000.0 / fs_hz), kept_times[-1]
    )
    return grid, np.interp(grid, kept_times, samples[keep])
