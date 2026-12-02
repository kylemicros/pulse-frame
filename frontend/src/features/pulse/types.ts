import type { PatchName, ReadingState } from "@/lib/socket/messages"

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
