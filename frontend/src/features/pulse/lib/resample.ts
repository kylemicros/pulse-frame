import {
  checkMinSamples,
  checkRowsMatch,
  checkSampleRate,
  checkTimestampArray,
  checkValueRows,
} from "@/features/pulse/lib/checks"

export type Resampled = { gridMs: number[]; resampled: number[][] }

export function resampleUniform(
  timestampsMs: readonly number[],
  values: readonly (readonly number[])[],
  fsHz: number,
): Resampled {
  checkSampleRate(fsHz)
  checkTimestampArray(timestampsMs)
  checkValueRows(values, null)
  checkRowsMatch(timestampsMs, values)
  const kept = strictlyIncreasingIndices(timestampsMs)
  checkMinSamples(kept.length, 2, "Resampling with increasing timestamps")
  const timesMs = kept.map((index) => timestampsMs[index])
  const rows = kept.map((index) => values[index])
  const lastMs = timesMs.at(-1) ?? Number.NaN
  const gridMs = uniformGrid(timesMs[0], lastMs, fsHz)
  const last = timesMs.length - 1
  let index = 0
  const resampled = gridMs.map((timeMs) => {
    while (index < last && timesMs[index + 1] <= timeMs) {
      index += 1
    }
    const left = rows[index]
    if (index === last || timeMs === timesMs[index]) {
      return [...left]
    }
    const right = rows[index + 1]
    const spanMs = timesMs[index + 1] - timesMs[index]
    const offsetMs = timeMs - timesMs[index]
    return left.map((value, channel) => ((right[channel] - value) / spanMs) * offsetMs + value)
  })
  return { gridMs, resampled }
}

function strictlyIncreasingIndices(timestampsMs: readonly number[]): number[] {
  const kept: number[] = []
  let largest = Number.NEGATIVE_INFINITY
  timestampsMs.forEach((timeMs, index) => {
    if (index === 0 || timeMs > largest) {
      kept.push(index)
    }
    largest = Math.max(largest, timeMs)
  })
  return kept
}

function uniformGrid(firstMs: number, lastMs: number, fsHz: number): number[] {
  const count = Math.floor(((lastMs - firstMs) * fsHz) / 1000) + 1
  const spacingMs = 1000 / fsHz
  return Array.from({ length: count }, (_, index) => Math.min(firstMs + index * spacingMs, lastMs))
}
