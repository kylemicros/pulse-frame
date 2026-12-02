const UNROLL = 8
const PAIRWISE_BLOCK = 128

function term(values: ArrayLike<number>, index: number, centre: number | null): number {
  if (centre === null) {
    return values[index]
  }
  const deviation = values[index] - centre
  return deviation * deviation
}

function pairwise(values: ArrayLike<number>, start: number, count: number, centre: number | null): number {
  if (count < UNROLL) {
    let sum = 0
    for (let index = start; index < start + count; index += 1) {
      sum += term(values, index, centre)
    }
    return sum
  }
  if (count <= PAIRWISE_BLOCK) {
    let r0 = term(values, start, centre)
    let r1 = term(values, start + 1, centre)
    let r2 = term(values, start + 2, centre)
    let r3 = term(values, start + 3, centre)
    let r4 = term(values, start + 4, centre)
    let r5 = term(values, start + 5, centre)
    let r6 = term(values, start + 6, centre)
    let r7 = term(values, start + 7, centre)
    const whole = start + count - (count % UNROLL)
    let index = start + UNROLL
    for (; index < whole; index += UNROLL) {
      r0 += term(values, index, centre)
      r1 += term(values, index + 1, centre)
      r2 += term(values, index + 2, centre)
      r3 += term(values, index + 3, centre)
      r4 += term(values, index + 4, centre)
      r5 += term(values, index + 5, centre)
      r6 += term(values, index + 6, centre)
      r7 += term(values, index + 7, centre)
    }
    let sum = r0 + r1 + (r2 + r3) + (r4 + r5 + (r6 + r7))
    for (; index < start + count; index += 1) {
      sum += term(values, index, centre)
    }
    return sum
  }
  const half = Math.floor(count / 2)
  const split = half - (half % UNROLL)
  return pairwise(values, start, split, centre) + pairwise(values, start + split, count - split, centre)
}

export function sum(values: ArrayLike<number>): number {
  return pairwise(values, 0, values.length, null)
}

export function mean(values: ArrayLike<number>): number {
  return sum(values) / values.length
}

export function spread(values: ArrayLike<number>): number {
  return Math.sqrt(pairwise(values, 0, values.length, mean(values)) / values.length)
}
