export const SEARCH_LOW_HZ = 0.7
export const SEARCH_HIGH_HZ = 4
export const FFT_GRID_BPM = 0.25
export const MAIN_LOBE_BINS = 2
const EDGE_TOLERANCE_HZ = 0.02
const OUTSIDE_REACH_HZ = 0.3

export function isFlankOfOutsidePeak(
  freqsHz: ArrayLike<number>,
  power: ArrayLike<number>,
  bandHz: readonly [number, number],
  peakIndex: number,
): boolean {
  const [lowHz, highHz] = bandHz
  for (let index = 0; index < freqsHz.length; index += 1) {
    const freqHz = freqsHz[index]
    const below = freqHz >= lowHz - OUTSIDE_REACH_HZ && freqHz <= lowHz - EDGE_TOLERANCE_HZ
    const above = freqHz >= highHz + EDGE_TOLERANCE_HZ && freqHz <= highHz + OUTSIDE_REACH_HZ
    if ((below || above) && freqHz > 0 && power[index] > power[peakIndex]) {
      return true
    }
  }
  return false
}
