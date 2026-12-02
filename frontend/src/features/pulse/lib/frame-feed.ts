import { NO_PULSE } from "@/features/pulse/lib/cross"
import { LiveHrv } from "@/features/pulse/lib/live-hrv"
import { PULSE_MATHS_FAILED, PulseError, type PulseFailureCode } from "@/features/pulse/lib/pulse-errors"
import { PulseTracker } from "@/features/pulse/lib/pulse-tracker"
import { roundedTo } from "@/features/pulse/lib/stats"
import type {
  HrvSummary,
  NoReading,
  PulseFrame,
  PulseFrameResult,
  PulseReading,
  PulseUpdate,
  RegionMeans,
} from "@/features/pulse/types"
import { causeName } from "@/lib/errors"
import type { HrvMessage } from "@/lib/socket/messages"

export const READING_INTERVAL_MS = 1000

const READING_EVENT = "pulse-frame:pulse-reading"
const FAILED_EVENT = "pulse-frame:pulse-failed"
const HRV_READING_EVENT = "pulse-frame:hrv-reading"
const HRV_FAILED_EVENT = "pulse-frame:hrv-failed"
const BPM_PLACES = 1
const HRV_PLACES = 1

type Failure = { code: PulseFailureCode; cause: string }

type FailureDetail = { code: PulseFailureCode }

function neverOk(reading: PulseReading): PulseReading {
  return reading.state === "ok" ? NO_PULSE : reading
}

function sampleOf(frame: PulseFrame): RegionMeans | null {
  const { forehead, left_cheek: leftCheek, right_cheek: rightCheek } = frame.means
  if (forehead === null || leftCheek === null || rightCheek === null) {
    return null
  }
  return { forehead, left_cheek: leftCheek, right_cheek: rightCheek }
}

function failureOf(error: unknown): Failure {
  return { code: error instanceof PulseError ? error.code : PULSE_MATHS_FAILED.code, cause: causeName(error) }
}

function finite(value: number | null): number | null {
  return value !== null && Number.isFinite(value) ? value : null
}

function rounded(value: number | null, places: number): number | null {
  return value === null ? null : roundedTo(value, places)
}

function sendable(decision: NoReading | null): NoReading | null {
  if (decision === null) {
    return null
  }
  if (decision.why === "faint_pulse" && finite(decision.clearPercent) === null) {
    return null
  }
  return decision
}

export function hrvMessage(captureMs: number, summary: HrvSummary, noReading: NoReading | null): HrvMessage {
  const decision = sendable(noReading)
  const bpm = finite(summary.bpm)
  const low = finite(summary.bpmLow)
  const high = finite(summary.bpmHigh)
  const hasRange = bpm !== null && low !== null && high !== null
  return {
    type: "hrv",
    t: captureMs,
    rmssd_ms: rounded(finite(summary.rmssdMs), HRV_PLACES),
    sdnn_ms: rounded(finite(summary.sdnnMs), HRV_PLACES),
    minute_bpm: rounded(bpm, BPM_PLACES),
    minute_count: summary.count,
    bpm_low: rounded(hasRange ? low : null, BPM_PLACES),
    bpm_high: rounded(hasRange ? high : null, BPM_PLACES),
    no_reading: decision === null ? null : decision.code,
    why: decision === null ? null : decision.why,
    clear_percent: decision === null ? null : decision.clearPercent,
    basis: bpm === null ? null : summary.basis,
  }
}

export class FrameFeed {
  private readonly tracker = new PulseTracker()
  private readonly live = new LiveHrv()
  private latchedMotion = false
  private lastReadingMs: number | null = null
  private failure: Failure | null = null
  private hrvFailure: Failure | null = null

  frame(input: PulseFrame): PulseFrameResult {
    const sample = sampleOf(input)
    const moving = this.joinedMotion(input, sample)
    const due = this.due(input.captureMs)
    const result = this.pulseFrame(input, sample, moving, due)
    const hrvPublished = this.hrvFrame(input.captureMs, sample, moving, due)
    if (result.update !== null || hrvPublished) {
      this.lastReadingMs = input.captureMs
    }
    return result
  }

  private joinedMotion(input: PulseFrame, sample: RegionMeans | null): boolean {
    if (sample === null) {
      this.latchedMotion = this.latchedMotion || input.moving
      return input.moving
    }
    const moving = input.moving || this.latchedMotion
    this.latchedMotion = false
    return moving
  }

  private pulseFrame(input: PulseFrame, sample: RegionMeans | null, moving: boolean, due: boolean): PulseFrameResult {
    const failed = { state: NO_PULSE.state, moving: input.moving, update: null }
    if (this.failure !== null) {
      return failed
    }
    try {
      let reading: PulseReading
      if (sample === null) {
        this.tracker.tick(input.captureMs)
        reading = neverOk(this.tracker.reading())
      } else {
        this.tracker.add(input.captureMs, sample, moving)
        reading = this.tracker.reading()
      }
      return { state: reading.state, moving, update: due ? this.publish(input.captureMs, reading) : null }
    } catch (error) {
      this.failure = this.fail(error, FAILED_EVENT)
      return failed
    }
  }

  private hrvFrame(captureMs: number, sample: RegionMeans | null, moving: boolean, due: boolean): boolean {
    if (this.hrvFailure !== null) {
      return false
    }
    try {
      this.live.add(captureMs, sample, moving)
      if (!due) {
        return false
      }
      const message = hrvMessage(captureMs, this.live.summary(), this.live.noReading())
      globalThis.dispatchEvent(new CustomEvent(HRV_READING_EVENT, { detail: structuredClone(message) }))
      return true
    } catch (error) {
      this.hrvFailure = this.fail(error, HRV_FAILED_EVENT)
      return false
    }
  }

  private due(captureMs: number): boolean {
    return this.lastReadingMs === null || captureMs - this.lastReadingMs >= READING_INTERVAL_MS
  }

  private publish(captureMs: number, reading: PulseReading): PulseUpdate {
    const update: PulseUpdate = {
      captureMs,
      state: reading.state,
      bpm: reading.bpm,
      qualityDb: reading.qualityDb,
      waveform: this.tracker.waveform(),
    }
    globalThis.dispatchEvent(new CustomEvent(READING_EVENT, { detail: update }))
    return update
  }

  private fail(error: unknown, eventName: string): Failure {
    const failure = failureOf(error)
    const detail: FailureDetail = { code: failure.code }
    globalThis.dispatchEvent(new CustomEvent(eventName, { detail }))
    return failure
  }
}
