import type { NoReadingCode, NoReadingWhy, PatchName, ReadingBasis, ReadingState } from "@/lib/socket/messages"

export type IntervalFlag = "ok" | "motion" | "gap" | "low_quality" | "edge" | "out_of_range" | "off_median"

export type Interval = { readonly startMs: number; readonly endMs: number; readonly flag: IntervalFlag }

export type WindowCheck = { readonly tMs: number; readonly snrDb: number; readonly doubled: boolean }

export type HrvReading = {
  rmssdMs: number | null
  sdnnMs: number | null
  windowMs: number | null
  acceptedCount: number | null
}

export type EarlierIntervals = { readonly settled: number; readonly accepted: number }

export type HrvSummary = {
  bpm: number | null
  rmssdMs: number | null
  sdnnMs: number | null
  count: number
  acceptedPercent: number | null
  sdnnMinutes: number[]
  bpmLow: number | null
  bpmHigh: number | null
  basis: ReadingBasis
}

export type NoReading = { code: NoReadingCode; why: NoReadingWhy | null; clearPercent: number | null }

export type Rgb = readonly [number, number, number]

export type PulseReading = {
  state: ReadingState
  bpm: number | null
  qualityDb: number | null
}

export type WavePoint = [number, number]

export type RegionMeans = Record<PatchName, readonly number[]>

export type PulseFrame = {
  captureMs: number
  moving: boolean
  means: Record<PatchName, Rgb | null>
}

export type PulseUpdate = PulseReading & {
  captureMs: number
  waveform: WavePoint[]
}

export type PulseFrameResult = {
  state: ReadingState
  moving: boolean
  update: PulseUpdate | null
}
