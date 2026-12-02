import { checkPositiveSeconds, checkSampleRate, checkValueRows, RGB_CHANNELS } from "@/features/pulse/lib/checks"
import { mean, spread } from "@/features/pulse/lib/stats"

export const POS_WINDOW_S = 1.6

type Buffers = { s1: Float64Array; s2: Float64Array; combined: Float64Array }

export function posPulse(rgb: readonly (readonly number[])[], fsHz: number, windowS: number = POS_WINDOW_S): number[] {
  checkSampleRate(fsHz)
  checkValueRows(rgb, RGB_CHANNELS)
  checkPositiveSeconds("The POS window", windowS)
  const count = rgb.length
  const pulse = Array.from({ length: count }, () => 0)
  const length = Math.min(count, Math.max(2, Math.ceil(windowS * fsHz)))
  const buffers: Buffers = {
    s1: new Float64Array(length),
    s2: new Float64Array(length),
    combined: new Float64Array(length),
  }
  for (let start = 0; start + length <= count; start += 1) {
    const { combined } = windowPulse(rgb, start, buffers)
    for (let offset = 0; offset < length; offset += 1) {
      pulse[start + offset] += combined[offset]
    }
  }
  return pulse
}

function channelMean(rgb: readonly (readonly number[])[], start: number, length: number, channel: number): number {
  let sum = 0
  for (let offset = 0; offset < length; offset += 1) {
    sum += rgb[start + offset][channel]
  }
  return sum / length
}

function windowPulse(rgb: readonly (readonly number[])[], start: number, buffers: Buffers): Buffers {
  const { s1, s2, combined } = buffers
  const length = s1.length
  const redMean = channelMean(rgb, start, length, 0)
  const greenMean = channelMean(rgb, start, length, 1)
  const blueMean = channelMean(rgb, start, length, 2)
  for (let offset = 0; offset < length; offset += 1) {
    const row = rgb[start + offset]
    const red = safeDivide(row[0], redMean)
    const green = safeDivide(row[1], greenMean)
    const blue = safeDivide(row[2], blueMean)
    s1[offset] = green - blue
    s2[offset] = -2 * red + green + blue
  }
  const alpha = safeDivide(spread(s1), spread(s2))
  for (let offset = 0; offset < length; offset += 1) {
    combined[offset] = s1[offset] + alpha * s2[offset]
  }
  const centre = mean(combined)
  for (let offset = 0; offset < length; offset += 1) {
    combined[offset] -= centre
  }
  return buffers
}

function safeDivide(numerator: number, denominator: number): number {
  return denominator === 0 ? 0 : numerator / denominator
}
