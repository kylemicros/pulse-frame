import { checkTimestamp } from "@/features/pulse/lib/checks"
import { HrvTracker, hrvReading, WINDOW_MS } from "@/features/pulse/lib/hrv"
import { UPDATE_INTERVAL_MS } from "@/features/pulse/lib/pulse-tracker"
import {
  added,
  countedChecks,
  countedIntervals,
  decideNoReading,
  NO_EARLIER,
  NO_SUMMARY,
  SAMPLE_HOLE_MS,
  summarise,
  tally,
} from "@/features/pulse/lib/summary"
import type { EarlierIntervals, HrvSummary, Interval, NoReading, RegionMeans, WindowCheck } from "@/features/pulse/types"

export const COUNTED_AFTER_MS = 60_000

export class LiveHrv {
  private readonly tracker = new HrvTracker()
  private firstMs: number | null = null
  private newestMs: number | null = null
  private lastSampleMs: number | null = null
  private nextUpdateMs: number | null = null
  private kept: Interval[] = []
  private keptUntilMs = Number.NEGATIVE_INFINITY
  private earlier: EarlierIntervals = NO_EARLIER
  private reading = false
  private cached: HrvSummary | null = null

  get countedFromMs(): number | null {
    return this.firstMs === null ? null : this.firstMs + COUNTED_AFTER_MS
  }

  get hadReading(): boolean {
    return this.reading
  }

  add(timestampMs: number, regions: RegionMeans | null, moving = false): void {
    checkTimestamp(timestampMs)
    if (this.newestMs !== null && timestampMs <= this.newestMs) {
      return
    }
    this.firstMs ??= timestampMs
    this.newestMs = timestampMs
    this.cached = null
    if (regions !== null) {
      this.addSample(timestampMs, regions, moving)
    }
    this.dropOlderThanWindow(timestampMs)
  }

  summary(): HrvSummary {
    this.cached ??= this.summarised()
    return this.cached
  }

  intervals(): Interval[] {
    const unkept = this.tracker.intervals().filter((interval) => interval.startMs > this.keptUntilMs)
    return [...this.kept, ...unkept]
  }

  windowChecks(): WindowCheck[] {
    return this.tracker.windowChecks()
  }

  noReading(): NoReading | null {
    if (this.newestMs === null) {
      return null
    }
    return decideNoReading(this.summary(), this.countedChecks(), this.newestMs, this.reading)
  }

  private addSample(timestampMs: number, regions: RegionMeans, moving: boolean): void {
    const afterHole = this.lastSampleMs !== null && timestampMs - this.lastSampleMs > SAMPLE_HOLE_MS
    if (afterHole) {
      this.tracker.markNewestLowQuality()
    }
    this.tracker.add(timestampMs, regions, moving, afterHole)
    this.lastSampleMs = timestampMs
    if (this.nextUpdateMs === null) {
      this.nextUpdateMs = timestampMs + UPDATE_INTERVAL_MS
    } else if (timestampMs >= this.nextUpdateMs) {
      this.nextUpdateMs = timestampMs + UPDATE_INTERVAL_MS
      this.keepSettled()
      this.noteReading(timestampMs)
    }
  }

  private keepSettled(): void {
    const fresh = this.tracker.settledIntervals().filter((interval) => interval.startMs > this.keptUntilMs)
    const last = fresh.at(-1)
    if (last !== undefined) {
      this.kept.push(...fresh)
      this.keptUntilMs = last.startMs
    }
  }

  private noteReading(timestampMs: number): void {
    const countedMs = this.countedFromMs
    if (this.reading || countedMs === null || timestampMs < countedMs) {
      return
    }
    const reading = hrvReading(
      countedIntervals(this.tracker.intervals(), countedMs),
      timestampMs,
      this.tracker.windowChecks(),
    )
    this.reading = reading.rmssdMs !== null && reading.sdnnMs !== null
  }

  private dropOlderThanWindow(newestMs: number): void {
    const oldestMs = newestMs - WINDOW_MS
    let dropped = 0
    while (dropped < this.kept.length && this.kept[dropped].endMs < oldestMs) {
      dropped += 1
    }
    if (dropped === 0) {
      return
    }
    const gone = this.kept.splice(0, dropped)
    const countedMs = this.countedFromMs
    if (countedMs !== null) {
      this.earlier = added(this.earlier, tally(countedIntervals(gone, countedMs)))
    }
  }

  private countedChecks(): WindowCheck[] {
    const countedMs = this.countedFromMs
    return countedMs === null ? [] : countedChecks(this.tracker.windowChecks(), countedMs)
  }

  private summarised(): HrvSummary {
    const countedMs = this.countedFromMs
    if (this.newestMs === null || countedMs === null) {
      return NO_SUMMARY
    }
    return summarise(countedIntervals(this.intervals(), countedMs), this.newestMs, this.countedChecks(), this.earlier)
  }
}
