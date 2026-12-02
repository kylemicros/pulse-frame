import { defaultRng } from "@/features/pulse/lib/random"
import { SEARCH_LOW_HZ } from "@/features/pulse/lib/spectrum"
import { mean } from "@/features/pulse/lib/stats"

export const MS_PER_MINUTE = 60_000
export const MIN_MINUTE_BPM = SEARCH_LOW_HZ * 60
export const BREATH_BEATS = 5
export const RESAMPLES = 2000
export const RANGE_SEED = 20_261_125
export const PERCENTILES = [2.5, 97.5] as const

export type BpmRange = { low: number; high: number }

export function minuteBpm(acceptedIbisMs: readonly number[]): number | null {
  const bpm = MS_PER_MINUTE / mean(acceptedIbisMs)
  return bpm < MIN_MINUTE_BPM ? null : bpm
}

export function blockLength(count: number): number {
  return Math.max(Math.ceil(count ** (1 / 3)), BREATH_BEATS)
}

export function resampledMeans(ibisMs: readonly number[], length: number): Float64Array {
  const count = ibisMs.length
  const blocks = Math.ceil(count / length)
  const starts = defaultRng(RANGE_SEED).integers(0, count, RESAMPLES * blocks)
  const means = new Float64Array(RESAMPLES)
  const picked = new Float64Array(count)
  for (let resample = 0; resample < RESAMPLES; resample += 1) {
    for (let position = 0; position < count; position += 1) {
      const block = Math.floor(position / length)
      const start = starts[resample * blocks + block]
      picked[position] = ibisMs[(start + (position % length)) % count]
    }
    means[resample] = mean(picked)
  }
  return means
}

function percentile(sorted: Float64Array, share: number): number {
  const index = (sorted.length - 1) * share
  const below = Math.floor(index)
  const gamma = index - below
  const previous = sorted[below]
  const next = sorted[Math.min(below + 1, sorted.length - 1)]
  const difference = next - previous
  if (gamma >= 0.5) {
    return next - difference * (1 - gamma)
  }
  return previous + difference * gamma
}

export function bpmRange(acceptedIbisMs: readonly number[]): BpmRange | null {
  const length = blockLength(acceptedIbisMs.length)
  if (acceptedIbisMs.length < length + 1) {
    return null
  }
  const bpm = minuteBpm(acceptedIbisMs)
  if (bpm === null) {
    return null
  }
  const sorted = resampledMeans(acceptedIbisMs, length).toSorted()
  const [lowMs, highMs] = PERCENTILES.map((share) => percentile(sorted, share / 100))
  return {
    low: Math.min(MS_PER_MINUTE / highMs, bpm),
    high: Math.max(MS_PER_MINUTE / lowMs, bpm),
  }
}
