import { NO_PULSE } from "@/features/pulse/lib/cross"
import { PULSE_MATHS_FAILED, PulseError, type PulseFailureCode } from "@/features/pulse/lib/pulse-errors"
import { PulseTracker } from "@/features/pulse/lib/pulse-tracker"
import type { PulseFrame, PulseFrameResult, PulseReading, PulseUpdate, RegionMeans } from "@/features/pulse/types"
import { causeName } from "@/lib/errors"

export const READING_INTERVAL_MS = 1000

const READING_EVENT = "pulse-frame:pulse-reading"
const FAILED_EVENT = "pulse-frame:pulse-failed"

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

export class FrameFeed {
  private readonly tracker = new PulseTracker()
  private latchedMotion = false
  private lastReadingMs: number | null = null
  private failure: Failure | null = null

  frame(input: PulseFrame): PulseFrameResult {
    if (this.failure !== null) {
      return { state: NO_PULSE.state, moving: input.moving, update: null }
    }
    try {
      return this.joined(input)
    } catch (error) {
      this.fail(error)
      return { state: NO_PULSE.state, moving: input.moving, update: null }
    }
  }

  private joined(input: PulseFrame): PulseFrameResult {
    const sample = sampleOf(input)
    let moving: boolean
    let reading: PulseReading
    if (sample === null) {
      this.latchedMotion = this.latchedMotion || input.moving
      this.tracker.tick(input.captureMs)
      moving = input.moving
      reading = neverOk(this.tracker.reading())
    } else {
      moving = input.moving || this.latchedMotion
      this.latchedMotion = false
      this.tracker.add(input.captureMs, sample, moving)
      reading = this.tracker.reading()
    }
    return { state: reading.state, moving, update: this.due(input.captureMs) ? this.publish(input.captureMs, reading) : null }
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
    this.lastReadingMs = captureMs
    globalThis.dispatchEvent(new CustomEvent(READING_EVENT, { detail: update }))
    return update
  }

  private fail(error: unknown): void {
    this.failure = failureOf(error)
    const detail: FailureDetail = { code: this.failure.code }
    globalThis.dispatchEvent(new CustomEvent(FAILED_EVENT, { detail }))
  }
}
