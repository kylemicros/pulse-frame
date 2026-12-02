import { PulseError } from "@/features/pulse/lib/pulse-errors"

export const RGB_CHANNELS = 3

function isNumberList(values: unknown): values is readonly number[] {
  return Array.isArray(values) && values.every((value) => typeof value === "number")
}

export function allFinite(values: ArrayLike<number>): boolean {
  for (let index = 0; index < values.length; index += 1) {
    if (!Number.isFinite(values[index])) {
      return false
    }
  }
  return true
}

export function checkSampleRate(fsHz: number): void {
  if (!Number.isFinite(fsHz) || fsHz <= 0) {
    throw new PulseError(
      "BAD_SAMPLE_RATE",
      `The sample rate must be a positive finite number, got ${fsHz}.`,
      "Pass a sample rate in hertz greater than zero.",
    )
  }
}

export function checkRate(rateHz: number, highestHz: number): void {
  if (!Number.isFinite(rateHz) || !(rateHz > 0 && rateHz <= highestHz)) {
    throw new PulseError(
      "BAD_RATE",
      `The pulse rate must be a positive finite number up to ${highestHz} Hz, got ${rateHz}, so it cannot set the beat spacing and the guide band.`,
      "Pass the spectral pulse rate in hertz, for example 1.2 for 72 BPM.",
    )
  }
}

export function checkBand(fsHz: number, lowHz: number, highHz: number): void {
  if (!(lowHz > 0 && lowHz < highHz && highHz < fsHz / 2)) {
    throw new PulseError(
      "BAD_BAND",
      `The band ${lowHz} to ${highHz} Hz must be finite with low below high and inside 0 to half the sample rate (${fsHz / 2} Hz).`,
      "Pass finite band edges above 0, low below high and high below half the sample rate.",
    )
  }
}

export function checkCutoff(fsHz: number, cutoffHz: number): void {
  if (!(cutoffHz > 0 && cutoffHz < fsHz / 2)) {
    throw new PulseError(
      "BAD_BAND",
      `The cutoff ${cutoffHz} Hz must be finite and inside 0 to half the sample rate (${fsHz / 2} Hz).`,
      "Pass a finite cutoff above 0 and below half the sample rate.",
    )
  }
}

export function checkStoredFilterRate(fsHz: number, storedHz: number): void {
  if (fsHz !== storedHz) {
    throw new PulseError(
      "BAD_SAMPLE_RATE",
      `The stored band-pass filter is designed for ${storedHz} Hz, got ${fsHz} Hz.`,
      `Pass a sample rate of ${storedHz} Hz, the rate the browser resamples to.`,
    )
  }
}

export function checkMinSamples(count: number, minimum: number, purpose: string): void {
  if (count < minimum) {
    throw new PulseError(
      "NOT_ENOUGH_SAMPLES",
      `${purpose} needs at least ${minimum} samples, got ${count}.`,
      "Collect more samples before calling it again.",
    )
  }
}

export function checkPositiveSeconds(name: string, seconds: number): void {
  if (!Number.isFinite(seconds) || seconds <= 0) {
    throw new PulseError(
      "BAD_WINDOW",
      `${name} must be a positive finite number of seconds, got ${seconds}.`,
      `Pass ${name} in seconds greater than zero.`,
    )
  }
}

export function checkTrackerSampleRate(fsHz: number, lowHz: number, highHz: number): void {
  const lowestHz = 2 * highHz
  if (!(fsHz > lowestHz)) {
    throw new PulseError(
      "BAD_SAMPLE_RATE",
      `The sample rate (${fsHz} Hz) must be above ${lowestHz} Hz so the ${lowHz} to ${highHz} Hz band-pass fits below half of it.`,
      `Pass a sample rate above ${lowestHz} Hz, for example 30.`,
    )
  }
}

export function checkTrackerWindows(windowS: number, minSeconds: number, floorS: number): void {
  if (!(floorS <= windowS && windowS < Number.POSITIVE_INFINITY)) {
    throw new PulseError(
      "BAD_WINDOW",
      `The window (${windowS} s) must be a finite number of seconds of at least ${floorS} s; the rate gates compare two ${floorS / 2} s halves and were measured on ${floorS} s windows.`,
      `Pass a window of at least ${floorS} s, for example ${floorS}.`,
    )
  }
  if (minSeconds !== windowS) {
    throw new PulseError(
      "BAD_WINDOW",
      `The settling time (${minSeconds} s) must equal the window (${windowS} s) so the rate gates only ever run on a full window.`,
      "Pass a settling time equal to the window, or leave both at their defaults.",
    )
  }
}

export function checkSpectrumWindow(windowS: number, fsHz: number, maxSamples: number): void {
  const samples = Math.floor(windowS * fsHz) + 1
  if (samples > maxSamples) {
    throw new PulseError(
      "BAD_WINDOW",
      `The window (${windowS} s) holds up to ${samples} samples at ${fsHz} Hz, but the browser spectrum takes at most ${maxSamples}.`,
      `Pass a window of at most ${Math.floor((maxSamples - 1) / fsHz)} s, for example 20.`,
    )
  }
}

export function checkSignal(samples: readonly number[]): void {
  if (!isNumberList(samples)) {
    throw new PulseError("BAD_VALUES", "The signal must be one list of numbers.", "Pass one value per sample.")
  }
  if (!allFinite(samples)) {
    throw new PulseError("BAD_VALUES", "Some signal values are not finite numbers.", "Pass finite signal values.")
  }
}

export function checkTimestampArray(timestampsMs: readonly number[]): void {
  if (!isNumberList(timestampsMs)) {
    throw new PulseError(
      "BAD_TIMESTAMPS",
      "The timestamps must be one list of numbers.",
      "Pass one timestamp in milliseconds per sample.",
    )
  }
  if (!allFinite(timestampsMs)) {
    throw new PulseError("BAD_TIMESTAMPS", "Some timestamps are not finite numbers.", "Pass finite timestamps in milliseconds.")
  }
}

function rowsOfChannels(values: readonly (readonly number[])[]): boolean {
  if (!Array.isArray(values) || values.length === 0) {
    return false
  }
  const [first] = values
  return (
    isNumberList(first) && first.length >= 1 && values.every((row) => isNumberList(row) && row.length === first.length)
  )
}

export function checkValueRows(values: readonly (readonly number[])[], channels: number | null): void {
  if (!rowsOfChannels(values) || (channels !== null && values[0].length !== channels)) {
    const wanted = channels === null ? "the same number of" : String(channels)
    throw new PulseError(
      "BAD_VALUES",
      `The values must be rows of ${wanted} channel values each.`,
      `Pass one row of ${wanted} channel values per sample.`,
    )
  }
  if (!values.every((row) => allFinite(row))) {
    throw new PulseError("BAD_VALUES", "Some values are not finite numbers.", "Pass finite channel values.")
  }
}

export function checkRowsMatch(timestampsMs: readonly number[], values: readonly (readonly number[])[]): void {
  if (timestampsMs.length !== values.length) {
    throw new PulseError(
      "BAD_TIMESTAMPS",
      `Got ${timestampsMs.length} timestamps for ${values.length} rows of values.`,
      "Pass exactly one timestamp per row of values.",
    )
  }
}

export function checkTimestamp(timestampMs: number): void {
  if (!Number.isFinite(timestampMs)) {
    throw new PulseError(
      "BAD_TIMESTAMPS",
      `The timestamp ${String(timestampMs)} is not one finite number, so it cannot be placed on the time axis.`,
      "Pass a single finite timestamp in milliseconds.",
    )
  }
}

export function checkRegionColour(region: string, rgb: readonly number[]): void {
  if (!isNumberList(rgb) || rgb.length !== RGB_CHANNELS || !allFinite(rgb)) {
    throw new PulseError(
      "BAD_VALUES",
      `The ${region} colour sample must hold three finite channel means.`,
      `Pass the ${region} red, green and blue means as finite numbers.`,
    )
  }
}

export function checkRegionPulses(pulses: readonly (readonly number[])[]): void {
  const rows =
    Array.isArray(pulses) &&
    pulses.length > 0 &&
    pulses.every((row) => isNumberList(row) && row.length === pulses[0].length)
  if (!rows) {
    throw new PulseError(
      "BAD_VALUES",
      "Region pulses must be one row of the same length per face region.",
      "Pass one row of pulse values per face region.",
    )
  }
  if (!pulses.every((row) => allFinite(row))) {
    throw new PulseError("BAD_VALUES", "Some region pulse values are not finite numbers.", "Pass finite pulse values.")
  }
}

export function checkSomeRegions(pulses: readonly (readonly number[])[]): void {
  if (pulses.length === 0) {
    throw new PulseError(
      "BAD_VALUES",
      "No region pulses were given, so there is nothing to measure.",
      "Pass at least one row of pulse values per face region.",
    )
  }
}

export function checkSampleFlags(sampleTimesMs: readonly number[], flags: readonly boolean[], name: string): void {
  if (!Array.isArray(flags) || flags.length !== sampleTimesMs.length) {
    throw new PulseError(
      "BAD_VALUES",
      `Got ${Array.isArray(flags) ? flags.length : 0} ${name} flags for ${sampleTimesMs.length} sample times.`,
      `Pass exactly one ${name} flag per sample time.`,
    )
  }
}

export function checkRegionWeights(weights: readonly number[], regions: number): void {
  if (!isNumberList(weights) || weights.length !== regions) {
    throw new PulseError(
      "BAD_VALUES",
      `Region weights must hold one number for each of the ${regions} regions.`,
      "Pass one weight per face region.",
    )
  }
  if (!allFinite(weights) || weights.some((weight) => weight < 0)) {
    throw new PulseError(
      "BAD_VALUES",
      "Some region weights are negative or not finite numbers.",
      "Pass finite region weights of zero or more.",
    )
  }
  if (!weights.some((weight) => weight > 0)) {
    throw new PulseError(
      "BAD_VALUES",
      "Every region weight is zero, so no region can carry the pulse.",
      "Give at least one face region a weight above zero.",
    )
  }
}

export function checkRegionSnrs(snrsDb: readonly number[]): void {
  if (!isNumberList(snrsDb) || snrsDb.length === 0) {
    throw new PulseError("BAD_VALUES", "Region SNRs must hold one number per face region.", "Pass one SNR in dB per face region.")
  }
  if (snrsDb.some((snrDb) => Number.isNaN(snrDb))) {
    throw new PulseError(
      "BAD_VALUES",
      "Some region SNRs are not numbers.",
      "Pass an SNR in dB, or plus or minus infinity, for each face region.",
    )
  }
}
