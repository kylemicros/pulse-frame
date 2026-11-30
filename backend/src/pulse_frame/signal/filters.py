from functools import lru_cache

import numpy as np
from numpy.typing import NDArray
from scipy.signal import butter, freqz_sos, sosfiltfilt

from pulse_frame.signal.checks import (
    check_band,
    check_cutoff,
    check_sample_rate,
    check_signal,
)

BUTTERWORTH_ORDER = 4
PASS_LOW_HZ = 0.5
PASS_HIGH_HZ = 4.5


def bandpass(
    x: NDArray[np.float64],
    fs_hz: float,
    low_hz: float = PASS_LOW_HZ,
    high_hz: float = PASS_HIGH_HZ,
    order: int = BUTTERWORTH_ORDER,
) -> NDArray[np.float64]:
    return zero_phase(x, bandpass_sections(fs_hz, low_hz, high_hz, order))


def highpass(
    x: NDArray[np.float64],
    fs_hz: float,
    cutoff_hz: float,
    order: int = BUTTERWORTH_ORDER,
) -> NDArray[np.float64]:
    return zero_phase(x, highpass_sections(fs_hz, cutoff_hz, order))


def zero_phase(x: NDArray[np.float64], sos: NDArray[np.float64]) -> NDArray[np.float64]:
    samples = np.asarray(x, dtype=np.float64)
    check_signal(samples)
    if samples.size < 2:
        return samples - samples.mean() if samples.size else samples.copy()
    padlen = min(3 * (2 * sos.shape[0] + 1), samples.size - 1)
    return sosfiltfilt(sos, samples, padlen=padlen)


@lru_cache(maxsize=8)
def highpass_sections(
    fs_hz: float, cutoff_hz: float, order: int = BUTTERWORTH_ORDER
) -> NDArray[np.float64]:
    check_sample_rate(fs_hz)
    check_cutoff(fs_hz, cutoff_hz)
    return butter(order, cutoff_hz, btype="highpass", fs=fs_hz, output="sos")


@lru_cache(maxsize=8)
def bandpass_sections(
    fs_hz: float, low_hz: float, high_hz: float, order: int = BUTTERWORTH_ORDER
) -> NDArray[np.float64]:
    check_sample_rate(fs_hz)
    check_band(fs_hz, low_hz, high_hz)
    return butter(order, [low_hz, high_hz], btype="bandpass", fs=fs_hz, output="sos")


def zero_phase_cross_gain(
    freqs: NDArray[np.float64],
    fs_hz: float,
    low_hz: float = PASS_LOW_HZ,
    high_hz: float = PASS_HIGH_HZ,
) -> NDArray[np.float64]:
    sos = bandpass_sections(fs_hz, low_hz, high_hz, BUTTERWORTH_ORDER)
    _, response = freqz_sos(sos, worN=np.asarray(freqs, dtype=np.float64), fs=fs_hz)
    return np.abs(response) ** 4
