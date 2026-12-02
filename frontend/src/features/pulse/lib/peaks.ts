import { PulseError } from "@/features/pulse/lib/pulse-errors"
import { argsort } from "@/features/pulse/lib/stats"

export function localMaxima(values: ArrayLike<number>): number[] {
  const peaks: number[] = []
  const last = values.length - 1
  let index = 1
  while (index < last) {
    if (values[index - 1] < values[index]) {
      let ahead = index + 1
      while (ahead < last && values[ahead] === values[index]) {
        ahead += 1
      }
      if (values[ahead] < values[index]) {
        peaks.push(Math.floor((index + ahead - 1) / 2))
        index = ahead
      }
    }
    index += 1
  }
  return peaks
}

function keptByDistance(peaks: readonly number[], heights: readonly number[], distance: number): boolean[] {
  const shortest = Math.ceil(distance)
  const keep = peaks.map(() => true)
  const order = argsort(heights)
  for (let rank = peaks.length - 1; rank >= 0; rank -= 1) {
    const current = order[rank]
    if (!keep[current]) {
      continue
    }
    for (let earlier = current - 1; earlier >= 0 && peaks[current] - peaks[earlier] < shortest; earlier -= 1) {
      keep[earlier] = false
    }
    for (let later = current + 1; later < peaks.length && peaks[later] - peaks[current] < shortest; later += 1) {
      keep[later] = false
    }
  }
  return keep
}

export function findPeaks(values: readonly number[], distance: number): number[] {
  if (!(distance >= 1)) {
    throw new PulseError(
      "BAD_WINDOW",
      `The peak distance must be at least 1 sample, got ${distance}.`,
      "Pass a peak distance of 1 sample or more.",
    )
  }
  const peaks = localMaxima(values)
  const keep = keptByDistance(
    peaks,
    peaks.map((peak) => values[peak]),
    distance,
  )
  return peaks.filter((_, index) => keep[index])
}
