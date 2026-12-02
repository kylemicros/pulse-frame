import { checkPositiveSeconds, checkSampleRate, checkValueRows, RGB_CHANNELS } from "@/features/pulse/lib/checks"
import { mean, standardDeviation } from "@/features/pulse/lib/stats"

export const POS_WINDOW_S = 1.6

type Channels = { red: Float64Array; green: Float64Array; blue: Float64Array }

type Buffers = { s1: Float64Array; s2: Float64Array; combined: Float64Array }

export function posPulse(rgb: readonly (readonly number[])[], fsHz: number, windowS: number = POS_WINDOW_S): number[] {
  checkSampleRate(fsHz)
  checkValueRows(rgb, RGB_CHANNELS)
  checkPositiveSeconds("The POS window", windowS)
  const count = rgb.length
  const channels: Channels = {
    red: Float64Array.from(rgb, (row) => row[0]),
    green: Float64Array.from(rgb, (row) => row[1]),
    blue: Float64Array.from(rgb, (row) => row[2]),
  }
  const pulse = new Float64Array(count)
  const length = Math.min(count, Math.max(2, Math.ceil(windowS * fsHz)))
  const buffers: Buffers = {
    s1: new Float64Array(length),
    s2: new Float64Array(length),
    combined: new Float64Array(length),
  }
  for (let start = 0; start + length <= count; start += 1) {
    const { combined } = windowPulse(channels, start, buffers)
    for (let offset = 0; offset < length; offset += 1) {
      pulse[start + offset] += combined[offset]
    }
  }
  return Array.from(pulse)
}

function channelMean(channel: Float64Array, start: number, length: number): number {
  let total = 0
  for (let offset = 0; offset < length; offset += 1) {
    total += channel[start + offset]
  }
  return total / length
}

function windowPulse(channels: Channels, start: number, buffers: Buffers): Buffers {
  const { s1, s2, combined } = buffers
  const { red: reds, green: greens, blue: blues } = channels
  const length = s1.length
  const redMean = channelMean(reds, start, length)
  const greenMean = channelMean(greens, start, length)
  const blueMean = channelMean(blues, start, length)
  for (let offset = 0; offset < length; offset += 1) {
    const red = safeDivide(reds[start + offset], redMean)
    const green = safeDivide(greens[start + offset], greenMean)
    const blue = safeDivide(blues[start + offset], blueMean)
    s1[offset] = green - blue
    s2[offset] = -2 * red + green + blue
  }
  const alpha = safeDivide(standardDeviation(s1), standardDeviation(s2))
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
