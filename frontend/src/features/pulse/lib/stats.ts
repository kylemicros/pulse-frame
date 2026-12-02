const UNROLL = 8
const PAIRWISE_BLOCK = 128

function pairwiseSum(values: ArrayLike<number>, start: number, count: number): number {
  if (count < UNROLL) {
    let total = 0
    for (let index = start; index < start + count; index += 1) {
      total += values[index]
    }
    return total
  }
  if (count <= PAIRWISE_BLOCK) {
    let r0 = values[start]
    let r1 = values[start + 1]
    let r2 = values[start + 2]
    let r3 = values[start + 3]
    let r4 = values[start + 4]
    let r5 = values[start + 5]
    let r6 = values[start + 6]
    let r7 = values[start + 7]
    const whole = start + count - (count % UNROLL)
    let index = start + UNROLL
    for (; index < whole; index += UNROLL) {
      r0 += values[index]
      r1 += values[index + 1]
      r2 += values[index + 2]
      r3 += values[index + 3]
      r4 += values[index + 4]
      r5 += values[index + 5]
      r6 += values[index + 6]
      r7 += values[index + 7]
    }
    let total = r0 + r1 + (r2 + r3) + (r4 + r5 + (r6 + r7))
    for (; index < start + count; index += 1) {
      total += values[index]
    }
    return total
  }
  const half = Math.floor(count / 2)
  const split = half - (half % UNROLL)
  return pairwiseSum(values, start, split) + pairwiseSum(values, start + split, count - split)
}

function squared(value: number, centre: number): number {
  const offset = value - centre
  return offset * offset
}

function pairwiseSquares(values: ArrayLike<number>, start: number, count: number, centre: number): number {
  if (count < UNROLL) {
    let total = 0
    for (let index = start; index < start + count; index += 1) {
      total += squared(values[index], centre)
    }
    return total
  }
  if (count <= PAIRWISE_BLOCK) {
    let r0 = squared(values[start], centre)
    let r1 = squared(values[start + 1], centre)
    let r2 = squared(values[start + 2], centre)
    let r3 = squared(values[start + 3], centre)
    let r4 = squared(values[start + 4], centre)
    let r5 = squared(values[start + 5], centre)
    let r6 = squared(values[start + 6], centre)
    let r7 = squared(values[start + 7], centre)
    const whole = start + count - (count % UNROLL)
    let index = start + UNROLL
    for (; index < whole; index += UNROLL) {
      r0 += squared(values[index], centre)
      r1 += squared(values[index + 1], centre)
      r2 += squared(values[index + 2], centre)
      r3 += squared(values[index + 3], centre)
      r4 += squared(values[index + 4], centre)
      r5 += squared(values[index + 5], centre)
      r6 += squared(values[index + 6], centre)
      r7 += squared(values[index + 7], centre)
    }
    let total = r0 + r1 + (r2 + r3) + (r4 + r5 + (r6 + r7))
    for (; index < start + count; index += 1) {
      total += squared(values[index], centre)
    }
    return total
  }
  const half = Math.floor(count / 2)
  const split = half - (half % UNROLL)
  return pairwiseSquares(values, start, split, centre) + pairwiseSquares(values, start + split, count - split, centre)
}

const COMPLEX_UNROLL = 4
const COMPLEX_BLOCK = 64

export function complexSum(re: ArrayLike<number>, im: ArrayLike<number>, start = 0, count = re.length): [number, number] {
  if (count < COMPLEX_UNROLL) {
    let totalRe = -0
    let totalIm = -0
    for (let index = start; index < start + count; index += 1) {
      totalRe += re[index]
      totalIm += im[index]
    }
    return [totalRe, totalIm]
  }
  if (count <= COMPLEX_BLOCK) {
    let r0 = re[start]
    let r1 = re[start + 1]
    let r2 = re[start + 2]
    let r3 = re[start + 3]
    let i0 = im[start]
    let i1 = im[start + 1]
    let i2 = im[start + 2]
    let i3 = im[start + 3]
    const whole = start + count - (count % COMPLEX_UNROLL)
    let index = start + COMPLEX_UNROLL
    for (; index < whole; index += COMPLEX_UNROLL) {
      r0 += re[index]
      r1 += re[index + 1]
      r2 += re[index + 2]
      r3 += re[index + 3]
      i0 += im[index]
      i1 += im[index + 1]
      i2 += im[index + 2]
      i3 += im[index + 3]
    }
    let totalRe = r0 + r1 + (r2 + r3)
    let totalIm = i0 + i1 + (i2 + i3)
    for (; index < start + count; index += 1) {
      totalRe += re[index]
      totalIm += im[index]
    }
    return [totalRe, totalIm]
  }
  const first = (count - (count % UNROLL)) / 2
  const [firstRe, firstIm] = complexSum(re, im, start, first)
  const [secondRe, secondIm] = complexSum(re, im, start + first, count - first)
  return [firstRe + secondRe, firstIm + secondIm]
}

export function sum(values: ArrayLike<number>): number {
  return pairwiseSum(values, 0, values.length)
}

export function mean(values: ArrayLike<number>): number {
  return sum(values) / values.length
}

export function rowsMean(rows: readonly (readonly number[])[]): number[] {
  return rows[0].map((first, at) => {
    let total = first
    for (let row = 1; row < rows.length; row += 1) {
      total += rows[row][at]
    }
    return total / rows.length
  })
}

export function searchSorted(values: ArrayLike<number>, target: number, side: "left" | "right"): number {
  let low = 0
  let high = values.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (side === "left" ? values[middle] < target : values[middle] <= target) {
      low = middle + 1
    } else {
      high = middle
    }
  }
  return low
}

export function roundHalfEven(value: number): number {
  const floored = Math.floor(value)
  const fraction = value - floored
  if (fraction !== 0.5) {
    return fraction > 0.5 ? floored + 1 : floored
  }
  return floored % 2 === 0 ? floored : floored + 1
}

export function roundedTo(value: number, places: number): number {
  const nearest = Number(value.toFixed(places))
  const isTie = Number.isInteger(value * 2 ** (places + 1)) && !Number.isInteger(value * 2 ** places)
  if (!isTie) {
    return nearest
  }
  const scale = 10 ** places
  const digits = Math.round(Math.abs(nearest) * scale)
  if (digits % 2 === 0) {
    return nearest
  }
  return (Math.sign(value) * (digits - 1)) / scale
}

export function median(values: ArrayLike<number>): number {
  const sorted = Float64Array.from(values).toSorted()
  const count = sorted.length
  if (count === 0 || Number.isNaN(sorted[count - 1])) {
    return Number.NaN
  }
  const middle = Math.floor(count / 2)
  return count % 2 === 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2
}

export function pythonSum(values: Iterable<number>): number {
  let total = 0
  let compensation = 0
  for (const value of values) {
    const next = total + value
    compensation += Math.abs(total) >= Math.abs(value) ? total - next + value : value - next + total
    total = next
  }
  return compensation !== 0 && Number.isFinite(compensation) ? total + compensation : total
}

export function floorDivide(numerator: number, denominator: number): number {
  let remainder = numerator % denominator
  let quotient = (numerator - remainder) / denominator
  if (remainder !== 0 && denominator < 0 !== remainder < 0) {
    remainder += denominator
    quotient -= 1
  }
  if (quotient === 0) {
    const ratio = numerator / denominator
    return ratio < 0 || Object.is(ratio, -0) ? -0 : 0
  }
  const floored = Math.floor(quotient)
  return quotient - floored > 0.5 ? floored + 1 : floored
}

export function interp(x: number, xp: ArrayLike<number>, fp: ArrayLike<number>): number {
  const last = xp.length - 1
  if (x > xp[last]) {
    return fp[last]
  }
  if (x < xp[0]) {
    return fp[0]
  }
  const index = searchSorted(xp, x, "right") - 1
  if (index >= last || xp[index] === x) {
    return fp[index]
  }
  const slope = (fp[index + 1] - fp[index]) / (xp[index + 1] - xp[index])
  const value = slope * (x - xp[index]) + fp[index]
  if (!Number.isNaN(value)) {
    return value
  }
  const fromRight = slope * (x - xp[index + 1]) + fp[index + 1]
  return Number.isNaN(fromRight) && fp[index] === fp[index + 1] ? fp[index] : fromRight
}

export function variance(values: ArrayLike<number>, ddof = 0): number {
  return pairwiseSquares(values, 0, values.length, mean(values)) / Math.max(values.length - ddof, 0)
}

export function standardDeviation(values: ArrayLike<number>, ddof = 0): number {
  return Math.sqrt(variance(values, ddof))
}

const SMALL_SORT = 16

function less(left: number, right: number): boolean {
  return left < right || (Number.isNaN(right) && !Number.isNaN(left))
}

function highestBit(count: number): number {
  let bits = 0
  let rest = count
  while (rest > 1) {
    rest = Math.floor(rest / 2)
    bits += 1
  }
  return bits
}

function heapOrder(values: ArrayLike<number>, order: Int32Array, from: number, count: number): void {
  const at = (index: number) => from + index - 1
  const sift = (start: number, size: number, held: number): void => {
    let parent = start
    let child = start * 2
    while (child <= size) {
      if (child < size && less(values[order[at(child)]], values[order[at(child + 1)]])) {
        child += 1
      }
      if (!less(values[held], values[order[at(child)]])) {
        break
      }
      order[at(parent)] = order[at(child)]
      parent = child
      child += child
    }
    order[at(parent)] = held
  }
  for (let start = count >> 1; start > 0; start -= 1) {
    sift(start, count, order[at(start)])
  }
  for (let size = count; size > 1; ) {
    const held = order[at(size)]
    order[at(size)] = order[at(1)]
    size -= 1
    sift(1, size, held)
  }
}

function swap(order: Int32Array, first: number, second: number): void {
  const held = order[first]
  order[first] = order[second]
  order[second] = held
}

export function argsort(values: ArrayLike<number>): Int32Array {
  const count = values.length
  const order = Int32Array.from({ length: count }, (_, index) => index)
  if (count < 2) {
    return order
  }
  const stack: number[] = []
  let low = 0
  let high = count - 1
  let depth = highestBit(count) * 2
  for (;;) {
    if (depth < 0) {
      heapOrder(values, order, low, high - low + 1)
    } else {
      while (high - low > SMALL_SORT) {
        const middle = low + ((high - low) >> 1)
        if (less(values[order[middle]], values[order[low]])) {
          swap(order, middle, low)
        }
        if (less(values[order[high]], values[order[middle]])) {
          swap(order, high, middle)
        }
        if (less(values[order[middle]], values[order[low]])) {
          swap(order, middle, low)
        }
        const pivot = values[order[middle]]
        let left = low
        let right = high - 1
        swap(order, middle, right)
        for (;;) {
          do {
            left += 1
          } while (less(values[order[left]], pivot))
          do {
            right -= 1
          } while (less(pivot, values[order[right]]))
          if (left >= right) {
            break
          }
          swap(order, left, right)
        }
        swap(order, left, high - 1)
        depth -= 1
        if (left - low < high - left) {
          stack.push(left + 1, high, depth)
          high = left - 1
        } else {
          stack.push(low, left - 1, depth)
          low = left + 1
        }
      }
      for (let index = low + 1; index <= high; index += 1) {
        const held = order[index]
        const value = values[held]
        let slot = index
        while (slot > low && less(value, values[order[slot - 1]])) {
          order[slot] = order[slot - 1]
          slot -= 1
        }
        order[slot] = held
      }
    }
    if (stack.length === 0) {
      break
    }
    depth = stack.pop() ?? 0
    high = stack.pop() ?? 0
    low = stack.pop() ?? 0
  }
  return order
}
