import { ibiMs, isAccepted } from "@/features/pulse/lib/beats"
import { bpmRange, minuteBpm } from "@/features/pulse/lib/bpm-range"
import {
  alternates,
  checksBetween,
  clearsReading,
  clearsReadingFloor,
  hrvReading,
  isMeasured,
  isStale,
  isUnderFloor,
  newestWindow,
  READING_FLOOR_DB,
  readingDb,
  tooManyRejected,
} from "@/features/pulse/lib/hrv"
import { floorDivide, mean, pythonSum, roundHalfEven, standardDeviation, sum } from "@/features/pulse/lib/stats"
import type { EarlierIntervals, HrvSummary, Interval, NoReading, WindowCheck } from "@/features/pulse/types"

export const SAMPLE_HOLE_MS = 100
export const SUMMARY_SPAN_MS = 60_000
export const SUMMARY_MIN_ACCEPTED_MS = 45_000
export const MIN_MINUTE_INTERVALS = 2
export const WEAK_WINDOW_SHARE = 0.5

export const NO_EARLIER: EarlierIntervals = { settled: 0, accepted: 0 }

export const NO_SUMMARY: HrvSummary = {
  bpm: null,
  rmssdMs: null,
  sdnnMs: null,
  count: 0,
  acceptedPercent: null,
  sdnnMinutes: [],
  bpmLow: null,
  bpmHigh: null,
  basis: "beats",
}

const TOO_WEAK: NoReading = { code: "SIGNAL_TOO_WEAK", why: null, clearPercent: null }

const FACE_LEFT_VIEW: NoReading = { code: "READING_FLOOR_NOT_CLEARED", why: "face_left_view", clearPercent: null }

export function countedIntervals(intervals: readonly Interval[], countedMs: number): Interval[] {
  return intervals.filter((interval) => interval.startMs >= countedMs)
}

export function countedChecks(checks: readonly WindowCheck[], countedMs: number): WindowCheck[] {
  return checks.filter((check) => check.tMs >= countedMs)
}

export function newestSpan(intervals: readonly Interval[], newestMs: number): Interval[] {
  const oldestMs = newestMs - SUMMARY_SPAN_MS
  return intervals.filter((interval) => {
    const endMs = roundHalfEven(interval.endMs)
    return oldestMs <= endMs && endMs <= newestMs
  })
}

export function summarise(
  intervals: readonly Interval[],
  newestMs: number,
  windowChecks: readonly WindowCheck[],
  earlier: EarlierIntervals = NO_EARLIER,
): HrvSummary {
  const span = newestSpan(intervals, newestMs)
  const accepted = span.filter(isAccepted).map(ibiMs)
  const share = acceptedPercent(intervals, earlier)
  const bpm =
    sum(accepted) >= SUMMARY_MIN_ACCEPTED_MS && passesGates(span, accepted.length, newestMs) ? minuteBpm(accepted) : null
  if (bpm === null) {
    return { ...NO_SUMMARY, count: accepted.length, acceptedPercent: share }
  }
  const reading = hrvReading(intervals, newestMs, windowChecks)
  const sdnns = reading.sdnnMs === null ? new Map<number, number>() : minuteSdnns(intervals, newestMs)
  const spread = bpmRange(accepted)
  return {
    bpm,
    rmssdMs: reading.rmssdMs,
    sdnnMs: sdnns.size === 0 ? null : mean([...sdnns.values()]),
    count: accepted.length,
    acceptedPercent: share,
    sdnnMinutes: [...sdnns.keys()].toSorted((left, right) => left - right),
    bpmLow: spread === null ? null : spread.low,
    bpmHigh: spread === null ? null : spread.high,
    basis: "beats",
  }
}

export function minuteSdnns(intervals: readonly Interval[], newestMs: number): Map<number, number> {
  const minutes = new Map<number, number[]>()
  for (const interval of newestWindow(intervals, newestMs)) {
    if (isAccepted(interval)) {
      const minute = floorDivide(newestMs - interval.endMs, SUMMARY_SPAN_MS)
      const ibis = minutes.get(minute) ?? []
      ibis.push(ibiMs(interval))
      minutes.set(minute, ibis)
    }
  }
  const sdnns = new Map<number, number>()
  for (const [minute, ibis] of minutes) {
    if (ibis.length >= MIN_MINUTE_INTERVALS && pythonSum(ibis) >= SUMMARY_MIN_ACCEPTED_MS) {
      sdnns.set(minute, standardDeviation(ibis, 1))
    }
  }
  return sdnns
}

function passesGates(span: readonly Interval[], acceptedCount: number, newestMs: number): boolean {
  return !(alternates(span) || tooManyRejected(span, acceptedCount) || isStale(span, newestMs))
}

export function tally(intervals: readonly Interval[]): EarlierIntervals {
  return {
    settled: intervals.filter((interval) => interval.flag !== "edge").length,
    accepted: intervals.filter(isAccepted).length,
  }
}

export function added(first: EarlierIntervals, second: EarlierIntervals): EarlierIntervals {
  return { settled: first.settled + second.settled, accepted: first.accepted + second.accepted }
}

export function acceptedPercent(intervals: readonly Interval[], earlier: EarlierIntervals = NO_EARLIER): number | null {
  const total = added(earlier, tally(intervals))
  if (total.settled === 0) {
    return null
  }
  return (100 * total.accepted) / total.settled
}

function newestMinuteChecks(checks: readonly WindowCheck[], newestMs: number): WindowCheck[] {
  return checksBetween(checks, newestMs - SUMMARY_SPAN_MS, newestMs)
}

function isTooWeak(checks: readonly WindowCheck[]): boolean {
  const under = checks.filter((check) => isMeasured(check) && isUnderFloor(check)).length
  return checks.length > 0 && under > WEAK_WINDOW_SHARE * checks.length
}

function isUnmeasured(check: WindowCheck): boolean {
  return Number.isNaN(check.snrDb) || check.snrDb === Number.NEGATIVE_INFINITY
}

function faceLeftView(checks: readonly WindowCheck[]): boolean {
  const unmeasured = checks.filter(isUnmeasured).length
  const under = checks.filter((check) => isMeasured(check) && readingDb(check) < READING_FLOOR_DB).length
  return unmeasured > under
}

function clearPercent(checks: readonly WindowCheck[]): number {
  return (100 * checks.filter(clearsReading).length) / checks.length
}

function floorDecision(result: HrvSummary, checks: readonly WindowCheck[], hadReading: boolean): NoReading | null {
  if (hadReading || result.rmssdMs !== null || checks.length === 0 || clearsReadingFloor(checks)) {
    return null
  }
  if (faceLeftView(checks)) {
    return FACE_LEFT_VIEW
  }
  return { code: "READING_FLOOR_NOT_CLEARED", why: "faint_pulse", clearPercent: clearPercent(checks) }
}

export function decideNoReading(
  result: HrvSummary,
  checks: readonly WindowCheck[],
  newestMs: number,
  hadReading: boolean,
): NoReading | null {
  if (result.bpm !== null) {
    return null
  }
  if (result.count === 0 && isTooWeak(newestMinuteChecks(checks, newestMs))) {
    return TOO_WEAK
  }
  return floorDecision(result, checks, hadReading)
}
