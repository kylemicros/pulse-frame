import { PulseError } from "@/features/pulse/lib/pulse-errors"

export function medianFilter(values: readonly number[], size: number): number[] {
  if (!Number.isInteger(size) || size < 1) {
    throw new PulseError(
      "BAD_WINDOW",
      `The median filter size must be a whole number of at least 1, got ${size}.`,
      "Pass a median filter size of 1 or more, for example 11.",
    )
  }
  const count = values.length
  const before = Math.floor(size / 2)
  const rank = Math.floor(size / 2)
  const window = new Float64Array(size)
  return values.map((_, index) => {
    for (let offset = 0; offset < size; offset += 1) {
      const at = Math.min(Math.max(index - before + offset, 0), count - 1)
      window[offset] = values[at]
    }
    window.sort()
    return window[rank]
  })
}
