import { checkSampleRate, checkSignal, checkStoredFilterRate } from "@/features/pulse/lib/checks"
import { sum } from "@/features/pulse/lib/stats"

export const BANDPASS_FS_HZ = 30
export const PASS_LOW_HZ = 0.5
export const PASS_HIGH_HZ = 4.5

export const BANDPASS_SECTIONS: readonly (readonly number[])[] = [
  [0.01263428178224429, 0.02526856356448858, 0.01263428178224429, 1, -0.8611674802927213, 0.2318729561891663],
  [1, 2, 1, 1, -0.9601876095440346, 0.5961607476265467],
  [1, -2, 1, 1, -1.7870017017954114, 0.8014487408469021],
  [1, -2, 1, 1, -1.9235227466312494, 0.9345807932846142],
]

const PADLEN = 3 * (2 * BANDPASS_SECTIONS.length + 1)

type Complex = { re: number; im: number }

export function bandpass(signal: readonly number[], fsHz: number): number[] {
  checkSampleRate(fsHz)
  checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
  checkSignal(signal)
  if (signal.length < 2) {
    return signal.map((value) => value - value)
  }
  return zeroPhase(signal, Math.min(PADLEN, signal.length - 1))
}

export function zeroPhaseCrossGain(freqsHz: readonly number[], fsHz: number): number[] {
  checkSampleRate(fsHz)
  checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
  return freqsHz.map((freqHz) => Math.hypot(...complexParts(sectionsResponse(freqHz, fsHz))) ** 4)
}

function zeroPhase(signal: readonly number[], padlen: number): number[] {
  const first = signal[0]
  const last = signal.at(-1) ?? Number.NaN
  const count = signal.length
  const extended = new Float64Array(count + 2 * padlen)
  for (let offset = 0; offset < padlen; offset += 1) {
    extended[offset] = 2 * first - signal[padlen - offset]
    extended[padlen + count + offset] = 2 * last - signal[count - 2 - offset]
  }
  extended.set(signal, padlen)
  const start = steadyState()
  const forward = filtered(extended, start, extended[0])
  forward.reverse()
  const backward = filtered(forward, start, forward[0])
  backward.reverse()
  return Array.from(backward.subarray(padlen, padlen + count))
}

function steadyState(): number[][] {
  let scale = 1
  return BANDPASS_SECTIONS.map((section) => {
    const b = section.slice(0, 3)
    const a = section.slice(3)
    const steady = sum(b) / sum(a)
    const tail = b.map((value, index) => value - steady * a[index])
    const state = [scale * (tail[2] + tail[1]), scale * tail[2]]
    scale *= sum(b) / sum(a)
    return state
  })
}

function filtered(input: Float64Array, start: readonly number[][], level: number): Float64Array {
  const state = start.map(([first, second]) => [first * level, second * level])
  const output = new Float64Array(input.length)
  for (let index = 0; index < input.length; index += 1) {
    let current = input[index]
    for (let section = 0; section < BANDPASS_SECTIONS.length; section += 1) {
      const [b0, b1, b2, , a1, a2] = BANDPASS_SECTIONS[section]
      const delays = state[section]
      const next = b0 * current + delays[0]
      delays[0] = b1 * current - a1 * next + delays[1]
      delays[1] = b2 * current - a2 * next
      current = next
    }
    output[index] = current
  }
  return output
}

function sectionsResponse(freqHz: number, fsHz: number): Complex {
  const omega = (2 * Math.PI * freqHz) / fsHz
  const delay: Complex = { re: Math.cos(omega), im: -Math.sin(omega) }
  return BANDPASS_SECTIONS.reduce<Complex>(
    (response, section) =>
      times(response, divided(polynomial(delay, section.slice(0, 3)), polynomial(delay, section.slice(3)))),
    { re: 1, im: 0 },
  )
}

function polynomial(z: Complex, coefficients: readonly number[]): Complex {
  let value: Complex = { re: coefficients[2], im: 0 }
  for (const coefficient of [coefficients[1], coefficients[0]]) {
    const product = times(value, z)
    value = { re: coefficient + product.re, im: product.im }
  }
  return value
}

function times(left: Complex, right: Complex): Complex {
  return { re: left.re * right.re - left.im * right.im, im: left.re * right.im + left.im * right.re }
}

function divided(top: Complex, bottom: Complex): Complex {
  if (Math.abs(bottom.re) >= Math.abs(bottom.im)) {
    const ratio = bottom.im / bottom.re
    const scale = 1 / (bottom.re + bottom.im * ratio)
    return { re: (top.re + top.im * ratio) * scale, im: (top.im - top.re * ratio) * scale }
  }
  const ratio = bottom.re / bottom.im
  const scale = 1 / (bottom.im + bottom.re * ratio)
  return { re: (top.re * ratio + top.im) * scale, im: (top.im * ratio - top.re) * scale }
}

function complexParts(value: Complex): [number, number] {
  return [value.re, value.im]
}
