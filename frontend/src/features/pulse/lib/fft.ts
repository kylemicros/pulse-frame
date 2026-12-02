export type Spectrum = { re: Float64Array; im: Float64Array }

type Plan = { reversed: Uint32Array; cos: Float64Array; sin: Float64Array }

const plans = new Map<number, Plan>()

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

export function realSpectrum(values: ArrayLike<number>, size: number): Spectrum {
  const { reversed, cos, sin } = planFor(size)
  const re = new Float64Array(size)
  const im = new Float64Array(size)
  for (let index = 0; index < values.length; index += 1) {
    re[reversed[index]] = values[index]
  }
  for (let width = 1; width < size; width *= 2) {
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
  const bins = size / 2 + 1
  return { re: re.slice(0, bins), im: im.slice(0, bins) }
}
