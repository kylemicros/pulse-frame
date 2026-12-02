import { PulseError } from "@/features/pulse/lib/pulse-errors"
import { argsort } from "@/features/pulse/lib/stats"

export type Complex = readonly [number, number]

export type FilterKind = "bandpass" | "highpass"

export type Zpk = { zeros: Complex[]; poles: Complex[]; gain: number }

const BILINEAR_FS = 2
const REAL_TOLERANCE = 100 * Number.EPSILON

function plus(left: Complex, right: Complex): Complex {
  return [left[0] + right[0], left[1] + right[1]]
}

function minus(left: Complex, right: Complex): Complex {
  return [left[0] - right[0], left[1] - right[1]]
}

export function times(left: Complex, right: Complex): Complex {
  return [left[0] * right[0] - left[1] * right[1], left[0] * right[1] + left[1] * right[0]]
}

export function over(top: Complex, bottom: Complex): Complex {
  const [topRe, topIm] = top
  const [bottomRe, bottomIm] = bottom
  if (Math.abs(bottomRe) >= Math.abs(bottomIm)) {
    const ratio = bottomIm / bottomRe
    const scale = 1 / (bottomRe + bottomIm * ratio)
    return [(topRe + topIm * ratio) * scale, (topIm - topRe * ratio) * scale]
  }
  const ratio = bottomRe / bottomIm
  const scale = 1 / (bottomIm + bottomRe * ratio)
  return [(topRe * ratio + topIm) * scale, (topIm * ratio - topRe) * scale]
}

function squareRoot([re, im]: Complex): Complex {
  if (re === 0 && im === 0) {
    return [0, im]
  }
  const root = Math.sqrt((Math.abs(re) + Math.hypot(re, im)) / 2)
  if (re >= 0) {
    return [root, im / (2 * root)]
  }
  return [Math.abs(im) / (2 * root), im < 0 ? -root : root]
}

function magnitude([re, im]: Complex): number {
  return Math.hypot(re, im)
}

function conjugate([re, im]: Complex): Complex {
  return [re, -im]
}

function isReal(value: Complex): boolean {
  return value[1] === 0
}

function product(values: readonly Complex[]): Complex {
  return values.reduce<Complex>((total, value) => times(total, value), [1, 0])
}

function prototypePoles(order: number): Complex[] {
  const scale = 1 / (2 * order)
  return Array.from({ length: order }, (_, index): Complex => {
    const angle = Math.PI * (1 - order + 2 * index) * scale
    return [-Math.cos(angle), -Math.sin(angle)]
  })
}

function warped(edgeHz: number, fsHz: number): number {
  const normalised = edgeHz / (fsHz / 2)
  return 2 * BILINEAR_FS * Math.tan((Math.PI * normalised) / BILINEAR_FS)
}

function checkOrder(order: number): void {
  if (!Number.isInteger(order) || order < 1) {
    throw new PulseError(
      "BAD_BAND",
      `The Butterworth order must be a whole number of at least 1, got ${order}.`,
      "Pass a filter order of 1 or more, for example 2 or 4.",
    )
  }
}

function bandpassPrototype(order: number, lowHz: number, highHz: number, fsHz: number): Zpk {
  const lowWarped = warped(lowHz, fsHz)
  const highWarped = warped(highHz, fsHz)
  const width = highWarped - lowWarped
  const centre = Math.sqrt(lowWarped * highWarped)
  const centreSquared = centre ** 2
  const scaled = prototypePoles(order).map(([re, im]): Complex => [(re * width) / 2, (im * width) / 2])
  const roots = scaled.map((pole) => squareRoot(minus(times(pole, pole), [centreSquared, 0])))
  const poles = [...scaled.map((pole, index) => plus(pole, roots[index])), ...scaled.map((pole, index) => minus(pole, roots[index]))]
  return { zeros: Array.from({ length: order }, (): Complex => [0, 0]), poles, gain: width ** order }
}

function highpassPrototype(order: number, cutoffHz: number, fsHz: number): Zpk {
  const centre = warped(cutoffHz, fsHz)
  const prototype = prototypePoles(order)
  const gain = over([1, 0], product(prototype.map(([re, im]): Complex => [-re, -im])))[0]
  return {
    zeros: Array.from({ length: order }, (): Complex => [0, 0]),
    poles: prototype.map((pole) => over([centre, 0], pole)),
    gain,
  }
}

function bilinear({ zeros, poles, gain }: Zpk, analogZeros: number): Zpk {
  const doubled: Complex = [2 * BILINEAR_FS, 0]
  const mapped = (value: Complex) => over(plus(doubled, value), minus(doubled, value))
  const ratio = over(product(zeros.map((zero) => minus(doubled, zero))), product(poles.map((pole) => minus(doubled, pole))))
  return {
    zeros: [...zeros.slice(0, analogZeros).map(mapped), ...Array.from({ length: poles.length - analogZeros }, (): Complex => [-1, 0])],
    poles: poles.map(mapped),
    gain: gain * ratio[0],
  }
}

export function butterZpk(order: number, edgesHz: number | readonly number[], kind: FilterKind, fsHz: number): Zpk {
  checkOrder(order)
  if (kind === "highpass") {
    const cutoffHz = typeof edgesHz === "number" ? edgesHz : edgesHz[0]
    const analog = highpassPrototype(order, cutoffHz, fsHz)
    return bilinear(analog, order)
  }
  const [lowHz, highHz] = typeof edgesHz === "number" ? [edgesHz, edgesHz] : edgesHz
  return bilinear(bandpassPrototype(order, lowHz, highHz, fsHz), order)
}

function lexicalOrder(values: readonly Complex[]): Complex[] {
  return values
    .map((value, index) => ({ value, index }))
    .toSorted((left, right) => left.value[0] - right.value[0] || Math.abs(left.value[1]) - Math.abs(right.value[1]) || left.index - right.index)
    .map(({ value }) => value)
}

function byImaginarySize(values: Complex[]): Complex[] {
  return values
    .map((value, index) => ({ value, index }))
    .toSorted((left, right) => Math.abs(left.value[1]) - Math.abs(right.value[1]) || left.index - right.index)
    .map(({ value }) => value)
}

function conjugatePairs(values: readonly Complex[]): { paired: Complex[]; real: Complex[] } {
  if (values.length === 0) {
    return { paired: [], real: [] }
  }
  const sorted = lexicalOrder(values)
  const realMask = sorted.map((value) => Math.abs(value[1]) <= REAL_TOLERANCE * magnitude(value))
  const real = sorted.filter((_, index) => realMask[index]).map(([re]): Complex => [re, 0])
  if (real.length === sorted.length) {
    return { paired: [], real }
  }
  const complexOnes = sorted.filter((_, index) => !realMask[index])
  const upper = complexOnes.filter((value) => value[1] > 0)
  const lower = complexOnes.filter((value) => value[1] < 0)
  if (upper.length !== lower.length) {
    throw new PulseError(
      "BAD_BAND",
      "A filter root has no matching conjugate, so the sections cannot be paired.",
      "Pass zeros and poles that come in conjugate pairs.",
    )
  }
  let start = 0
  while (start < upper.length) {
    let stop = start + 1
    while (stop < upper.length && upper[stop][0] - upper[stop - 1][0] <= REAL_TOLERANCE * magnitude(upper[stop - 1])) {
      stop += 1
    }
    if (stop - start > 1) {
      upper.splice(start, stop - start, ...byImaginarySize(upper.slice(start, stop)))
      lower.splice(start, stop - start, ...byImaginarySize(lower.slice(start, stop)))
    }
    start = stop
  }
  const paired = upper.map((value, index) => over(plus(value, conjugate(lower[index])), [2, 0]))
  return { paired, real }
}

function nearestIndex(roots: readonly Complex[], target: Complex, which: "real" | "complex" | "any"): number {
  const order = argsort(roots.map((root) => magnitude(minus(root, target))))
  if (which === "any") {
    return order[0]
  }
  const found = order.find((index) => isReal(roots[index]) === (which === "real"))
  if (found === undefined) {
    throw new PulseError("BAD_BAND", `No ${which} filter root is left to pair.`, "Pass zeros and poles that a Butterworth design gives.")
  }
  return found
}

function polynomial(roots: readonly Complex[]): number[] {
  let coefficients: Complex[] = [[1, 0]]
  for (const root of roots) {
    const negated: Complex = [-root[0], -root[1]]
    coefficients = Array.from({ length: coefficients.length + 1 }, (_, index): Complex => {
      if (index === 0) {
        return times(coefficients[0], [1, 0])
      }
      if (index === coefficients.length) {
        return times(coefficients[index - 1], negated)
      }
      return plus(times(coefficients[index], [1, 0]), times(coefficients[index - 1], negated))
    })
  }
  return coefficients.map(([re]) => re)
}

function section(zeros: readonly Complex[], poles: readonly Complex[]): number[] {
  const row = [0, 0, 0, 0, 0, 0]
  const numerator = polynomial(zeros)
  const denominator = polynomial(poles)
  numerator.forEach((value, index) => {
    row[3 - numerator.length + index] = value
  })
  denominator.forEach((value, index) => {
    row[6 - denominator.length + index] = value
  })
  return row
}

function worstIndex(poles: readonly Complex[]): number {
  let best = 0
  let bestDistance = Number.POSITIVE_INFINITY
  poles.forEach((pole, index) => {
    const distance = Math.abs(1 - magnitude(pole))
    if (distance < bestDistance) {
      best = index
      bestDistance = distance
    }
  })
  return best
}

function taken(roots: Complex[], index: number): Complex {
  const [root] = roots.splice(index, 1)
  return root
}

export function zpk2sos(zeros: readonly Complex[], poles: readonly Complex[], gain: number): number[][] {
  if (zeros.length === 0 && poles.length === 0) {
    return [[gain, 0, 0, 1, 0, 0]]
  }
  let paddedPoles: Complex[] = [...poles, ...Array.from({ length: Math.max(zeros.length - poles.length, 0) }, (): Complex => [0, 0])]
  let paddedZeros: Complex[] = [...zeros, ...Array.from({ length: Math.max(poles.length - zeros.length, 0) }, (): Complex => [0, 0])]
  const sectionCount = Math.floor((Math.max(paddedPoles.length, paddedZeros.length) + 1) / 2)
  if (paddedPoles.length % 2 === 1) {
    paddedPoles = [...paddedPoles, [0, 0]]
    paddedZeros = [...paddedZeros, [0, 0]]
  }
  const zeroPairs = conjugatePairs(paddedZeros)
  const polePairs = conjugatePairs(paddedPoles)
  const z = [...zeroPairs.paired, ...zeroPairs.real]
  const p = [...polePairs.paired, ...polePairs.real]
  const sections: number[][] = Array.from({ length: sectionCount }, () => [0, 0, 0, 0, 0, 0])
  for (let index = sectionCount - 1; index >= 0; index -= 1) {
    const first = taken(p, worstIndex(p))
    const realPolesLeft = p.filter(isReal).length
    if (isReal(first) && realPolesLeft === 0) {
      const zero = taken(z, nearestIndex(z, first, "real"))
      sections[index] = section([zero, [0, 0]], [first, [0, 0]])
    } else if (p.length + 1 === z.length && !isReal(first) && realPolesLeft === 1 && z.filter(isReal).length === 1) {
      const zero = taken(z, nearestIndex(z, first, "complex"))
      sections[index] = section([zero, conjugate(zero)], [first, conjugate(first)])
    } else {
      let second: Complex
      if (isReal(first)) {
        const realIndices = p.flatMap((pole, at) => (isReal(pole) ? [at] : []))
        second = taken(p, realIndices[worstIndex(realIndices.map((at) => p[at]))])
      } else {
        second = conjugate(first)
      }
      if (z.length === 0) {
        sections[index] = section([], [first, second])
      } else {
        const zero = taken(z, nearestIndex(z, first, "any"))
        if (!isReal(zero)) {
          sections[index] = section([zero, conjugate(zero)], [first, second])
        } else if (z.length > 0) {
          const other = taken(z, nearestIndex(z, first, "real"))
          sections[index] = section([zero, other], [first, second])
        } else {
          sections[index] = section([zero], [first, second])
        }
      }
    }
  }
  for (let coefficient = 0; coefficient < 3; coefficient += 1) {
    sections[0][coefficient] *= gain
  }
  return sections
}

export function butterSections(order: number, edgesHz: number | readonly number[], kind: FilterKind, fsHz: number): number[][] {
  const { zeros, poles, gain } = butterZpk(order, edgesHz, kind, fsHz)
  return zpk2sos(zeros, poles, gain)
}
