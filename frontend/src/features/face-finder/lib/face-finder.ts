import type { FaceLandmarker } from "@mediapipe/tasks-vision"
import { createFrameCanvas, FRAME_HEIGHT, FRAME_WIDTH } from "@/features/capture"
import { FACE_FINDER_FAILED, FACE_FINDER_LOAD_FAILED } from "@/features/face-finder/lib/face-finder-errors"
import { openLandmarker } from "@/features/face-finder/lib/landmarker"
import { MotionGate } from "@/features/face-finder/lib/motion-gate"
import {
  cornersBounds,
  pixelCorners,
  polygonMean,
  REGION_OUTLINES,
  regionOutline,
} from "@/features/face-finder/lib/skin-regions"
import type { Landmark, SkinRegions, SkinRegionsDetail } from "@/features/face-finder/types"
import { causeName, type AppError } from "@/lib/errors"
import { PATCH_NAMES, type Point } from "@/lib/socket/messages"

const SKIN_REGIONS_EVENT = "pulse-frame:skin-regions"
const FAILED_EVENT = "pulse-frame:face-finder-failed"

const NO_REGIONS: SkinRegions = { forehead: null, left_cheek: null, right_cheek: null }

type Failure = { code: AppError["code"]; cause: string }

type FailureDetail = { code: AppError["code"] }

export class FaceFinder {
  private readonly canvas: HTMLCanvasElement = createFrameCanvas()
  private readonly context = this.canvas.getContext("2d", { willReadFrequently: true })
  private landmarker: FaceLandmarker | null = null
  private closed = false
  private lastTimestampMs = Number.NEGATIVE_INFINITY
  private failure: Failure | null = null
  private readonly motion = new MotionGate()

  async open(): Promise<void> {
    if (this.context === null) {
      this.fail(FACE_FINDER_LOAD_FAILED, new Error("The face finder canvas gave no 2D context."))
      return
    }
    let landmarker: FaceLandmarker
    try {
      landmarker = await openLandmarker()
    } catch (error) {
      this.fail(FACE_FINDER_LOAD_FAILED, error)
      return
    }
    if (this.closed) {
      this.closeEngine(landmarker)
      return
    }
    this.landmarker = landmarker
  }

  frame(sentFrame: HTMLCanvasElement, frameMs: number): SkinRegionsDetail | null {
    const landmarker = this.landmarker
    const context = this.context
    if (landmarker === null || context === null || this.closed) {
      return null
    }
    const captureMs = Math.floor(frameMs)
    const timestampMs = Math.max(captureMs, this.lastTimestampMs + 1)
    this.lastTimestampMs = timestampMs
    let regions: SkinRegions
    let moving: boolean
    try {
      context.drawImage(sentFrame, 0, 0, FRAME_WIDTH, FRAME_HEIGHT)
      const [landmarks] = landmarker.detectForVideo(this.canvas, timestampMs).faceLandmarks
      regions = landmarks === undefined ? NO_REGIONS : regionsOf(context, landmarks)
      moving = landmarks === undefined ? false : this.motion.update(clipped(landmarks), FRAME_WIDTH, FRAME_HEIGHT, captureMs)
    } catch (error) {
      this.fail(FACE_FINDER_FAILED, error)
      return null
    }
    const detail: SkinRegionsDetail = { regions, captureMs, moving }
    globalThis.dispatchEvent(new CustomEvent(SKIN_REGIONS_EVENT, { detail: structuredClone(detail) }))
    return detail
  }

  close(): void {
    this.closed = true
    const landmarker = this.landmarker
    this.landmarker = null
    if (landmarker !== null) {
      this.closeEngine(landmarker)
    }
    this.canvas.width = 0
    this.canvas.height = 0
  }

  private closeEngine(landmarker: FaceLandmarker): void {
    try {
      landmarker.close()
    } catch (error) {
      this.record(FACE_FINDER_FAILED, error)
    }
  }

  private fail(error: AppError, cause: unknown): void {
    this.record(error, cause)
    this.close()
  }

  private record(error: AppError, cause: unknown): void {
    if (this.failure !== null) {
      return
    }
    this.failure = { code: error.code, cause: causeName(cause) }
    const detail: FailureDetail = { code: error.code }
    globalThis.dispatchEvent(new CustomEvent(FAILED_EVENT, { detail }))
  }
}

function clipped(landmarks: readonly Landmark[]): Landmark[] {
  return landmarks.map(({ x, y }) => ({ x: Math.min(Math.max(x, 0), 1), y: Math.min(Math.max(y, 0), 1) }))
}

function regionsOf(context: CanvasRenderingContext2D, landmarks: readonly Landmark[]): SkinRegions {
  const outlines = PATCH_NAMES.map((name) => regionOutline(landmarks, REGION_OUTLINES[name]))
  const corners = outlines.map((outline) => (outline === null ? [] : pixelCorners(outline, FRAME_WIDTH, FRAME_HEIGHT)))
  const bounds = cornersBounds(corners, FRAME_WIDTH, FRAME_HEIGHT)
  if (bounds === null) {
    return NO_REGIONS
  }
  const pixels = { ...bounds, data: context.getImageData(bounds.left, bounds.top, bounds.width, bounds.height).data }
  const regions: SkinRegions = { ...NO_REGIONS }
  PATCH_NAMES.forEach((name, index) => {
    const outline: Point[] | null = outlines[index]
    const mean = outline === null ? null : polygonMean(pixels, corners[index])
    regions[name] = outline === null || mean === null ? null : { mean, outline }
  })
  return regions
}
