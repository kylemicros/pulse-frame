import { butterSections, type Complex, over, times } from "@/features/pulse/lib/butter"
import { checkBand, checkCutoff, checkSampleRate, checkSignal, checkStoredFilterRate } from "@/features/pulse/lib/checks"
import { sum } from "@/features/pulse/lib/stats"

export const BANDPASS_FS_HZ = 30
export const PASS_LOW_HZ = 0.5
export const PASS_HIGH_HZ = 4.5
export const BUTTERWORTH_ORDER = 4

export const BANDPASS_SECTIONS: readonly (readonly number[])[] = [
  [0.01263428178224429, 0.02526856356448858, 0.01263428178224429, 1, -0.8611674802927213, 0.2318729561891663],
  [1, 2, 1, 1, -0.9601876095440346, 0.5961607476265467],
  [1, -2, 1, 1, -1.7870017017954114, 0.8014487408469021],
  [1, -2, 1, 1, -1.9235227466312494, 0.9345807932846142],
]

export type Sections = readonly (readonly number[])[]

const DESIGN_CACHE_SIZE = 8

const designs = new Map<string, Sections>()

function remembered(key: string, design: () => Sections): Sections {
  const known = designs.get(key)
  if (known !== undefined) {
    designs.delete(key)
    designs.set(key, known)
    return known
  }
  const made = design()
  designs.set(key, made)
  if (designs.size > DESIGN_CACHE_SIZE) {
    const oldest = designs.keys().next()
    if (!oldest.done) {
      designs.delete(oldest.value)
    }
  }
  return made
}

export function bandpassSections(fsHz: number, lowHz: number, highHz: number, order: number = BUTTERWORTH_ORDER): Sections {
  checkSampleRate(fsHz)
  checkBand(fsHz, lowHz, highHz)
  return remembered(`bandpass ${fsHz} ${lowHz} ${highHz} ${order}`, () => butterSections(order, [lowHz, highHz], "bandpass", fsHz))
}

export function highpassSections(fsHz: number, cutoffHz: number, order: number = BUTTERWORTH_ORDER): Sections {
  checkSampleRate(fsHz)
  checkCutoff(fsHz, cutoffHz)
  return remembered(`highpass ${fsHz} ${cutoffHz} ${order}`, () => butterSections(order, cutoffHz, "highpass", fsHz))
}

export function bandpass(signal: readonly number[], fsHz: number): number[] {
  checkSampleRate(fsHz)
  checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
  return zeroPhase(signal, BANDPASS_SECTIONS)
}

export function bandpassBetween(
  signal: readonly number[],
  fsHz: number,
  lowHz: number,
  highHz: number,
  order: number = BUTTERWORTH_ORDER,
): number[] {
  return zeroPhase(signal, bandpassSections(fsHz, lowHz, highHz, order))
}

export function highpass(signal: readonly number[], fsHz: number, cutoffHz: number, order: number = BUTTERWORTH_ORDER): number[] {
  return zeroPhase(signal, highpassSections(fsHz, cutoffHz, order))
}

export function zeroPhaseCrossGain(freqsHz: readonly number[], fsHz: number): number[] {
  checkSampleRate(fsHz)
  checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
  return freqsHz.map((freqHz) => Math.hypot(...sectionsResponse(freqHz, fsHz)) ** 4)
}

export function zeroPhase(signal: readonly number[], sos: Sections): number[] {
  checkSignal(signal)
  if (signal.length < 2) {
    return signal.map((value) => value - value)
  }
  const padlen = Math.min(3 * (2 * sos.length + 1), signal.length - 1)
  const first = signal[0]
  const last = signal.at(-1) ?? Number.NaN
  const count = signal.length
  const extended = new Float64Array(count + 2 * padlen)
  for (let offset = 0; offset < padlen; offset += 1) {
    extended[offset] = 2 * first - signal[padlen - offset]
    extended[padlen + count + offset] = 2 * last - signal[count - 2 - offset]
  }
  extended.set(signal, padlen)
  const start = steadyState(sos)
  const forward = filtered(sos, extended, start, extended[0])
  forward.reverse()
  const backward = filtered(sos, forward, start, forward[0])
  backward.reverse()
  return Array.from(backward.subarray(padlen, padlen + count))
}

function steadyState(sos: Sections): number[][] {
  let scale = 1
  return sos.map((section) => {
    const b = section.slice(0, 3)
    const a = section.slice(3)
    const steady = sum(b) / sum(a)
    const tail = b.map((value, index) => value - steady * a[index])
    const state = [scale * (tail[2] + tail[1]), scale * tail[2]]
    scale *= sum(b) / sum(a)
    return state
  })
}

function filtered(sos: Sections, input: Float64Array, start: readonly number[][], level: number): Float64Array {
  const sections = sos.length
  const coefficients = Float64Array.from(sos.flatMap((section) => [...section]))
  const delays = Float64Array.from(start.flatMap(([firstDelay, secondDelay]) => [firstDelay * level, secondDelay * level]))
  const output = new Float64Array(input.length)
  for (let index = 0; index < input.length; index += 1) {
    let current = input[index]
    for (let section = 0; section < sections; section += 1) {
      const at = 6 * section
      const delay = 2 * section
      const next = coefficients[at] * current + delays[delay]
      delays[delay] = coefficients[at + 1] * current - coefficients[at + 4] * next + delays[delay + 1]
      delays[delay + 1] = coefficients[at + 2] * current - coefficients[at + 5] * next
      current = next
    }
    output[index] = current
  }
  return output
}

function sectionsResponse(freqHz: number, fsHz: number): Complex {
  const omega = (2 * Math.PI * freqHz) / fsHz
  const delay: Complex = [Math.cos(omega), -Math.sin(omega)]
  return BANDPASS_SECTIONS.reduce<Complex>(
    (response, section) => times(response, over(polynomial(delay, section.slice(0, 3)), polynomial(delay, section.slice(3)))),
    [1, 0],
  )
}

function polynomial(z: Complex, coefficients: readonly number[]): Complex {
  let value: Complex = [coefficients[2], 0]
  for (const coefficient of [coefficients[1], coefficients[0]]) {
    const [productRe, productIm] = times(value, z)
    value = [coefficient + productRe, productIm]
  }
  return value
}
