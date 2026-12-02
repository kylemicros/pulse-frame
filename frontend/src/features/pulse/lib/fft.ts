export type Spectrum = { re: Float64Array; im: Float64Array }

type Plan = { reversed: Uint32Array; cos: Float64Array; sin: Float64Array }

type Chirp = { size: number; cos: Float64Array; sin: Float64Array; kernel: Spectrum }

const plans = new Map<number, Plan>()

const CHIRP_CACHE_SIZE = 8

const chirps = new Map<number, Chirp>()

export function isPowerOfTwo(size: number): boolean {
  return Number.isInteger(size) && size >= 1 && (size & (size - 1)) === 0
}

function planFor(size: number): Plan {
  const known = plans.get(size)
  if (known !== undefined) {
    return known
  }
  const bits = Math.log2(size)
  const reversed = new Uint32Array(size)
  for (let index = 0; index < size; index += 1) {
    let flipped = 0
    for (let bit = 0; bit < bits; bit += 1) {
      flipped = (flipped << 1) | ((index >> bit) & 1)
    }
    reversed[index] = flipped
  }
  const half = size / 2
  const cos = new Float64Array(half)
  const sin = new Float64Array(half)
  for (let index = 0; index < half; index += 1) {
    const angle = (2 * Math.PI * index) / size
    cos[index] = Math.cos(angle)
    sin[index] = Math.sin(angle)
  }
  const plan = { reversed, cos, sin }
  plans.set(size, plan)
  return plan
}

function radix2(re: Float64Array, im: Float64Array, size: number, firstWidth = 1): void {
  const { cos, sin } = planFor(size)
  for (let width = firstWidth; width < size; width *= 2) {
    const stride = size / (2 * width)
    for (let start = 0; start < size; start += 2 * width) {
      for (let offset = 0; offset < width; offset += 1) {
        const turnCos = cos[offset * stride]
        const turnSin = sin[offset * stride]
        const top = start + offset
        const bottom = top + width
        const turnedRe = turnCos * re[bottom] + turnSin * im[bottom]
        const turnedIm = turnCos * im[bottom] - turnSin * re[bottom]
        re[bottom] = re[top] - turnedRe
        im[bottom] = im[top] - turnedIm
        re[top] += turnedRe
        im[top] += turnedIm
      }
    }
  }
}

function complexRadix2(inputRe: ArrayLike<number>, inputIm: ArrayLike<number>, size: number): Spectrum {
  const { reversed } = planFor(size)
  const re = new Float64Array(size)
  const im = new Float64Array(size)
  for (let index = 0; index < inputRe.length; index += 1) {
    re[reversed[index]] = inputRe[index]
    im[reversed[index]] = inputIm[index]
  }
  radix2(re, im, size)
  return { re, im }
}

function paddedBlock(count: number, size: number): number {
  let block = 1
  while (block < size && count <= size / (2 * block)) {
    block *= 2
  }
  return block
}

export function realSpectrum(values: ArrayLike<number>, size: number): Spectrum {
  const { reversed } = planFor(size)
  const re = new Float64Array(size)
  const im = new Float64Array(size)
  const block = paddedBlock(values.length, size)
  for (let index = 0; index < values.length; index += 1) {
    re.fill(values[index], reversed[index], reversed[index] + block)
  }
  radix2(re, im, size, block)
  const bins = size / 2 + 1
  return { re: re.slice(0, bins), im: im.slice(0, bins) }
}

function chirpFor(count: number): Chirp {
  const known = chirps.get(count)
  if (known !== undefined) {
    chirps.delete(count)
    chirps.set(count, known)
    return known
  }
  let size = 1
  while (size < 2 * count - 1) {
    size *= 2
  }
  const cos = new Float64Array(count)
  const sin = new Float64Array(count)
  for (let index = 0; index < count; index += 1) {
    const angle = (Math.PI * ((index * index) % (2 * count))) / count
    cos[index] = Math.cos(angle)
    sin[index] = Math.sin(angle)
  }
  const kernelRe = new Float64Array(size)
  const kernelIm = new Float64Array(size)
  for (let index = 0; index < count; index += 1) {
    kernelRe[index] = cos[index]
    kernelIm[index] = sin[index]
    if (index > 0) {
      kernelRe[size - index] = cos[index]
      kernelIm[size - index] = sin[index]
    }
  }
  const chirp = { size, cos, sin, kernel: complexRadix2(kernelRe, kernelIm, size) }
  chirps.set(count, chirp)
  if (chirps.size > CHIRP_CACHE_SIZE) {
    const oldest = chirps.keys().next()
    if (!oldest.done) {
      chirps.delete(oldest.value)
    }
  }
  return chirp
}

function bluestein(inputRe: ArrayLike<number>, inputIm: ArrayLike<number>): Spectrum {
  const count = inputRe.length
  const { size, cos, sin, kernel } = chirpFor(count)
  const weightedRe = new Float64Array(count)
  const weightedIm = new Float64Array(count)
  for (let index = 0; index < count; index += 1) {
    weightedRe[index] = inputRe[index] * cos[index] + inputIm[index] * sin[index]
    weightedIm[index] = inputIm[index] * cos[index] - inputRe[index] * sin[index]
  }
  const spread = complexRadix2(weightedRe, weightedIm, size)
  for (let index = 0; index < size; index += 1) {
    const re = spread.re[index] * kernel.re[index] - spread.im[index] * kernel.im[index]
    const im = spread.re[index] * kernel.im[index] + spread.im[index] * kernel.re[index]
    spread.re[index] = re
    spread.im[index] = -im
  }
  const convolved = complexRadix2(spread.re, spread.im, size)
  const re = new Float64Array(count)
  const im = new Float64Array(count)
  for (let index = 0; index < count; index += 1) {
    const partRe = convolved.re[index] / size
    const partIm = -convolved.im[index] / size
    re[index] = partRe * cos[index] + partIm * sin[index]
    im[index] = partIm * cos[index] - partRe * sin[index]
  }
  return { re, im }
}

function complexFft(inputRe: ArrayLike<number>, inputIm: ArrayLike<number>): Spectrum {
  const count = inputRe.length
  if (count === 0) {
    return { re: new Float64Array(0), im: new Float64Array(0) }
  }
  if (isPowerOfTwo(count)) {
    return complexRadix2(inputRe, inputIm, count)
  }
  return bluestein(inputRe, inputIm)
}

export function fft(values: ArrayLike<number>): Spectrum {
  return complexFft(values, new Float64Array(values.length))
}

export function inverseFft(spectrum: Spectrum): Spectrum {
  const count = spectrum.re.length
  const flipped = complexFft(spectrum.re, spectrum.im.map((value) => -value))
  return { re: flipped.re.map((value) => value / count), im: flipped.im.map((value) => -value / count) }
}

export function hilbertPair(first: ArrayLike<number>, second: ArrayLike<number>): [Float64Array, Float64Array] {
  const count = first.length
  const spectrum = complexFft(first, second)
  const positiveEnd = count % 2 === 0 ? count / 2 : (count + 1) / 2
  const negativeStart = count % 2 === 0 ? count / 2 + 1 : positiveEnd
  const turnedRe = new Float64Array(count)
  const turnedIm = new Float64Array(count)
  for (let index = 1; index < positiveEnd; index += 1) {
    turnedRe[index] = spectrum.im[index]
    turnedIm[index] = -spectrum.re[index]
  }
  for (let index = negativeStart; index < count; index += 1) {
    turnedRe[index] = -spectrum.im[index]
    turnedIm[index] = spectrum.re[index]
  }
  const transformed = inverseFft({ re: turnedRe, im: turnedIm })
  return [transformed.re, transformed.im]
}
