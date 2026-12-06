import { FrameCaptureError, writeCaptureTime } from "@/features/capture/lib/encode-frame"
import type {
  TrackFrame,
  TrackFrameFromWorker,
  TrackFrameToWorker,
  TrackProcessorConstructor,
} from "@/features/capture/types"

export type TrackFrameHandlers = {
  onFrame: (frame: TrackFrame) => void
  onFailed: (error: FrameCaptureError) => void
}

function trackProcessor(): TrackProcessorConstructor | null {
  const value: unknown = Reflect.get(globalThis, "MediaStreamTrackProcessor")
  return typeof value === "function" ? (value as TrackProcessorConstructor) : null
}

async function cancelReading(readable: ReadableStream<VideoFrame>): Promise<void> {
  try {
    await readable.cancel()
  } catch {
    return
  }
}

export class TrackFrameReader {
  private readonly track: MediaStreamTrack
  private readonly handlers: TrackFrameHandlers
  private worker: Worker | null = null
  private offsetMs: number | null = null

  static supported(): boolean {
    return trackProcessor() !== null
  }

  constructor(track: MediaStreamTrack, handlers: TrackFrameHandlers) {
    this.track = track
    this.handlers = handlers
  }

  start(): void {
    const Processor = trackProcessor()
    if (Processor === null) {
      throw new FrameCaptureError("This browser cannot read frames from the camera track.")
    }
    let worker: Worker
    try {
      worker = new Worker(new URL("@/features/capture/lib/track-frame-worker.ts", import.meta.url), { type: "module" })
    } catch (error) {
      throw new FrameCaptureError("The frame worker could not start.", { cause: error })
    }
    let readable: ReadableStream<VideoFrame>
    try {
      readable = new Processor({ track: this.track }).readable
    } catch (error) {
      worker.terminate()
      throw new FrameCaptureError("The camera track could not be read.", { cause: error })
    }
    this.worker = worker
    worker.addEventListener("message", (event: MessageEvent<TrackFrameFromWorker>) => this.received(event.data))
    worker.addEventListener("error", () => this.fail("The frame worker stopped with an error."))
    worker.addEventListener("messageerror", () => this.fail("The frame worker sent a message the page could not read."))
    try {
      this.post({ type: "start", readable }, [readable])
    } catch (error) {
      worker.terminate()
      this.worker = null
      void cancelReading(readable)
      throw new FrameCaptureError("The camera track could not be handed to the frame worker.", { cause: error })
    }
  }

  next(check: boolean): void {
    this.post({ type: "next", check })
  }

  stop(): void {
    if (this.worker === null) {
      return
    }
    this.worker.terminate()
    this.worker = null
  }

  private post(order: TrackFrameToWorker, transfer: Transferable[] = []): void {
    this.worker?.postMessage(order, transfer)
  }

  private fail(reason: string): void {
    if (this.worker === null) {
      return
    }
    this.worker.terminate()
    this.worker = null
    this.handlers.onFailed(new FrameCaptureError(reason))
  }

  private received(result: TrackFrameFromWorker): void {
    if (result.type === "failed") {
      this.fail(result.reason)
      return
    }
    if (this.worker === null) {
      result.light?.close()
      return
    }
    const frameMs = result.timestampUs / 1000
    const offsetMs = performance.now() - frameMs
    this.offsetMs = this.offsetMs === null ? offsetMs : Math.min(this.offsetMs, offsetMs)
    const captureMs = frameMs + this.offsetMs
    writeCaptureTime(result.message, captureMs)
    this.handlers.onFrame({ message: result.message, captureMs, light: result.light })
  }
}
