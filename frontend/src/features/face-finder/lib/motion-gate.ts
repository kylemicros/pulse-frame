import type { Landmark } from "@/features/face-finder/types"

export const MOVING_SHARE_OF_FACE_WIDTH = 0.01
export const REFERENCE_FRAME_MS = 1000 / 30

type PixelFace = { xs: Float64Array; ys: Float64Array; width: number; height: number; timestampMs: number }

export class MotionGate {
  private previous: PixelFace | null = null
  private latestShare = 0

  get share(): number {
    return this.latestShare
  }

  update(landmarks: readonly Landmark[], width: number, height: number, timestampMs: number): boolean {
    const current: PixelFace = {
      xs: Float64Array.from(landmarks, (mark) => mark.x * width),
      ys: Float64Array.from(landmarks, (mark) => mark.y * height),
      width,
      height,
      timestampMs,
    }
    const previous = this.previous
    this.previous = current
    this.latestShare = motionShare(previous, current)
    return this.latestShare > MOVING_SHARE_OF_FACE_WIDTH
  }
}

function comparable(previous: PixelFace, current: PixelFace): boolean {
  return (
    previous.xs.length === current.xs.length &&
    previous.width === current.width &&
    previous.height === current.height &&
    current.timestampMs > previous.timestampMs
  )
}

function motionShare(previous: PixelFace | null, current: PixelFace): number {
  if (previous === null || !comparable(previous, current)) {
    return 0
  }
  const widthPx = Math.max(...current.xs) - Math.min(...current.xs)
  if (widthPx <= 0) {
    return 0
  }
  const steps = current.xs.map((x, index) => Math.hypot(x - previous.xs[index], current.ys[index] - previous.ys[index]))
  return (median(steps) / widthPx) * intervalScale(current.timestampMs - previous.timestampMs)
}

function intervalScale(intervalMs: number): number {
  return intervalMs <= REFERENCE_FRAME_MS ? 1 : REFERENCE_FRAME_MS / intervalMs
}

function median(values: Float64Array): number {
  const sorted = values.toSorted()
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2
}
