import {
  checkRegionColour,
  checkSampleRate,
  checkSpectrumWindow,
  checkStoredFilterRate,
  checkTimestamp,
  checkTrackerSampleRate,
  checkTrackerWindows,
} from "@/features/pulse/lib/checks"
import { crossFftSize, gatedReading, NO_PULSE, unitVariance } from "@/features/pulse/lib/cross"
import { BANDPASS_FS_HZ, bandpass, PASS_HIGH_HZ, PASS_LOW_HZ } from "@/features/pulse/lib/filters"
import { POS_WINDOW_S, posPulse } from "@/features/pulse/lib/pos"
import { resampleUniform } from "@/features/pulse/lib/resample"
import type { PulseReading, RegionMeans, WavePoint } from "@/features/pulse/types"
import { PATCH_NAMES } from "@/lib/socket/messages"

export const UPDATE_INTERVAL_MS = 1000
export const MAX_GAP_MS = 1000
export const MAX_INPUT_FPS = 120
export const MIN_WINDOW_S = 20

export type PulseTrackerOptions = { fsHz?: number; windowS?: number; minSeconds?: number }

const ACQUIRING: PulseReading = { state: "acquiring", bpm: null, qualityDb: null }
const MOTION_IN_WINDOW = NO_PULSE

type RegionPulses = { timesMs: number[]; pulses: number[][] }

export class PulseTracker {
  private readonly fsHz: number
  private readonly windowMs: number
  private readonly settleMs: number
  private readonly capacity: number
  private timesMs: number[] = []
  private colours: number[][] = []
  private startedMs: number | null = null
  private nextUpdateMs: number | null = null
  private lastMotionMs: number | null = null
  private current: PulseReading = ACQUIRING

  constructor({ fsHz = 30, windowS = 20, minSeconds = 20 }: PulseTrackerOptions = {}) {
    checkSampleRate(fsHz)
    checkTrackerSampleRate(fsHz, PASS_LOW_HZ, PASS_HIGH_HZ)
    checkTrackerWindows(windowS, minSeconds, MIN_WINDOW_S)
    checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
    checkSpectrumWindow(windowS, fsHz, crossFftSize(fsHz))
    this.fsHz = fsHz
    this.windowMs = windowS * 1000
    this.settleMs = minSeconds * 1000
    this.capacity = Math.ceil(windowS * MAX_INPUT_FPS) + 1
  }

  add(timestampMs: number, means: RegionMeans, moving = false): void {
    checkTimestamp(timestampMs)
    for (const name of PATCH_NAMES) {
      checkRegionColour(name, means[name])
    }
    const newestMs = this.timesMs.at(-1)
    if (newestMs !== undefined && timestampMs <= newestMs) {
      return
    }
    if (newestMs !== undefined && timestampMs - newestMs > MAX_GAP_MS) {
      this.restart()
    }
    this.timesMs.push(timestampMs)
    this.colours.push(PATCH_NAMES.flatMap((name) => [...means[name]]))
    if (this.timesMs.length > this.capacity) {
      this.timesMs.shift()
      this.colours.shift()
    }
    if (moving) {
      this.markMotion(timestampMs)
    }
    this.dropOlderThanWindow()
    if (this.startedMs === null || this.nextUpdateMs === null) {
      this.startedMs = timestampMs
      this.nextUpdateMs = timestampMs + UPDATE_INTERVAL_MS
    }
    if (timestampMs >= this.nextUpdateMs) {
      this.nextUpdateMs += UPDATE_INTERVAL_MS * Math.floor((timestampMs - this.nextUpdateMs) / UPDATE_INTERVAL_MS + 1)
      this.current = this.estimate(timestampMs - this.startedMs)
    }
  }

  tick(timestampMs: number): void {
    checkTimestamp(timestampMs)
    const newestMs = this.timesMs.at(-1)
    if (newestMs !== undefined && timestampMs - newestMs > MAX_GAP_MS) {
      this.restart()
    }
  }

  reading(): PulseReading {
    return this.current
  }

  waveform(): WavePoint[] {
    const processed = this.regionPulses()
    if (processed === null) {
      return []
    }
    const { timesMs, pulses } = processed
    const rows = unitVariance(pulses) ?? pulses
    return timesMs.map((timeMs, index) => {
      const total = rows.reduce((sum, row) => sum + row[index], 0)
      return [timeMs, total / rows.length]
    })
  }

  private markMotion(timestampMs: number): void {
    this.lastMotionMs = timestampMs
    if (this.current.state === "ok") {
      this.current = MOTION_IN_WINDOW
    }
  }

  private restart(): void {
    this.timesMs = []
    this.colours = []
    this.startedMs = null
    this.nextUpdateMs = null
    this.lastMotionMs = null
    this.current = ACQUIRING
  }

  private dropOlderThanWindow(): void {
    const oldestAllowedMs = (this.timesMs.at(-1) ?? Number.NaN) - this.windowMs
    let drop = 0
    while (this.timesMs[drop] < oldestAllowedMs) {
      drop += 1
    }
    if (drop > 0) {
      this.timesMs.splice(0, drop)
      this.colours.splice(0, drop)
    }
  }

  private spanMs(): number {
    const newestMs = this.timesMs.at(-1)
    return newestMs === undefined ? 0 : newestMs - this.timesMs[0]
  }

  private regionPulses(): RegionPulses | null {
    if (this.spanMs() < POS_WINDOW_S * 1000) {
      return null
    }
    const { gridMs, resampled } = resampleUniform(this.timesMs, this.colours, this.fsHz)
    const pulses = PATCH_NAMES.map((_, region) => {
      const rgb = resampled.map((row) => row.slice(region * 3, region * 3 + 3))
      return bandpass(posPulse(rgb, this.fsHz, POS_WINDOW_S), this.fsHz)
    })
    return { timesMs: gridMs, pulses }
  }

  private estimate(elapsedMs: number): PulseReading {
    if (elapsedMs < this.settleMs) {
      return ACQUIRING
    }
    if (this.motionInWindow()) {
      return MOTION_IN_WINDOW
    }
    const processed = this.regionPulses()
    if (processed === null) {
      return ACQUIRING
    }
    const pulses = unitVariance(processed.pulses)
    if (pulses === null) {
      return NO_PULSE
    }
    return gatedReading(pulses, this.fsHz)
  }

  private motionInWindow(): boolean {
    return this.lastMotionMs !== null && this.lastMotionMs >= this.timesMs[0]
  }
}
