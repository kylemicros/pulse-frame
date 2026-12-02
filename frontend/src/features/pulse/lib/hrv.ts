import {
  ibiMs,
  isAccepted,
  labelIntervals,
  nearFlaggedSample,
  rateBand,
  rateGuidedBeats,
  REJECTION_ORDER,
  regionSnrsDb,
  regionWeights,
  SNR_FLOOR_DB,
  timingPulse,
} from "@/features/pulse/lib/beats"
import {
  checkRegionColour,
  checkRegionWeights,
  checkSampleRate,
  checkStoredFilterRate,
  checkTimestamp,
  checkTrackerSampleRate,
} from "@/features/pulse/lib/checks"
import {
  type CrossEstimate,
  estimateCrossRate,
  FULL_SUBHARMONIC_LIMIT,
  isUnambiguous,
  parabolicPeakHz,
  phaseLock,
  regionSpectra,
  unitVariance,
} from "@/features/pulse/lib/cross"
import { BANDPASS_FS_HZ, bandpass, PASS_HIGH_HZ, PASS_LOW_HZ } from "@/features/pulse/lib/filters"
import { POS_WINDOW_S, posPulse } from "@/features/pulse/lib/pos"
import { MAX_GAP_MS, MAX_INPUT_FPS, UPDATE_INTERVAL_MS } from "@/features/pulse/lib/pulse-tracker"
import { resampleUniform } from "@/features/pulse/lib/resample"
import { MAIN_LOBE_BINS, SEARCH_LOW_HZ } from "@/features/pulse/lib/spectrum"
import {
  floorDivide,
  mean,
  median,
  rowsMean,
  searchSorted,
  standardDeviation,
  sum,
  variance,
} from "@/features/pulse/lib/stats"
import { tableLimit } from "@/features/pulse/lib/student-t"
import type { HrvReading, Interval, IntervalFlag, RegionMeans, WindowCheck } from "@/features/pulse/types"
import { PATCH_NAMES } from "@/lib/socket/messages"

export const WINDOW_MS = 300_000
export const MIN_ACCEPTED_MS = 60_000
export const MAX_REJECTED_SHARE = 0.2
export const ANALYSIS_MS = 20_000
export const EDGE_MS = 3000
export const SAME_BEAT_MS = 150
export const STALE_MS = 10_000
export const BLOCK_MS = 25_000
export const MIN_BLOCK_RUNS = 8
export const MIN_ALTERNATION_MS = 5
export const ALTERNATION_ALPHA = 0.002
export const JITTER_DF_DIVISOR = 2.5
export const PAIRED_VARIANCE_SCALE = 64 / 70
export const MIN_SEGMENT_MS = 10_000
export const MIN_REGION_CORRELATION = 0.5
export const MIN_KEPT_REGIONS = 2
export const FALLBACK_LOW_HZ = 0.55
export const FALLBACK_HIGH_HZ = 3.5
export const HALF_RATE_SHARE = 0.2
export const PLAUSIBLE_PERIOD_SHARES = [0.6, 1.4] as const
export const READING_FLOOR_DB = 3
export const STALE_WEIGHTS_MS = 2 * ANALYSIS_MS
export const DOUBLED_LOCK_LIMIT = 0.4
export const LOCK_HARMONIC_HALF_WIDTH_HZ = 0.6
export const LOCK_HALF_RATE_HALF_WIDTH_HZ = 0.3
export const LOCK_SPAN_MS = 60_000
export const LOCK_BUFFER_MS = LOCK_SPAN_MS + UPDATE_INTERVAL_MS
export const REGION_COUNT = PATCH_NAMES.length

const NO_REGION_SNRS: readonly number[] = PATCH_NAMES.map(() => Number.NEGATIVE_INFINITY)
const OUTRANKED_BY_LOW_QUALITY: ReadonlySet<IntervalFlag> = new Set([
  "ok",
  ...REJECTION_ORDER.slice(REJECTION_ORDER.indexOf("low_quality") + 1),
])

export const NO_HRV: HrvReading = { rmssdMs: null, sdnnMs: null, windowMs: null, acceptedCount: null }

type Rows = readonly (readonly number[])[]

export type RegionPulses = { gridMs: number[]; regions: number[][] }

export type RateGuess = { rateHz: number; estimate: CrossEstimate | null; halfInSearch: boolean; doubled: boolean }

export type SegmentBeats = {
  firstMs: number
  lastMs: number
  beatsMs: number[]
  periodMs: number
  snrDb: number
  doubled: boolean
  unverified: boolean
  regionSnrsDb: readonly number[]
  heldBeatsMs: number[]
}

export type HrvTrackerOptions = { fsHz?: number }

export function readingDb(check: WindowCheck): number {
  return check.doubled ? Number.NEGATIVE_INFINITY : check.snrDb
}

export function isUnderFloor(check: WindowCheck): boolean {
  return !check.doubled && check.snrDb < SNR_FLOOR_DB
}

export function isMeasured(check: WindowCheck): boolean {
  return Number.isFinite(check.snrDb)
}

export function clearsReading(check: WindowCheck): boolean {
  return readingDb(check) >= READING_FLOOR_DB
}

export function clearsReadingFloor(checks: readonly WindowCheck[]): boolean {
  if (checks.length === 0) {
    return false
  }
  return median(checks.map(readingDb)) >= READING_FLOOR_DB
}

export function checksBetween(checks: readonly WindowCheck[], firstMs: number, lastMs: number): WindowCheck[] {
  return checks.filter((check) => firstMs <= check.tMs && check.tMs <= lastMs)
}

function newestEndMs(intervals: readonly Interval[]): number {
  return intervals.reduce((newest, interval) => Math.max(newest, interval.endMs), Number.NEGATIVE_INFINITY)
}

function oldestStartMs(intervals: readonly Interval[]): number {
  return intervals.reduce((oldest, interval) => Math.min(oldest, interval.startMs), Number.POSITIVE_INFINITY)
}

export function hrvReading(
  intervals: readonly Interval[],
  newestSampleMs: number | null = null,
  windowChecks: readonly WindowCheck[] | null = null,
): HrvReading {
  if (newestSampleMs !== null) {
    checkTimestamp(newestSampleMs)
  }
  if (intervals.length === 0) {
    return NO_HRV
  }
  const newestMs = newestSampleMs ?? newestEndMs(intervals)
  const window = newestWindow(intervals, newestMs)
  const accepted = window.filter(isAccepted).map(ibiMs)
  if (isStale(window, newestMs) || tooManyRejected(window, accepted.length)) {
    return NO_HRV
  }
  if (accepted.length < 2 || sum(accepted) < MIN_ACCEPTED_MS) {
    return NO_HRV
  }
  const successive = touchingRuns(window, 2).map(([first, second]) => second - first)
  if (successive.length === 0 || alternates(window)) {
    return NO_HRV
  }
  if (windowChecks !== null && !clearsReadingFloor(checksBetween(windowChecks, oldestStartMs(window), newestMs))) {
    return NO_HRV
  }
  return {
    rmssdMs: Math.sqrt(mean(successive.map((value) => value * value))),
    sdnnMs: standardDeviation(accepted, 1),
    windowMs: newestEndMs(window) - oldestStartMs(window),
    acceptedCount: accepted.length,
  }
}

export function newestWindow(intervals: readonly Interval[], newestMs: number): Interval[] {
  const oldestStart = newestMs - WINDOW_MS
  return intervals.filter((interval) => interval.startMs >= oldestStart)
}

function numberedRuns(window: readonly Interval[], length: number): [number, Interval[]][] {
  const runs: [number, Interval[]][] = []
  for (let start = 0; start + length <= window.length; start += 1) {
    const run = window.slice(start, start + length)
    const touching = run.every((interval, index) => index === 0 || run[index - 1].endMs === interval.startMs)
    if (run.every(isAccepted) && touching) {
      runs.push([start, run])
    }
  }
  return runs
}

function touchingRuns(window: readonly Interval[], length: number): number[][] {
  return numberedRuns(window, length).map(([, run]) => run.map(ibiMs))
}

export function alternates(window: readonly Interval[]): boolean {
  const newestMs = newestEndMs(window)
  const blocks = new Map<number, [number, Interval[]][]>()
  for (const numbered of numberedRuns(window, 3)) {
    const lastEndMs = numbered[1][2].endMs
    const block = floorDivide(newestMs - lastEndMs, BLOCK_MS)
    const runs = blocks.get(block) ?? []
    runs.push(numbered)
    blocks.set(block, runs)
  }
  return [...blocks.values()].some((runs) =>
    swingsBackAndForth(
      runs.map(([start]) => start),
      runs.map(([, run]) => run.map(ibiMs)),
    ),
  )
}

export function swingsBackAndForth(starts: readonly number[], ibisMs: Rows): boolean {
  if (starts.length < MIN_BLOCK_RUNS) {
    return false
  }
  const values = alternationValues(starts, ibisMs)
  const size = Math.abs(mean(values))
  return size >= MIN_ALTERNATION_MS && size >= significanceLimit(values.length) * alternationError(values)
}

export function alternationValues(starts: readonly number[], ibisMs: Rows): number[] {
  return starts.map((start, index) => {
    const [first, second, third] = ibisMs[index]
    const sign = start % 2 === 0 ? 1 : -1
    return (sign * (first - 2 * second + third)) / 4
  })
}

export function alternationError(values: readonly number[]): number {
  const paired = values.slice(0, -1).map((value, index) => value + values[index + 1])
  const spread = PAIRED_VARIANCE_SCALE * variance(paired, 1)
  return Math.sqrt(spread / values.length)
}

export function significanceLimit(runCount: number): number {
  return tableLimit(runCount)
}

export function tooManyRejected(window: readonly Interval[], acceptedCount: number): boolean {
  const settled = window.filter((interval) => interval.flag !== "edge").length
  return (settled - acceptedCount) / settled > MAX_REJECTED_SHARE
}

export function isStale(window: readonly Interval[], newestMs: number): boolean {
  const accepted = window.filter(isAccepted)
  return accepted.length === 0 || newestMs - newestEndMs(accepted) > STALE_MS
}

function blocked(segment: SegmentBeats): SegmentBeats {
  return { ...segment, beatsMs: [], doubled: true, unverified: false, heldBeatsMs: [] }
}

function released(segment: SegmentBeats): SegmentBeats {
  return {
    ...segment,
    beatsMs: segment.doubled ? segment.heldBeatsMs : segment.beatsMs,
    doubled: false,
    unverified: false,
    heldBeatsMs: [],
  }
}

function isOpen(segment: SegmentBeats): boolean {
  return segment.lastMs === Number.POSITIVE_INFINITY
}


export function lowQualityNear(intervals: readonly Interval[], sampleMs: number): Interval[] {
  if (intervals.length === 0) {
    return []
  }
  const near = nearFlaggedSample(
    intervals.map((interval) => interval.startMs),
    intervals.map((interval) => interval.endMs),
    [sampleMs],
  )
  return intervals.map((interval, index) =>
    near[index] && OUTRANKED_BY_LOW_QUALITY.has(interval.flag) ? { ...interval, flag: "low_quality" } : interval,
  )
}

export class HrvTracker {
  private readonly fsHz: number
  private readonly capacity: number
  private times: number[] = []
  private colours: number[][] = []
  private moving: boolean[] = []
  private low: boolean[] = []
  private beats: number[] = []
  private committed: Interval[] = []
  private pending: Interval[] = []
  private checks: WindowCheck[] = []
  private regionSnrs: [number, readonly number[]][] = []
  private nextUpdateMs: number | null = null

  constructor({ fsHz = 30 }: HrvTrackerOptions = {}) {
    checkSampleRate(fsHz)
    checkTrackerSampleRate(fsHz, PASS_LOW_HZ, PASS_HIGH_HZ)
    checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
    this.fsHz = fsHz
    this.capacity = Math.ceil((LOCK_BUFFER_MS / 1000) * MAX_INPUT_FPS) + 1
  }

  add(timestampMs: number, regions: RegionMeans, moving = false, lowQuality = false): void {
    checkTimestamp(timestampMs)
    for (const name of PATCH_NAMES) {
      checkRegionColour(name, regions[name])
    }
    const newestMs = this.times.at(-1)
    if (newestMs !== undefined && timestampMs <= newestMs) {
      return
    }
    this.times.push(timestampMs)
    this.colours.push(PATCH_NAMES.flatMap((name) => [...regions[name]]))
    this.moving.push(moving)
    this.low.push(lowQuality)
    if (this.times.length > this.capacity) {
      this.dropSamples(this.times.length - this.capacity)
    }
    this.dropOldSamples()
    if (this.nextUpdateMs === null) {
      this.nextUpdateMs = timestampMs + UPDATE_INTERVAL_MS
    } else if (timestampMs >= this.nextUpdateMs) {
      this.nextUpdateMs = timestampMs + UPDATE_INTERVAL_MS
      this.update()
    }
  }

  markNewestLowQuality(): void {
    if (this.low.length === 0) {
      return
    }
    this.low[this.low.length - 1] = true
    this.pending = lowQualityNear(this.pending, this.newestTimeMs())
  }

  intervals(): Interval[] {
    return [...this.committed, ...this.pending]
  }

  settledIntervals(): Interval[] {
    return [...this.committed]
  }

  windowChecks(): WindowCheck[] {
    return [...this.checks]
  }

  reading(): HrvReading {
    const newestMs = this.times.at(-1) ?? null
    return hrvReading(this.intervals(), newestMs, this.windowChecks())
  }

  regionWeights(): number[] {
    return regionWeights(this.earlierRegionSnrs())
  }

  private earlierRegionSnrs(): readonly number[] {
    if (this.times.length > 0 && this.regionSnrs.length > 0) {
      const [endedMs, snrs] = this.regionSnrs[0]
      const ageMs = this.times[this.analysisStart()] - endedMs
      if (ageMs > 0 && ageMs <= STALE_WEIGHTS_MS) {
        return snrs
      }
    }
    return NO_REGION_SNRS
  }

  private newestTimeMs(): number {
    return this.times.at(-1) ?? Number.NaN
  }

  private analysisStart(): number {
    return searchSorted(this.times, this.newestTimeMs() - ANALYSIS_MS, "left")
  }

  private dropSamples(count: number): void {
    this.times.splice(0, count)
    this.colours.splice(0, count)
    this.moving.splice(0, count)
    this.low.splice(0, count)
  }

  private dropOldSamples(): void {
    const newestMs = this.newestTimeMs()
    const oldestAllowedMs = newestMs - LOCK_BUFFER_MS
    let dropped = 0
    while (this.times[dropped] < oldestAllowedMs) {
      dropped += 1
    }
    if (dropped > 0) {
      this.dropSamples(dropped)
    }
    const analysisFirstMs = this.times[this.analysisStart()]
    while (this.beats.length > 0 && this.beats[0] < analysisFirstMs) {
      this.beats.shift()
    }
    const oldestKeptMs = newestMs - WINDOW_MS
    while (this.committed.length > 0 && this.committed[0].startMs < oldestKeptMs) {
      this.committed.shift()
    }
    while (this.checks.length > 0 && this.checks[0].tMs < oldestKeptMs) {
      this.checks.shift()
    }
    while (this.regionSnrs.length > 1 && this.regionSnrs[1][0] < analysisFirstMs) {
      this.regionSnrs.shift()
    }
  }

  private update(): void {
    const start = this.analysisStart()
    const times = this.times.slice(start)
    const colours = this.colours.slice(start)
    const known = [...this.beats]
    const segments = segmentBeats(times, colours, this.fsHz, this.regionWeights()).map((segment) => this.verified(segment))
    const newestMs = times.at(-1) ?? Number.NaN
    this.recordChecks(newestMs, segments)
    const lastKnownMs = known.at(-1)
    const found = segments
      .flatMap((segment) => segment.beatsMs)
      .filter((beatMs) => lastKnownMs === undefined || beatMs > lastKnownMs + SAME_BEAT_MS)
    const stableUntilMs = newestMs - EDGE_MS
    const labelled = labelIntervals([...known, ...found], {
      sampleTimesMs: times,
      moving: this.moving.slice(start),
      lowQuality: this.low.slice(start),
      stableUntilMs,
    })
    const fresh = flagImplausible(labelled.slice(Math.max(known.length - 1, 0)), segments)
    const settled = fresh.filter((interval) => interval.endMs <= stableUntilMs)
    this.commit(settled)
    this.pending = fresh.slice(settled.length)
  }

  private recordChecks(newestMs: number, segments: readonly SegmentBeats[]): void {
    for (const segment of segments) {
      if (isOpen(segment)) {
        this.checks.push({ tMs: newestMs, snrDb: segment.snrDb, doubled: segment.doubled })
        this.regionSnrs.push([newestMs, segment.regionSnrsDb])
      }
    }
  }

  private verified(segment: SegmentBeats): SegmentBeats {
    if (!segment.unverified) {
      return segment
    }
    if (isOpen(segment) && holdsTrueRate(this.times, this.colours, 1000 / segment.periodMs, this.fsHz)) {
      return released(segment)
    }
    return blocked(segment)
  }

  private commit(settled: readonly Interval[]): void {
    for (const interval of settled) {
      if (this.beats.at(-1) !== interval.startMs) {
        this.beats.push(interval.startMs)
      }
      this.beats.push(interval.endMs)
      this.committed.push(interval)
    }
  }
}

export function segmentBeats(
  times: readonly number[],
  colours: Rows,
  fsHz: number,
  weights: readonly number[] | null = null,
): SegmentBeats[] {
  let shares: readonly number[] = PATCH_NAMES.map(() => 1 / REGION_COUNT)
  if (weights !== null) {
    shares = weights
    checkRegionWeights(shares, REGION_COUNT)
  }
  const bounds: [number, number][] = []
  let first = 0
  for (let index = 1; index < times.length; index += 1) {
    if (times[index] - times[index - 1] > MAX_GAP_MS) {
      bounds.push([first, index])
      first = index
    }
  }
  bounds.push([first, times.length])
  const segments: SegmentBeats[] = []
  bounds.forEach(([from, stop], number) => {
    const span = times.slice(from, stop)
    const spanEndMs = span.at(-1) ?? Number.NaN
    if (spanEndMs - span[0] <= MIN_SEGMENT_MS) {
      return
    }
    const pulses = regionPulses(span, colours.slice(from, stop), fsHz)
    if (pulses === null) {
      return
    }
    const { gridMs, regions } = pulses
    const firstGuess = rateWithEstimate(regions, fsHz)
    const firstRateHz = firstGuess.rateHz
    const kept = agreeingMask(regions, firstRateHz, fsHz)
    const allKept = kept.every(Boolean)
    const agreeing = allKept ? regions : regions.filter((_, index) => kept[index])
    const guess = allKept ? firstGuess : rateWithEstimate(agreeing, fsHz)
    const rateHz = guess.rateHz
    const agreeingSnrsDb = regionSnrsDb(agreeing, rateHz, fsHz)
    const snrDb = agreeingSnrsDb.reduce((best, value) => Math.max(best, value), Number.NEGATIVE_INFINITY)
    const cleared = snrDb >= SNR_FLOOR_DB
    const doubled = cleared && guess.doubled
    let beats: number[] = []
    if (cleared) {
      beats = rateGuidedBeats(gridMs, timingPulse(agreeing, keptShares(shares, kept), rateHz, fsHz), rateHz, fsHz)
    }
    const closed = number < bounds.length - 1
    const firstMs = span[0] + EDGE_MS
    const lastMs = closed ? spanEndMs - EDGE_MS : Number.POSITIVE_INFINITY
    const inside = beats.filter((beatMs) => beatMs >= firstMs && beatMs <= lastMs)
    segments.push({
      firstMs,
      lastMs,
      beatsMs: doubled ? [] : inside,
      periodMs: 1000 / rateHz,
      snrDb,
      doubled,
      unverified: cleared && guess.halfInSearch,
      heldBeatsMs: doubled ? inside : [],
      regionSnrsDb: openRegionSnrsDb(closed, allKept && rateHz === firstRateHz ? agreeingSnrsDb : null, regions, firstRateHz, fsHz),
    })
  })
  return segments
}

function openRegionSnrsDb(
  closed: boolean,
  known: readonly number[] | null,
  regions: Rows,
  firstRateHz: number,
  fsHz: number,
): readonly number[] {
  if (closed) {
    return NO_REGION_SNRS
  }
  return known ?? regionSnrsDb(regions, firstRateHz, fsHz)
}

export function keptShares(shares: readonly number[], kept: readonly boolean[]): number[] {
  const chosen = shares.filter((_, index) => kept[index])
  const total = sum(chosen)
  if (total <= 0) {
    return chosen.map(() => 1 / chosen.length)
  }
  return chosen.map((share) => share / total)
}

export function agreeingRegions(regions: Rows, rateHz: number, fsHz = 30): number[][] {
  const kept = agreeingMask(regions, rateHz, fsHz)
  return regions.filter((_, index) => kept[index]).map((row) => [...row])
}

export function agreeingMask(regions: Rows, rateHz: number, fsHz = 30): boolean[] {
  const banded = regions.map((region) => rateBand(region, rateHz, fsHz))
  const agrees = banded.map((region, index) => {
    const combined = rowsMean(banded.filter((_, other) => other !== index))
    return correlation(region, combined) >= MIN_REGION_CORRELATION
  })
  if (agrees.filter(Boolean).length < MIN_KEPT_REGIONS) {
    return regions.map(() => true)
  }
  return agrees
}

function correlation(first: readonly number[], second: readonly number[]): number {
  const firstCentre = mean(first)
  const secondCentre = mean(second)
  let cross = 0
  let firstSquares = 0
  let secondSquares = 0
  for (let index = 0; index < first.length; index += 1) {
    const left = first[index] - firstCentre
    const right = second[index] - secondCentre
    cross += left * right
    firstSquares += left * left
    secondSquares += right * right
  }
  const scale = 1 / (first.length - 1)
  const value = (cross * scale) / Math.sqrt(firstSquares * scale) / Math.sqrt(secondSquares * scale)
  return Math.min(Math.max(value, -1), 1)
}

export function beatRateHz(regions: Rows, fsHz: number): number {
  return rateWithEstimate(regions, fsHz).rateHz
}

function rateGuess(rateHz: number, estimate: CrossEstimate | null): RateGuess {
  const halfInSearch = rateHz / 2 >= SEARCH_LOW_HZ
  return {
    rateHz,
    estimate,
    halfInSearch,
    doubled: halfInSearch && estimate !== null && !isUnambiguous(estimate, FULL_SUBHARMONIC_LIMIT),
  }
}

export function rateWithEstimate(regions: Rows, fsHz: number): RateGuess {
  const fallbackHz = spectralRateHz(rowsMean(regions), fsHz)
  const estimate = estimateCrossRate(regions, fsHz)
  if (estimate === null || (fallbackHz < SEARCH_LOW_HZ && estimate.flank)) {
    return rateGuess(fallbackHz, null)
  }
  return rateGuess(estimate.bpm / 60, estimate)
}

function bandPeak(power: Float64Array, band: readonly boolean[]): number {
  let best = -1
  for (let index = 0; index < power.length; index += 1) {
    if (band[index] && (best === -1 || power[index] > power[best])) {
      best = index
    }
  }
  return best
}

export function spectralRateHz(pulse: readonly number[], fsHz: number): number {
  const { freqsHz, spectra } = regionSpectra([pulse], fsHz)
  const [{ re, im }] = spectra
  const power = re.map((value, index) => Math.hypot(value, im[index]) ** 2)
  const band = Array.from(freqsHz, (freqHz) => freqHz >= FALLBACK_LOW_HZ && freqHz <= FALLBACK_HIGH_HZ)
  let peak = bandPeak(power, band)
  const halfWidthHz = (MAIN_LOBE_BINS * fsHz) / pulse.length
  const nearHalf = band.map((inBand, index) => inBand && Math.abs(freqsHz[index] - freqsHz[peak] / 2) <= halfWidthHz)
  let strongestNearHalf = Number.NEGATIVE_INFINITY
  nearHalf.forEach((near, index) => {
    if (near) {
      strongestNearHalf = Math.max(strongestNearHalf, power[index])
    }
  })
  if (nearHalf.some(Boolean) && strongestNearHalf >= HALF_RATE_SHARE * power[peak]) {
    peak = bandPeak(power, nearHalf)
  }
  return parabolicPeakHz(freqsHz, power, peak)
}

export function holdsTrueRate(times: readonly number[], colours: Rows, rateHz: number, fsHz: number): boolean {
  const newestMs = times.at(-1) ?? Number.NaN
  if (newestMs - times[0] < LOCK_SPAN_MS) {
    return false
  }
  const fromMs = newestMs - LOCK_SPAN_MS
  const first = times.findIndex((timeMs) => timeMs >= fromMs)
  const span = times.slice(first)
  const startsLate = span[0] - fromMs > MAX_GAP_MS
  if (startsLate || span.some((timeMs, index) => index > 0 && timeMs - span[index - 1] > MAX_GAP_MS)) {
    return false
  }
  const pulses = regionPulses(span, colours.slice(first), fsHz)
  if (pulses === null) {
    return false
  }
  const agreeing = agreeingRegions(pulses.regions, rateHz, fsHz)
  const lock = phaseLock(agreeing, fsHz, rateHz, {
    harmonicHalfWidthHz: LOCK_HARMONIC_HALF_WIDTH_HZ,
    halfRateHalfWidthHz: LOCK_HALF_RATE_HALF_WIDTH_HZ,
  })
  return lock < DOUBLED_LOCK_LIMIT
}

export function regionPulses(times: readonly number[], colours: Rows, fsHz: number): RegionPulses | null {
  const { gridMs, resampled } = resampleUniform(times, colours, fsHz)
  const pulses = PATCH_NAMES.map((_, region) =>
    bandpass(
      posPulse(
        resampled.map((row) => row.slice(region * 3, region * 3 + 3)),
        fsHz,
        POS_WINDOW_S,
      ),
      fsHz,
    ),
  )
  const regions = unitVariance(pulses)
  if (regions === null) {
    return null
  }
  return { gridMs, regions }
}

export function flagImplausible(intervals: readonly Interval[], segments: readonly SegmentBeats[]): Interval[] {
  return intervals.map((interval) =>
    isAccepted(interval) && !isPlausible(interval, segments) ? { ...interval, flag: "low_quality" } : interval,
  )
}

function isPlausible(interval: Interval, segments: readonly SegmentBeats[]): boolean {
  const [shortest, longest] = PLAUSIBLE_PERIOD_SHARES
  for (const segment of segments) {
    if (segment.firstMs <= interval.endMs && interval.endMs <= segment.lastMs) {
      const ibi = ibiMs(interval)
      return shortest * segment.periodMs <= ibi && ibi <= longest * segment.periodMs
    }
  }
  return true
}
