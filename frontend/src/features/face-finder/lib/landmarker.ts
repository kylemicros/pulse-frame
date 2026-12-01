import type { FaceLandmarker } from "@mediapipe/tasks-vision"
import wasmLoaderPath from "@mediapipe/tasks-vision/vision_wasm_internal.js?url"
import wasmBinaryPath from "@mediapipe/tasks-vision/vision_wasm_internal.wasm?url"
import modelAssetPath from "@/features/face-finder/assets/face_landmarker.task?url"

const ENGINE_SETTINGS = "Module"
const LOAD_TIMEOUT_MS = 30000

class LandmarkerTimeoutError extends Error {
  constructor() {
    super(`The face finder did not load within ${LOAD_TIMEOUT_MS} ms.`)
    this.name = "LandmarkerTimeoutError"
  }
}

let lastInLine: Promise<void> = Promise.resolve()

function silent(): void {}

async function createQuietly(): Promise<FaceLandmarker> {
  const vision = await import("@mediapipe/tasks-vision")
  const ownSettings = !Reflect.has(globalThis, ENGINE_SETTINGS)
  if (ownSettings) {
    Reflect.set(globalThis, ENGINE_SETTINGS, { print: silent, printErr: silent })
  }
  try {
    return await vision.FaceLandmarker.createFromOptions(
      { wasmLoaderPath, wasmBinaryPath },
      {
        baseOptions: { modelAssetPath },
        runningMode: "VIDEO",
        numFaces: 1,
      },
    )
  } finally {
    if (ownSettings) {
      Reflect.deleteProperty(globalThis, ENGINE_SETTINGS)
    }
  }
}

async function withinLoadTime(creating: Promise<FaceLandmarker>): Promise<FaceLandmarker> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const late = new Promise<never>((_resolve, reject) => {
    timer = globalThis.setTimeout(() => reject(new LandmarkerTimeoutError()), LOAD_TIMEOUT_MS)
  })
  try {
    return await Promise.race([creating, late])
  } finally {
    globalThis.clearTimeout(timer)
  }
}

async function closeWhenItArrives(creating: Promise<FaceLandmarker>): Promise<void> {
  try {
    const landmarker = await creating
    landmarker.close()
  } catch {
    return
  }
}

export async function openLandmarker(): Promise<FaceLandmarker> {
  const before = lastInLine
  let release = silent
  lastInLine = new Promise<void>((resolve) => {
    release = resolve
  })
  await before
  const creating = createQuietly()
  try {
    return await withinLoadTime(creating)
  } catch (error) {
    void closeWhenItArrives(creating)
    throw error
  } finally {
    release()
  }
}
