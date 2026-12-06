export const FRAME_WIDTH = 640
export const FRAME_HEIGHT = 480
export const LIGHT_WIDTH = 160
export const LIGHT_HEIGHT = 120
export const JPEG_QUALITY = 0.95
const JPEG_CAP_BYTES = 200 * 1024
const FALLBACK_QUALITIES: readonly number[] = [0.9, 0.8, 0.7, 0.6, 0.5]
const HEADER_BYTES = 8

type Crop = { x: number; y: number; width: number; height: number }

export class FrameCaptureError extends Error {
  constructor(reason: string, options?: ErrorOptions) {
    super(reason, options)
    this.name = "FrameCaptureError"
  }
}

export function centreCrop(sourceWidth: number, sourceHeight: number): Crop {
  const target = FRAME_WIDTH / FRAME_HEIGHT
  if (sourceWidth / sourceHeight > target) {
    const width = sourceHeight * target
    return { x: (sourceWidth - width) / 2, y: 0, width, height: sourceHeight }
  }
  const height = sourceWidth / target
  return { x: 0, y: (sourceHeight - height) / 2, width: sourceWidth, height }
}

export function createFrameCanvas(): HTMLCanvasElement {
  const canvas = document.createElement("canvas")
  canvas.width = FRAME_WIDTH
  canvas.height = FRAME_HEIGHT
  return canvas
}

function toJpeg(canvas: HTMLCanvasElement | OffscreenCanvas, quality: number): Promise<Blob> {
  if ("convertToBlob" in canvas) {
    return canvas.convertToBlob({ type: "image/jpeg", quality })
  }
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob === null ? reject(new FrameCaptureError("The canvas returned no JPEG.")) : resolve(blob)),
      "image/jpeg",
      quality,
    ),
  )
}

async function jpegUnderCap(canvas: HTMLCanvasElement | OffscreenCanvas): Promise<Blob> {
  for (const quality of [JPEG_QUALITY, ...FALLBACK_QUALITIES]) {
    const blob = await toJpeg(canvas, quality)
    if (blob.size <= JPEG_CAP_BYTES) {
      return blob
    }
  }
  throw new FrameCaptureError("The JPEG stayed over the frame cap at every quality.")
}

function drawCentred(
  context: CanvasDrawImage | null,
  source: CanvasImageSource,
  sourceWidth: number,
  sourceHeight: number,
): void {
  if (context === null) {
    throw new FrameCaptureError("The canvas gave no 2D context.")
  }
  const crop = centreCrop(sourceWidth, sourceHeight)
  context.drawImage(source, crop.x, crop.y, crop.width, crop.height, 0, 0, FRAME_WIDTH, FRAME_HEIGHT)
}

async function encodeDrawn(canvas: HTMLCanvasElement | OffscreenCanvas, captureMs: number): Promise<ArrayBuffer> {
  const blob = await jpegUnderCap(canvas)
  const jpeg = new Uint8Array(await blob.arrayBuffer())
  const message = new Uint8Array(HEADER_BYTES + jpeg.byteLength)
  writeCaptureTime(message.buffer, captureMs)
  message.set(jpeg, HEADER_BYTES)
  return message.buffer
}

export function writeCaptureTime(message: ArrayBuffer, captureMs: number): void {
  new DataView(message).setFloat64(0, captureMs, true)
}

function captureError(error: unknown): FrameCaptureError {
  return error instanceof FrameCaptureError ? error : new FrameCaptureError("Encoding the frame threw.", { cause: error })
}

export async function encodeFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
  captureMs: number,
): Promise<ArrayBuffer | null> {
  if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || video.videoWidth === 0 || video.videoHeight === 0) {
    return null
  }
  try {
    drawCentred(canvas.getContext("2d"), video, video.videoWidth, video.videoHeight)
    return await encodeDrawn(canvas, captureMs)
  } catch (error) {
    throw captureError(error)
  }
}

export async function encodeTrackFrame(canvas: OffscreenCanvas, frame: VideoFrame): Promise<ArrayBuffer> {
  try {
    try {
      drawCentred(canvas.getContext("2d"), frame, frame.displayWidth, frame.displayHeight)
    } finally {
      frame.close()
    }
    return await encodeDrawn(canvas, 0)
  } catch (error) {
    throw captureError(error)
  }
}
