import {
  allFinite,
  checkMinSamples,
  checkRegionPulses,
  checkSampleRate,
  checkSomeRegions,
  checkStoredFilterRate,
} from "@/features/pulse/lib/checks"
import { hilbertPair, isPowerOfTwo, realSpectrum, type Spectrum } from "@/features/pulse/lib/fft"
import {
  BANDPASS_FS_HZ,
  bandpassBetween,
  PASS_HIGH_HZ,
  PASS_LOW_HZ,
  zeroPhaseCrossGain,
} from "@/features/pulse/lib/filters"
import { PulseError } from "@/features/pulse/lib/pulse-errors"
import {
  FFT_GRID_BPM,
  isFlankOfOutsidePeak,
  MAIN_LOBE_BINS,
  SEARCH_HIGH_HZ,
  SEARCH_LOW_HZ,
} from "@/features/pulse/lib/spectrum"
import { complexSum, mean, roundHalfEven, standardDeviation } from "@/features/pulse/lib/stats"
import type { PulseReading } from "@/features/pulse/types"

const MIN_PROMINENCE_DB = 3
const REGION_AGREEMENT_BPM = 3
const MIN_AGREEING_REGIONS = 2
const HALVES_AGREEMENT_BPM = 5
const CLEAN_PROMINENCE_DB = 100
const SUBHARMONIC_FLOOR_HZ = 0.3
export const FULL_SUBHARMONIC_LIMIT = 0.25
export const HALF_SUBHARMONIC_LIMIT = 0.4

export type CrossEstimate = {
  readonly bpm: number
  readonly prominenceDb: number
  readonly regionBpms: readonly number[]
  readonly flank: boolean
  readonly subharmonicRatio: number
}

export type CrossSpectrum = {
  freqsHz: Float64Array
  cross: Float64Array
  own: Float64Array[]
  peakIndex: number
  regionPeakIndices: number[]
}

type Pulses = readonly (readonly number[])[]

export const NO_PULSE: PulseReading = { state: "low_quality", bpm: null, qualityDb: null }

export function regionsAgree(estimate: CrossEstimate): boolean {
  const agreeing = estimate.regionBpms.filter((bpm) => Math.abs(bpm - estimate.bpm) <= REGION_AGREEMENT_BPM)
  return agreeing.length >= MIN_AGREEING_REGIONS
}

export function isProminent(estimate: CrossEstimate): boolean {
  return estimate.prominenceDb >= MIN_PROMINENCE_DB
}

export function isUnambiguous(estimate: CrossEstimate, subharmonicLimit: number): boolean {
  return estimate.subharmonicRatio < subharmonicLimit
}

export function passes(estimate: CrossEstimate, subharmonicLimit: number): boolean {
  return (
    regionsAgree(estimate) && isProminent(estimate) && !estimate.flank && isUnambiguous(estimate, subharmonicLimit)
  )
}

export function isReliable(
  full: CrossEstimate | null,
  firstHalf: CrossEstimate | null,
  secondHalf: CrossEstimate | null,
): boolean {
  if (full === null || firstHalf === null || secondHalf === null) {
    return false
  }
  const halvesAgree = Math.abs(firstHalf.bpm - secondHalf.bpm) <= HALVES_AGREEMENT_BPM
  return (
    passes(full, FULL_SUBHARMONIC_LIMIT) &&
    passes(firstHalf, HALF_SUBHARMONIC_LIMIT) &&
    passes(secondHalf, HALF_SUBHARMONIC_LIMIT) &&
    halvesAgree
  )
}

export function unitVariance(pulses: Pulses): number[][] | null {
  const spreads = pulses.map((row) => standardDeviation(row))
  if (!spreads.every((value) => value > 0)) {
    return null
  }
  return pulses.map((row, region) => {
    const centre = mean(row)
    return row.map((value) => (value - centre) / spreads[region])
  })
}

export function splitHalves(pulses: Pulses): [number[][], number[][]] {
  const count = pulses[0]?.length ?? 0
  const firstCount = Math.ceil(count / 2)
  return [pulses.map((row) => row.slice(0, firstCount)), pulses.map((row) => row.slice(firstCount))]
}

function inBand(freqHz: number): boolean {
  return freqHz >= SEARCH_LOW_HZ && freqHz <= SEARCH_HIGH_HZ
}

function bandPeakIndex(freqsHz: Float64Array, values: Float64Array): number {
  let best = -1
  for (let index = 0; index < freqsHz.length; index += 1) {
    if (inBand(freqsHz[index]) && (best === -1 || values[index] > values[best])) {
      best = index
    }
  }
  return best
}

export function crossFftSize(fsHz: number): number {
  return 2 ** Math.max(0, Math.ceil(Math.log2((fsHz * 60) / FFT_GRID_BPM)))
}

function fftSize(count: number, fsHz: number): number {
  const size = Math.max(count, crossFftSize(fsHz))
  if (!isPowerOfTwo(size)) {
    throw new PulseError(
      "BAD_WINDOW",
      `The browser spectrum takes at most ${crossFftSize(fsHz)} samples per region, got ${count}.`,
      "Pass a shorter window of region pulses.",
    )
  }
  return size
}

function hann(count: number): Float64Array {
  if (count === 1) {
    return Float64Array.of(1)
  }
  return Float64Array.from({ length: count }, (_, index) => 0.5 + 0.5 * Math.cos((Math.PI * (1 - count + 2 * index)) / (count - 1)))
}

export type RegionSpectra = { freqsHz: Float64Array; spectra: Spectrum[] }

export function regionSpectra(pulses: Pulses, fsHz: number): RegionSpectra {
  const count = pulses[0].length
  const size = fftSize(count, fsHz)
  const window = hann(count)
  const spectra = pulses.map((row) => {
    const centre = mean(row)
    return realSpectrum(
      row.map((value, index) => (value - centre) * window[index]),
      size,
    )
  })
  const bins = size / 2 + 1
  const step = 1 / (size * (1 / fsHz))
  const freqsHz = Float64Array.from({ length: bins }, (_, index) => index * step)
  return { freqsHz, spectra }
}

export function crossSpectrum(pulses: Pulses, fsHz: number): CrossSpectrum {
  const { freqsHz, spectra } = regionSpectra(pulses, fsHz)
  const bins = freqsHz.length
  const cross = new Float64Array(bins)
  for (let first = 0; first < spectra.length; first += 1) {
    for (let second = first + 1; second < spectra.length; second += 1) {
      const left = spectra[first]
      const right = spectra[second]
      for (let index = 0; index < bins; index += 1) {
        cross[index] += left.re[index] * right.re[index] + left.im[index] * right.im[index]
      }
    }
  }
  for (let index = 0; index < bins; index += 1) {
    cross[index] *= freqsHz[index]
  }
  const own = spectra.map(({ re, im }) => freqsHz.map((freqHz, index) => Math.hypot(re[index], im[index]) ** 2 * freqHz))
  return {
    freqsHz,
    cross,
    own,
    peakIndex: bandPeakIndex(freqsHz, cross),
    regionPeakIndices: own.map((power) => bandPeakIndex(freqsHz, power)),
  }
}

export function estimateCrossRate(pulses: Pulses, fsHz: number): CrossEstimate | null {
  checkSampleRate(fsHz)
  checkRegionPulses(pulses)
  const count = pulses[0].length
  if (pulses.length < 2 || count < 3 || fsHz <= 2 * PASS_HIGH_HZ) {
    return null
  }
  checkStoredFilterRate(fsHz, BANDPASS_FS_HZ)
  const spectrum = crossSpectrum(pulses, fsHz)
  const { freqsHz, cross, own, peakIndex } = spectrum
  if (peakIndex === -1 || !allFinite(cross) || !own.every(allFinite)) {
    return null
  }
  if (cross[peakIndex] <= 0) {
    return null
  }
  const halfWidthHz = (MAIN_LOBE_BINS * fsHz) / count
  const subharmonic = subharmonicRatio(freqsHz, cross, peakIndex, halfWidthHz, fsHz)
  if (!Number.isFinite(subharmonic)) {
    return null
  }
  return {
    bpm: parabolicPeakHz(freqsHz, cross, peakIndex) * 60,
    prominenceDb: prominenceDb(freqsHz, cross, peakIndex, halfWidthHz),
    regionBpms: own.map((power, region) => parabolicPeakHz(freqsHz, power, spectrum.regionPeakIndices[region]) * 60),
    flank: isFlankOfOutsidePeak(freqsHz, cross, [SEARCH_LOW_HZ, SEARCH_HIGH_HZ], peakIndex),
    subharmonicRatio: subharmonic,
  }
}

function subharmonicRatio(
  freqsHz: Float64Array,
  cross: Float64Array,
  peakIndex: number,
  halfWidthHz: number,
  fsHz: number,
): number {
  const halfHz = freqsHz[peakIndex] / 2
  const held: number[] = []
  for (let index = 1; index < freqsHz.length - 1; index += 1) {
    const freqHz = freqsHz[index]
    if (Math.abs(freqHz - halfHz) <= halfWidthHz && freqHz >= SUBHARMONIC_FLOOR_HZ) {
      const lobe = cross[index] > cross[index - 1] && cross[index] >= cross[index + 1]
      if (freqHz >= PASS_LOW_HZ || lobe) {
        held.push(index)
      }
    }
  }
  if (held.length === 0) {
    return 0
  }
  const indices = [...held, peakIndex]
  const gains = zeroPhaseCrossGain(
    indices.map((index) => freqsHz[index]),
    fsHz,
  )
  const corrected = indices.map((index, position) => cross[index] / gains[position])
  const peak = corrected.pop() ?? Number.NaN
  return Math.max(...corrected) / peak
}

export function parabolicPeakHz(freqsHz: Float64Array, values: Float64Array, index: number): number {
  if (index === 0 || index === values.length - 1) {
    return freqsHz[index]
  }
  const left = values[index - 1]
  const centre = values[index]
  const right = values[index + 1]
  const curvature = left - 2 * centre + right
  if (curvature >= 0) {
    return freqsHz[index]
  }
  const offset = Math.min(Math.max((0.5 * (left - right)) / curvature, -0.5), 0.5)
  return freqsHz[index] + offset * (freqsHz[1] - freqsHz[0])
}

function prominenceDb(freqsHz: Float64Array, values: Float64Array, peakIndex: number, halfWidthHz: number): number {
  const rival = strongestRival(freqsHz, values, peakIndex, halfWidthHz)
  if (rival <= 0) {
    return CLEAN_PROMINENCE_DB
  }
  return 10 * Math.log10(values[peakIndex] / rival)
}

function strongestRival(freqsHz: Float64Array, values: Float64Array, peakIndex: number, halfWidthHz: number): number {
  const peakHz = freqsHz[peakIndex]
  let rival = Number.NEGATIVE_INFINITY
  for (let index = 1; index < values.length - 1; index += 1) {
    const freqHz = freqsHz[index]
    const localMax = values[index] > values[index - 1] && values[index] >= values[index + 1]
    const outsideLobe = Math.abs(freqHz - peakHz) > halfWidthHz
    const outsideHarmonic = Math.abs(freqHz - 2 * peakHz) > halfWidthHz
    if (inBand(freqHz) && localMax && outsideLobe && outsideHarmonic) {
      rival = Math.max(rival, values[index])
    }
  }
  return rival === Number.NEGATIVE_INFINITY ? 0 : rival
}

export function gatedReading(pulses: Pulses, fsHz: number): PulseReading {
  const full = estimateCrossRate(pulses, fsHz)
  if (full === null) {
    return NO_PULSE
  }
  const [firstHalf, secondHalf] = splitHalves(pulses)
  if (isReliable(full, estimateCrossRate(firstHalf, fsHz), estimateCrossRate(secondHalf, fsHz))) {
    return { state: "ok", bpm: full.bpm, qualityDb: full.prominenceDb }
  }
  return { state: "low_quality", bpm: null, qualityDb: full.prominenceDb }
}

export const PHASE_LOCK_HALF_WIDTH_HZ = 0.12
const PHASE_LOCK_ORDER = 2
const PHASE_LOCK_EDGE_S = 2
const PHASE_LOCK_NYQUIST_SHARE = 0.95

export type PhaseLockWidths = { harmonicHalfWidthHz?: number; halfRateHalfWidthHz?: number }

function banded(samples: Pulses, fsHz: number, centreHz: number, halfWidthHz: number): number[][] {
  const highHz = Math.min(centreHz + halfWidthHz, (PHASE_LOCK_NYQUIST_SHARE * fsHz) / 2)
  return samples.map((row) => bandpassBetween(row, fsHz, centreHz - halfWidthHz, highHz, PHASE_LOCK_ORDER))
}

function phasesOf(values: readonly number[], transform: Float64Array): Float64Array {
  return transform.map((imaginary, index) => Math.atan2(imaginary, values[index]))
}

export function phaseLock(pulses: Pulses, fsHz: number, rateHz: number, widths: PhaseLockWidths = {}): number {
  const { harmonicHalfWidthHz = PHASE_LOCK_HALF_WIDTH_HZ, halfRateHalfWidthHz = PHASE_LOCK_HALF_WIDTH_HZ } = widths
  checkSampleRate(fsHz)
  checkRegionPulses(pulses)
  checkSomeRegions(pulses)
  const edge = roundHalfEven(PHASE_LOCK_EDGE_S * fsHz)
  const count = pulses[0].length
  checkMinSamples(count, 2 * edge + 1, "The rate/2 phase lock")
  const halfBand = banded(pulses, fsHz, rateHz / 2, halfRateHalfWidthHz)
  const fullBand = banded(pulses, fsHz, rateHz, harmonicHalfWidthHz)
  const kept = count - 2 * edge
  const cosines = new Float64Array(kept)
  const sines = new Float64Array(kept)
  const regionRe = new Float64Array(fullBand.length)
  const regionIm = new Float64Array(fullBand.length)
  fullBand.forEach((fullRow, region) => {
    const halfRow = halfBand[region]
    const [fullTransform, halfTransform] = hilbertPair(fullRow, halfRow)
    const full = phasesOf(fullRow, fullTransform)
    const half = phasesOf(halfRow, halfTransform)
    for (let index = 0; index < kept; index += 1) {
      const shift = full[edge + index] - 2 * half[edge + index]
      cosines[index] = Math.cos(shift)
      sines[index] = Math.sin(shift)
    }
    const [sumRe, sumIm] = complexSum(cosines, sines)
    regionRe[region] = sumRe * (1 / kept)
    regionIm[region] = sumIm * (1 / kept)
  })
  const [totalRe, totalIm] = complexSum(regionRe, regionIm)
  const scale = 1 / fullBand.length
  return Math.hypot(totalRe * scale, totalIm * scale)
}
