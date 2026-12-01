import type { Landmark, Rgb } from "@/features/face-finder/types"
import type { PatchName, Point } from "@/lib/socket/messages"

type RegionPoint = number | readonly [number, number]

export type PixelWindow = {
  data: Uint8ClampedArray
  left: number
  top: number
  width: number
  height: number
}

export type PixelBounds = Omit<PixelWindow, "data">

const RGBA_BYTES = 4
const FIXED_ONE = 2 ** 16

const FOREHEAD: readonly RegionPoint[] = [
  104, 69, 108, 151, 337, 299, 333, 9, [151, 10], [108, 109], [337, 338], [69, 67], [299, 297],
]

const RIGHT_CHEEK: readonly RegionPoint[] = [
  116, 117, 118, 119, 100, 47, 126, 142, 36, 205, 187, 123, 50, 101, 147, 207, 206, 203, 213, 192, 214, 216, 212,
]

const LEFT_CHEEK: readonly RegionPoint[] = [
  345, 346, 347, 348, 329, 277, 355, 371, 266, 425, 411, 352, 280, 330, 376, 427, 426, 423, 433, 416, 434, 436, 432,
]

export const REGION_OUTLINES: Record<PatchName, readonly RegionPoint[]> = {
  forehead: FOREHEAD,
  left_cheek: LEFT_CHEEK,
  right_cheek: RIGHT_CHEEK,
}

function landmarkIndices(point: RegionPoint): readonly number[] {
  return typeof point === "number" ? [point] : point
}

function inFrame(mark: Landmark | undefined): mark is Landmark {
  return mark !== undefined && mark.x >= 0 && mark.x <= 1 && mark.y >= 0 && mark.y <= 1
}

function outlinePoint(landmarks: readonly Landmark[], point: RegionPoint): Point | null {
  const marks = landmarkIndices(point).map((index) => landmarks.at(index))
  if (!marks.every(inFrame)) {
    return null
  }
  const x = marks.reduce((sum, mark) => sum + mark.x, 0) / marks.length
  const y = marks.reduce((sum, mark) => sum + mark.y, 0) / marks.length
  return [x, y]
}

export function outlinePoints(landmarks: readonly Landmark[], outline: readonly RegionPoint[]): Point[] | null {
  const points: Point[] = []
  for (const point of outline) {
    const found = outlinePoint(landmarks, point)
    if (found === null) {
      return null
    }
    points.push(found)
  }
  return points
}

function turn(origin: Point, a: Point, b: Point): number {
  return (a[0] - origin[0]) * (b[1] - origin[1]) - (a[1] - origin[1]) * (b[0] - origin[0])
}

function halfHull(sorted: readonly Point[]): Point[] {
  const chain: Point[] = []
  for (const point of sorted) {
    let last = chain.length - 1
    while (last >= 1 && turn(chain[last - 1], chain[last], point) <= 0) {
      chain.pop()
      last -= 1
    }
    chain.push(point)
  }
  chain.pop()
  return chain
}

export function polygonArea(polygon: readonly Point[]): number {
  let twice = 0
  polygon.forEach((point, index) => {
    const next = polygon[(index + 1) % polygon.length]
    twice += point[0] * next[1] - next[0] * point[1]
  })
  return Math.abs(twice) / 2
}

export function convexHull(points: readonly Point[]): Point[] | null {
  const sorted = points.toSorted((a, b) => a[0] - b[0] || a[1] - b[1])
  const hull = [...halfHull(sorted), ...halfHull(sorted.toReversed())]
  return hull.length >= 3 && polygonArea(hull) > 0 ? hull : null
}

export function regionOutline(landmarks: readonly Landmark[], outline: readonly RegionPoint[]): Point[] | null {
  const points = outlinePoints(landmarks, outline)
  return points === null ? null : convexHull(points)
}

function roundHalfToEven(value: number): number {
  const floor = Math.floor(value)
  const rest = value - floor
  if (rest !== 0.5) {
    return Math.round(value)
  }
  return floor % 2 === 0 ? floor : floor + 1
}

export function pixelCorners(outline: readonly Point[], width: number, height: number): Point[] {
  return outline.map(([x, y]) => [roundHalfToEven(x * width), roundHalfToEven(y * height)])
}

export function cornersBounds(polygons: readonly (readonly Point[])[], width: number, height: number): PixelBounds | null {
  const corners = polygons.flat()
  if (corners.length === 0) {
    return null
  }
  const left = Math.max(0, Math.min(...corners.map(([x]) => x)))
  const top = Math.max(0, Math.min(...corners.map(([, y]) => y)))
  const right = Math.min(width - 1, Math.max(...corners.map(([x]) => x)))
  const bottom = Math.min(height - 1, Math.max(...corners.map(([, y]) => y)))
  if (right < left || bottom < top) {
    return null
  }
  return { left, top, width: right - left + 1, height: bottom - top + 1 }
}

type PolygonMask = PixelBounds & { on: Uint8Array }

type FillEdge = { top: number; bottom: number; x: number; step: number }

function emptyMask(corners: readonly Point[]): PolygonMask {
  const left = Math.min(...corners.map(([x]) => x))
  const top = Math.min(...corners.map(([, y]) => y))
  const width = Math.max(...corners.map(([x]) => x)) - left + 1
  const height = Math.max(...corners.map(([, y]) => y)) - top + 1
  return { left, top, width, height, on: new Uint8Array(width * height) }
}

function markPixel(mask: PolygonMask, x: number, y: number): void {
  mask.on[(y - mask.top) * mask.width + (x - mask.left)] = 1
}

function markLine(mask: PolygonMask, a: Point, b: Point): void {
  const [start, end] = a[0] <= b[0] ? [a, b] : [b, a]
  const across = end[0] - start[0]
  const down = Math.abs(end[1] - start[1])
  const ySign = end[1] < start[1] ? -1 : 1
  const yMajor = down > across
  const major = yMajor ? down : across
  const minor = yMajor ? across : down
  let error = major - 2 * minor
  let [x, y] = start
  for (let step = 0; step <= major; step += 1) {
    markPixel(mask, x, y)
    const minorStep = error < 0
    error += -2 * minor + (minorStep ? 2 * major : 0)
    x += yMajor ? (minorStep ? 1 : 0) : 1
    y += yMajor ? ySign : minorStep ? ySign : 0
  }
}

function fillEdges(corners: readonly Point[]): FillEdge[] {
  const edges: FillEdge[] = []
  corners.forEach((b, index) => {
    const a = corners[(index + corners.length - 1) % corners.length]
    if (a[1] === b[1]) {
      return
    }
    const [upper, lower] = a[1] < b[1] ? [a, b] : [b, a]
    const step = Math.trunc(((b[0] - a[0]) * FIXED_ONE) / (b[1] - a[1]))
    edges.push({ top: upper[1], bottom: lower[1], x: upper[0] * FIXED_ONE, step })
  })
  return edges
}

function markInterior(mask: PolygonMask, corners: readonly Point[]): void {
  const edges = fillEdges(corners)
  for (let row = mask.top; row < mask.top + mask.height; row += 1) {
    const xs = edges
      .filter((edge) => edge.top <= row && row < edge.bottom)
      .map((edge) => edge.x + (row - edge.top) * edge.step)
      .toSorted((p, q) => p - q)
    for (let pair = 0; pair + 1 < xs.length; pair += 2) {
      const from = Math.floor((xs[pair] + FIXED_ONE - 1) / FIXED_ONE)
      const to = Math.floor(xs[pair + 1] / FIXED_ONE)
      for (let column = from; column <= to; column += 1) {
        markPixel(mask, column, row)
      }
    }
  }
}

function polygonMask(corners: readonly Point[]): PolygonMask {
  const mask = emptyMask(corners)
  corners.forEach((b, index) => markLine(mask, corners[(index + corners.length - 1) % corners.length], b))
  markInterior(mask, corners)
  return mask
}

function insideWindow(pixels: PixelBounds, x: number, y: number): boolean {
  return x >= pixels.left && x < pixels.left + pixels.width && y >= pixels.top && y < pixels.top + pixels.height
}

export function polygonMean(pixels: PixelWindow, corners: readonly Point[]): Rgb | null {
  const mask = polygonMask(corners)
  const sums = [0, 0, 0]
  let count = 0
  mask.on.forEach((on, index) => {
    const x = mask.left + (index % mask.width)
    const y = mask.top + Math.floor(index / mask.width)
    if (on === 0 || !insideWindow(pixels, x, y)) {
      return
    }
    const at = ((y - pixels.top) * pixels.width + (x - pixels.left)) * RGBA_BYTES
    sums[0] += pixels.data[at]
    sums[1] += pixels.data[at + 1]
    sums[2] += pixels.data[at + 2]
    count += 1
  })
  return count === 0 ? null : [sums[0] / count, sums[1] / count, sums[2] / count]
}
