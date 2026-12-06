export type TrackFrameToWorker =
  | { type: "start"; readable: ReadableStream<VideoFrame> }
  | { type: "next"; check: boolean }

export type TrackFrameFromWorker =
  | { type: "frame"; timestampUs: number; message: ArrayBuffer; light: ImageBitmap | null }
  | { type: "failed"; reason: string }

export type TrackFrame = { message: ArrayBuffer; captureMs: number; light: ImageBitmap | null }

export type TrackProcessorConstructor = new (init: { track: MediaStreamTrack }) => {
  readonly readable: ReadableStream<VideoFrame>
}
