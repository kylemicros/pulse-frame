import {
  checkRate,
  checkRegionPulses,
  checkRegionSnrs,
  checkRegionWeights,
  checkSampleFlags,
  checkSampleRate,
  checkSignal,
  checkTimestamp,
  checkTimestampArray,
} from "@/features/pulse/lib/checks"
import { bandpassBetween, highpass, PASS_HIGH_HZ } from "@/features/pulse/lib/filters"
import { medianFilter } from "@/features/pulse/lib/median-filter"
import { findPeaks } from "@/features/pulse/lib/peaks"
import { MAX_GAP_MS } from "@/features/pulse/lib/pulse-tracker"
import { resampleUniform } from "@/features/pulse/lib/resample"
import { PulseError } from "@/features/pulse/lib/pulse-errors"
import { interp, mean, median, roundHalfEven, rowsMean, searchSorted, sum, variance } from "@/features/pulse/lib/stats"
import type { Interval, IntervalFlag } from "@/features/pulse/types"

export const MIN_IBI_MS = 300
export const MAX_IBI_MS = 2000
export const OFF_MEDIAN_SHARE = 0.3
export const MEDIAN_SPAN = 11
export const FLAG_GUARD_MS = 1600
export const SNR_FLOOR_DB = 0
export const MIN_SNR_REGIONS = 2
export const BEAT_SPACING_SHARE = 0.6
export const GUIDE_HALF_WIDTH_HZ = 0.4
export const GUIDE_FLOOR_HZ = 0.3
export const RATE_BAND_ORDER = 2
export const HIGHEST_RATE_HZ = PASS_HIGH_HZ - GUIDE_HALF_WIDTH_HZ
export const APEX_REACH_SHARE = 0.3
export const FOOT_REACH_SHARE = 0.6
export const TEMPLATE_LEAD_SHARE = 0.3
export const MIN_TEMPLATE_CORRELATION = 0.6
export const MIN_TEMPLATE_BEATS = 3
export const MIN_SNR_CYCLES = 12
export const CYCLE_POINTS = 64
export const BEAT_BAND_LOW_SHARE = 0.7
export const BEAT_BAND_ORDER = 6
export const BREATHING_SIDEBAND_HZ = 0.4
export const REGION_WEIGHT_FLOOR = 1e-9
export const WEIGHT_SNR_LIMIT_DB = 300
export const REJECTION_ORDER: readonly IntervalFlag[] = ["gap", "motion", "low_quality", "edge", "out_of_range", "off_median"]

type Rows = readonly (readonly number[])[]

export type LabelInputs = {
  sampleTimesMs: readonly number[]
  moving: readonly boolean[]
  lowQuality: readonly boolean[]
  stableUntilMs: number
}

export function ibiMs(interval: Interval): number {
  return interval.endMs - interval.startMs
}

export function isAccepted(interval: Interval): boolean {
  return interval.flag === "ok"
}

export function rateGuidedBeats(timestampsMs: readonly number[], pulse: readonly number[], rateHz: number, fsHz = 30): number[] {
  checkRate(rateHz, HIGHEST_RATE_HZ)
  checkSignal(pulse)
  const { gridMs, resampled } = resampleUniform(
    timestampsMs,
    pulse.map((value) => [value]),
    fsHz,
  )
  const column = resampled.map((row) => row[0])
  const centre = mean(column)
  const blood = column.map((value) => centre - value)
  if (blood.length < 3 || !(Math.max(...blood) - Math.min(...blood) > 0)) {
    return []
  }
  const period = fsHz / rateHz
  const peaks = guidePeaks(rateBand(blood, rateHz, fsHz), rateHz, fsHz)
  const times = upstrokeMidpoints(gridMs, blood, peaks, period)
  const matches = matchesTemplate(gridMs, blood, times, period)
  return spacedBeats(
    times.filter((_, index) => matches[index]),
    (BEAT_SPACING_SHARE * 1000) / rateHz,
  )
}

export function rateBand(values: readonly number[], rateHz: number, fsHz: number): number[] {
  const lowHz = Math.max(GUIDE_FLOOR_HZ, rateHz - GUIDE_HALF_WIDTH_HZ)
  const highHz = rateHz + GUIDE_HALF_WIDTH_HZ
  return bandpassBetween(values, fsHz, lowHz, highHz, RATE_BAND_ORDER)
}

export function beatBand(values: readonly number[], rateHz: number, fsHz = 30): number[] {
  checkRate(rateHz, HIGHEST_RATE_HZ)
  return highpass(values, fsHz, beatBandEdgeHz(rateHz), BEAT_BAND_ORDER)
}

export function beatBandEdgeHz(rateHz: number): number {
  const shareHz = BEAT_BAND_LOW_SHARE * rateHz
  const belowBreathingHz = rateHz - BREATHING_SIDEBAND_HZ
  if (belowBreathingHz <= 0) {
    return shareHz
  }
  return Math.min(shareHz, belowBreathingHz)
}

export function timingPulse(regions: Rows, weights: readonly number[], rateHz: number, fsHz = 30): number[] {
  checkRegionPulses(regions)
  checkRegionWeights(weights, regions.length)
  const count = regions[0].length
  const combined = Array.from({ length: count }, (_, index) => {
    let total = 0
    for (let region = 0; region < regions.length; region += 1) {
      total += weights[region] * regions[region][index]
    }
    return total
  })
  return beatBand(combined, rateHz, fsHz)
}

export function regionWeights(snrsDb: readonly number[]): number[] {
  checkRegionSnrs(snrsDb)
  const unbounded = snrsDb.filter((snrDb) => snrDb === Number.POSITIVE_INFINITY).length
  if (unbounded > 0) {
    return snrsDb.map((snrDb) => (snrDb === Number.POSITIVE_INFINITY ? 1 : 0) / unbounded)
  }
  const raw = snrsDb.map((snrDb) => {
    const bounded = Number.isFinite(snrDb) ? Math.min(Math.max(snrDb, -WEIGHT_SNR_LIMIT_DB), WEIGHT_SNR_LIMIT_DB) : snrDb
    const power = 10 ** (bounded / 10)
    return Math.sqrt(power) * Math.sqrt(1 + power) + REGION_WEIGHT_FLOOR
  })
  const total = sum(raw)
  return raw.map((value) => value / total)
}

export function guidePeaks(guide: readonly number[], rateHz: number, fsHz: number): number[] {
  const shortest = Math.ceil((BEAT_SPACING_SHARE * fsHz) / rateHz)
  return findPeaks(guide, Math.max(1, shortest))
}

export function crossRegionSnrDb(regions: Rows, rateHz: number, fsHz = 30): number {
  return regionSnrsDb(regions, rateHz, fsHz).reduce((best, snrDb) => Math.max(best, snrDb), Number.NEGATIVE_INFINITY)
}

export function regionSnrsDb(regions: Rows, rateHz: number, fsHz = 30): number[] {
  checkRate(rateHz, HIGHEST_RATE_HZ)
  checkSampleRate(fsHz)
  checkRegionPulses(regions)
  if (regions.length < MIN_SNR_REGIONS) {
    return regions.map(() => Number.NEGATIVE_INFINITY)
  }
  const blood = regions.map((row) => row.map((value) => -value))
  return blood.map((heldOut, index) => {
    const combined = rowsMean(blood.filter((_, other) => other !== index))
    return cycleSnrDb(heldOut, guidePeaks(rateBand(combined, rateHz, fsHz), rateHz, fsHz))
  })
}

export function cycleSnrDb(blood: readonly number[], peaks: readonly number[]): number {
  if (peaks.length < MIN_SNR_CYCLES + 1) {
    return Number.NEGATIVE_INFINITY
  }
  const indices = blood.map((_, index) => index)
  const cycleCount = peaks.length - 1
  const cycles: Float64Array[] = []
  for (let cycle = 0; cycle < cycleCount; cycle += 1) {
    const start = peaks[cycle]
    const length = peaks[cycle + 1] - peaks[cycle]
    const row = new Float64Array(CYCLE_POINTS)
    for (let point = 0; point < CYCLE_POINTS; point += 1) {
      row[point] = interp(start + length * (point / CYCLE_POINTS), indices, blood)
    }
    const centre = mean(row)
    for (let point = 0; point < CYCLE_POINTS; point += 1) {
      row[point] -= centre
    }
    cycles.push(row)
  }
  const template = new Float64Array(CYCLE_POINTS)
  for (let point = 0; point < CYCLE_POINTS; point += 1) {
    let total = cycles[0][point]
    for (let cycle = 1; cycle < cycleCount; cycle += 1) {
      total += cycles[cycle][point]
    }
    template[point] = total / cycleCount
  }
  const residue = new Float64Array(cycleCount * CYCLE_POINTS)
  cycles.forEach((row, cycle) => {
    for (let point = 0; point < CYCLE_POINTS; point += 1) {
      residue[cycle * CYCLE_POINTS + point] = row[point] - template[point]
    }
  })
  const clean = variance(template)
  const noise = variance(residue)
  if (clean <= 0) {
    return Number.NEGATIVE_INFINITY
  }
  if (noise <= 0) {
    return Number.POSITIVE_INFINITY
  }
  return 10 * Math.log10(clean / noise)
}

function firstMax(values: readonly number[], from: number, to: number): number {
  let best = from
  for (let index = from + 1; index <= to; index += 1) {
    if (values[index] > values[best]) {
      best = index
    }
  }
  return best
}

function firstMin(values: readonly number[], from: number, to: number): number {
  let best = from
  for (let index = from + 1; index <= to; index += 1) {
    if (values[index] < values[best]) {
      best = index
    }
  }
  return best
}

export function upstrokeMidpoints(gridMs: readonly number[], shape: readonly number[], peaks: readonly number[], period: number): number[] {
  const last = shape.length - 1
  const times: number[] = []
  for (const peak of peaks) {
    const low = Math.max(0, Math.trunc(peak - APEX_REACH_SHARE * period))
    const high = Math.min(last, Math.trunc(peak + APEX_REACH_SHARE * period))
    const apex = firstMax(shape, low, high)
    const reach = Math.max(0, Math.trunc(apex - FOOT_REACH_SHARE * period))
    const foot = firstMin(shape, reach, apex)
    if (!(shape[apex] > shape[foot])) {
      continue
    }
    times.push(levelCrossingMs(gridMs, shape, foot, apex))
  }
  return times
}

function levelCrossingMs(gridMs: readonly number[], shape: readonly number[], foot: number, apex: number): number {
  const level = 0.5 * (shape[foot] + shape[apex])
  let step = -1
  for (let index = foot; index < apex; index += 1) {
    if (shape[index] < level && shape[index + 1] >= level) {
      step = index
    }
  }
  if (step === -1) {
    throw new PulseError(
      "BAD_VALUES",
      "The upstroke between a beat's foot and its apex never crosses its middle level, so the beat cannot be timed.",
      "Pass a finite pulse whose apex lies above its foot.",
    )
  }
  const before = shape[step]
  const after = shape[step + 1]
  const share = (level - before) / (after - before)
  return gridMs[step] + share * (gridMs[step + 1] - gridMs[step])
}

export function matchesTemplate(gridMs: readonly number[], shape: readonly number[], timesMs: readonly number[], period: number): boolean[] {
  const length = roundHalfEven(period)
  const indices = shape.map((_, index) => index)
  const firsts = timesMs.map((timeMs) => interp(timeMs, gridMs, indices) - TEMPLATE_LEAD_SHARE * length)
  const inside = firsts.map((first) => first >= 0 && first + (length - 1) <= shape.length - 1)
  if (inside.filter(Boolean).length < MIN_TEMPLATE_BEATS) {
    return timesMs.map(() => true)
  }
  const beats = firsts.flatMap((first, index) =>
    inside[index] ? [Array.from({ length }, (_, offset) => interp(first + offset, indices, shape))] : [],
  )
  const correlations = templateCorrelations(beats)
  let next = 0
  return inside.map((isInside) => {
    if (!isInside) {
      return true
    }
    next += 1
    return correlations[next - 1] >= MIN_TEMPLATE_CORRELATION
  })
}

export function templateCorrelations(beats: Rows): number[] {
  const length = beats[0]?.length ?? 0
  const template = Array.from({ length }, (_, point) => median(beats.map((beat) => beat[point])))
  const templateCentre = mean(template)
  const templateCentred = template.map((value) => value - templateCentre)
  let templateSquares = 0
  for (const value of templateCentred) {
    templateSquares += value * value
  }
  const templateNorm = Math.sqrt(templateSquares)
  return beats.map((beat) => {
    const centre = mean(beat)
    const centred = beat.map((value) => value - centre)
    const norm = Math.sqrt(sum(centred.map((value) => value * value))) * templateNorm
    if (!(norm > 0)) {
      return 0
    }
    let product = 0
    centred.forEach((value, point) => {
      product += value * templateCentred[point]
    })
    return product / norm
  })
}

export function spacedBeats(timesMs: readonly number[], shortestMs: number): number[] {
  const kept: number[] = []
  for (const timeMs of Float64Array.from(timesMs).toSorted()) {
    const lastMs = kept.at(-1)
    if (lastMs === undefined || timeMs - lastMs >= shortestMs) {
      kept.push(timeMs)
    }
  }
  return kept
}

export function nearFlaggedSample(startsMs: readonly number[], endsMs: readonly number[], flaggedMs: readonly number[]): boolean[] {
  const ordered = Float64Array.from(flaggedMs).toSorted()
  return startsMs.map((startMs, index) => {
    const first = searchSorted(ordered, startMs - FLAG_GUARD_MS, "left")
    const afterLast = searchSorted(ordered, endsMs[index] + FLAG_GUARD_MS, "right")
    return afterLast > first
  })
}

function spansGap(startsMs: readonly number[], endsMs: readonly number[], timesMs: readonly number[]): boolean[] {
  const gaps: [number, number][] = []
  for (let index = 1; index < timesMs.length; index += 1) {
    if (timesMs[index] - timesMs[index - 1] > MAX_GAP_MS) {
      gaps.push([timesMs[index - 1], timesMs[index]])
    }
  }
  return startsMs.map((startMs, index) => gaps.some(([fromMs, toMs]) => startMs < toMs && endsMs[index] > fromMs))
}

export function offLocalMedian(ibisMs: readonly number[]): boolean[] {
  const local = medianFilter(ibisMs, MEDIAN_SPAN)
  return ibisMs.map((ibi, index) => Math.abs(ibi - local[index]) > OFF_MEDIAN_SHARE * local[index])
}

export function labelIntervals(beatsMs: readonly number[], inputs: LabelInputs): Interval[] {
  const { sampleTimesMs, moving, lowQuality, stableUntilMs } = inputs
  checkTimestampArray(beatsMs)
  checkTimestampArray(sampleTimesMs)
  checkSampleFlags(sampleTimesMs, moving, "moving")
  checkSampleFlags(sampleTimesMs, lowQuality, "low_quality")
  checkTimestamp(stableUntilMs)
  if (beatsMs.length < 2) {
    return []
  }
  const startsMs = beatsMs.slice(0, -1)
  const endsMs = beatsMs.slice(1)
  const ibis = startsMs.map((startMs, index) => endsMs[index] - startMs)
  const rejections = [
    spansGap(startsMs, endsMs, sampleTimesMs),
    nearFlaggedSample(
      startsMs,
      endsMs,
      sampleTimesMs.filter((_, index) => moving[index]),
    ),
    nearFlaggedSample(
      startsMs,
      endsMs,
      sampleTimesMs.filter((_, index) => lowQuality[index]),
    ),
    endsMs.map((endMs) => endMs > stableUntilMs),
    ibis.map((ibi) => ibi < MIN_IBI_MS || ibi > MAX_IBI_MS),
    offLocalMedian(ibis),
  ]
  return startsMs.map((startMs, index) => {
    const rejected = rejections.findIndex((rejection) => rejection[index])
    return { startMs, endMs: endsMs[index], flag: rejected === -1 ? "ok" : REJECTION_ORDER[rejected] }
  })
}
