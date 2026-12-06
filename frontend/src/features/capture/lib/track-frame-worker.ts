import {
  encodeTrackFrame,
  FRAME_HEIGHT,
  FRAME_WIDTH,
  LIGHT_HEIGHT,
  LIGHT_WIDTH,
} from "@/features/capture/lib/encode-frame"
import type { TrackFrameFromWorker, TrackFrameToWorker } from "@/features/capture/types"

type ReadyFrame = { timestampUs: number; message: ArrayBuffer; light: ImageBitmap | null }

const canvas = new OffscreenCanvas(FRAME_WIDTH, FRAME_HEIGHT)
let stopped = false
let wanted = false
let checking = true
let ready: ReadyFrame | null = null
let newestUs = Number.NEGATIVE_INFINITY
let lastPostedUs = Number.NEGATIVE_INFINITY

function post(message: TrackFrameFromWorker, transfer: Transferable[] = []): void {
  globalThis.postMessage(message, { transfer })
}

function keepReady(frame: ReadyFrame | null): void {
  ready?.light?.close()
  ready = frame
}

function failed(reason: string): void {
  stopped = true
  keepReady(null)
  post({ type: "failed", reason })
}

function postReady(): void {
  const frame = ready
  if (!wanted || frame === null || frame.timestampUs <= lastPostedUs) {
    return
  }
  ready = null
  wanted = false
  lastPostedUs = frame.timestampUs
  let light = frame.light
  if (!checking && light !== null) {
    light.close()
    light = null
  }
  post(
    { type: "frame", timestampUs: frame.timestampUs, message: frame.message, light },
    light === null ? [frame.message] : [frame.message, light],
  )
}

async function encode(frame: VideoFrame): Promise<void> {
  const timestampUs = frame.timestamp
  if (timestampUs <= newestUs) {
    frame.close()
    return
  }
  newestUs = timestampUs
  const withLight = checking
  try {
    const message = await encodeTrackFrame(canvas, frame)
    const light = withLight
      ? await createImageBitmap(canvas, { resizeWidth: LIGHT_WIDTH, resizeHeight: LIGHT_HEIGHT })
      : null
    if (stopped) {
      light?.close()
      return
    }
    keepReady({ timestampUs, message, light })
    postReady()
  } catch (error) {
    failed(error instanceof Error ? error.message : "Encoding the frame threw.")
  }
}

async function readFrames(readable: ReadableStream<VideoFrame>): Promise<void> {
  const reader = readable.getReader()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) {
        return
      }
      if (stopped) {
        value.close()
        return
      }
      await encode(value)
    }
  } catch {
    failed("Reading frames from the camera track failed.")
  }
}

globalThis.addEventListener("message", (event: MessageEvent<TrackFrameToWorker>) => {
  const order = event.data
  if (order.type === "start") {
    void readFrames(order.readable)
    return
  }
  wanted = true
  checking = order.check
  postReady()
})
