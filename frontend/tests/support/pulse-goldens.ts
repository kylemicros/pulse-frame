import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { FRONTEND_ROOT } from './built-preview';
import type { PatchName } from './mock-backend';

export type Rgb = [number, number, number];
export type Matrix = number[][];
export type WavePoint = [number, number];
export type PulseState = 'acquiring' | 'ok' | 'low_quality';

export type GoldenReading = { state: PulseState; bpm: number | null; qualityDb: number | null };

export type GoldenGates = { regionsAgree: boolean; prominent: boolean; notFlank: boolean; unambiguous: boolean };

export type GoldenEstimate = {
  bpm: number;
  prominenceDb: number;
  regionBpms: number[];
  flank: boolean;
  subharmonicRatio: number;
  subharmonicLimit: number;
  gates: GoldenGates;
  passes: boolean;
};

export type GoldenSpectrum = {
  nFft: number;
  peakIndex: number;
  peakFreqHz: number;
  crossAroundPeak: number[];
  regionPeakIndices: number[];
  regionPowerAroundPeaks: number[][];
};

export type GoldenLooks = {
  spectrum: GoldenSpectrum | null;
  full: GoldenEstimate | null;
  firstHalf: GoldenEstimate | null;
  secondHalf: GoldenEstimate | null;
  halvesSamples: [number, number];
  reliable: boolean;
  reading: GoldenReading;
};

export type GoldenWindow = GoldenLooks & { case: string; frames: [number, number] };

export type GoldenGate = GoldenLooks & { name: string; fsHz: number; pulses: Matrix };

export type GoldenChain = GoldenWindow & {
  gridMs: number[];
  resampled: Matrix;
  pos: Matrix;
  filtered: Matrix;
  unitVariance: Matrix;
};

export type GoldenFrames = { captureMs: number[]; face: boolean[]; moved: boolean[] } & Record<PatchName, Array<Rgb | null>>;

export type GoldenUpdate = GoldenReading & {
  frame: number;
  captureMs: number;
  waveformSamples: number;
  waveform: WavePoint[] | null;
};

export type GoldenTracker = {
  name: string;
  trueBpm: number | null;
  description: string;
  frames: GoldenFrames;
  expected: { moving: boolean[]; state: PulseState[] };
  updates: GoldenUpdate[];
};

export type GoldenFault = { call: string; args: Record<string, unknown>; code: string };

export type GoldenMotionFrame = { timestampMs: number; width: number; height: number; points: number[][] };

export type GoldenMotion = {
  name: string;
  frames: GoldenMotionFrame[];
  expected: Array<{ share: number; moving: boolean }>;
};

export type PulseGoldens = {
  schema: number;
  generator: string;
  constants: {
    fsHz: number;
    windowS: number;
    minWindowS: number;
    posWindowS: number;
    updateIntervalMs: number;
    maxGapMs: number;
    readingIntervalMs: number;
    movingShareOfFaceWidth: number;
    referenceFrameMs: number;
    maxInputFps: number;
  };
  filter: {
    fsHz: number;
    lowHz: number;
    highHz: number;
    order: number;
    sos: Matrix;
    padlen: number;
    gain: { freqsHz: number[]; values: number[] };
    fftBinGain: { nFft: number; bins: number[]; freqsHz: number[]; values: number[] };
  };
  stages: {
    resample: Array<{ timestampsMs: number[]; values: Matrix; fsHz: number; gridMs: number[]; resampled: Matrix }>;
    pos: Array<{ rgb: Matrix; fsHz: number; windowS: number; pulse: number[] }>;
    bandpass: Array<{ input: number[]; output: number[] }>;
    unitVariance: Array<{ input: Matrix; output: Matrix | null }>;
    chain: GoldenChain;
    windows: GoldenWindow[];
  };
  gates: GoldenGate[];
  faults: GoldenFault[];
  motion: GoldenMotion[];
  tracker: GoldenTracker[];
};

const BACKEND_ROOT = join(FRONTEND_ROOT, '..', 'backend');

const FIXTURES = join(BACKEND_ROOT, 'tests', 'fixtures');

export const GOLDENS_PATH = join(FIXTURES, 'pulse_goldens.json');

export const CLIP_GOLDEN_PATH = join(FIXTURES, 'pulse_clip_golden.json');

const CLIP_GOLDEN_NAME = 'fake_camera_clip';

type TrackerPart = { name: string; frames: string[]; updates: string };

type GoldenParts = { stages?: string; gates?: string[]; tracker: TrackerPart[] };

type FramesPart = { name: string; firstFrame: number; frames: Record<string, unknown[]> };

type UpdatesPart = Omit<GoldenTracker, 'frames'>;

function readPart<T>(name: string): T {
  const path = join(FIXTURES, name);
  expect(existsSync(path), `golden part ${path}`).toBe(true);
  return JSON.parse(readFileSync(path, 'utf8')) as T;
}

function assembledTracker(part: TrackerPart): GoldenTracker {
  const columns: Record<string, unknown[]> = {};
  let count = 0;
  for (const name of part.frames) {
    const slice = readPart<FramesPart>(name);
    expect(slice.name, `${name} belongs to ${part.name}`).toBe(part.name);
    expect(slice.firstFrame, `${name} starts where the previous part ended`).toBe(count);
    for (const [column, values] of Object.entries(slice.frames)) {
      columns[column] = [...(columns[column] ?? []), ...values];
    }
    count += slice.frames.captureMs.length;
  }
  const updates = readPart<UpdatesPart>(part.updates);
  expect(updates.name, `${part.updates} belongs to ${part.name}`).toBe(part.name);
  return { ...updates, frames: columns as GoldenFrames };
}

function readGoldens(path: string): { index: Record<string, unknown>; parts: GoldenParts; tracker: GoldenTracker[] } {
  expect(existsSync(path), `golden index ${path}`).toBe(true);
  const index = JSON.parse(readFileSync(path, 'utf8')) as Record<string, unknown> & { parts: GoldenParts };
  return { index, parts: index.parts, tracker: index.parts.tracker.map(assembledTracker) };
}

function mainGoldens(): PulseGoldens {
  const { index, parts, tracker } = readGoldens(GOLDENS_PATH);
  return {
    ...(index as Omit<PulseGoldens, 'stages' | 'gates' | 'tracker'>),
    stages: readPart<PulseGoldens['stages']>(parts.stages ?? ''),
    gates: (parts.gates ?? []).map((name) => readPart<GoldenGate>(name)),
    tracker,
  };
}

export const PULSE_GOLDENS: PulseGoldens = mainGoldens();

export function clipGolden(): GoldenTracker {
  const found = readGoldens(CLIP_GOLDEN_PATH).tracker.find((golden) => golden.name === CLIP_GOLDEN_NAME);
  expect(found, `tracker entry ${CLIP_GOLDEN_NAME} in ${CLIP_GOLDEN_PATH}`).toBeDefined();
  return found as GoldenTracker;
}

export const PULSE_MODULES = {
  resample: '/src/features/pulse/lib/resample.ts',
  pos: '/src/features/pulse/lib/pos.ts',
  filters: '/src/features/pulse/lib/filters.ts',
  cross: '/src/features/pulse/lib/cross.ts',
  tracker: '/src/features/pulse/lib/pulse-tracker.ts',
  feed: '/src/features/pulse/lib/frame-feed.ts',
  motion: '/src/features/face-finder/lib/motion-gate.ts',
} as const;

export type Tolerance = { abs: number; rel: number };

const EXACT: Tolerance = { abs: 0, rel: 0 };

export const PULSE_TOLERANCES = {
  exact: EXACT,
  gridMs: EXACT,
  resampled: { abs: 1e-9, rel: 0 },
  pos: { abs: 1e-9, rel: 0 },
  filtered: { abs: 1e-9, rel: 0 },
  unitVariance: { abs: 1e-8, rel: 0 },
  gain: { abs: 1e-15, rel: 1e-9 },
  spectrum: { abs: 0, rel: 1e-8 },
  estimate: { abs: 1e-6, rel: 0 },
  bpm: { abs: 1e-6, rel: 0 },
  qualityDb: { abs: 1e-6, rel: 0 },
  waveform: { abs: 1e-6, rel: 0 },
  motionShare: { abs: 0, rel: 1e-12 },
} satisfies Record<string, Tolerance>;

const POS_PEAK_SHARE = 1e-6;

export function posBound(expectedRow: number[]): Tolerance {
  const peak = Math.max(0, ...expectedRow.map((value) => Math.abs(value)));
  return { abs: Math.min(PULSE_TOLERANCES.pos.abs, POS_PEAK_SHARE * peak), rel: 0 };
}

export function isClose(expected: number, actual: number, tolerance: Tolerance): boolean {
  if (expected === actual) {
    return true;
  }
  if (!Number.isFinite(expected) || !Number.isFinite(actual)) {
    return false;
  }
  const allowed = Math.max(tolerance.abs, tolerance.rel * Math.max(Math.abs(expected), Math.abs(actual)));
  return Math.abs(expected - actual) <= allowed;
}

export function mismatches(expected: unknown, actual: unknown, tolerance: Tolerance, path = '$'): string[] {
  if (typeof expected === 'number' && typeof actual === 'number') {
    return isClose(expected, actual, tolerance) ? [] : [`${path}: expected ${expected}, got ${actual}`];
  }
  if (Array.isArray(expected) && Array.isArray(actual)) {
    if (expected.length !== actual.length) {
      return [`${path}: expected length ${expected.length}, got ${actual.length}`];
    }
    return expected.flatMap((item, index) => mismatches(item, actual[index], tolerance, `${path}[${index}]`));
  }
  if (expected === actual) {
    return [];
  }
  return [`${path}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`];
}

const SHOWN_MISMATCHES = 5;

export function expectClose(expected: unknown, actual: unknown, tolerance: Tolerance, what: string): void {
  const found = mismatches(expected, actual, tolerance);
  expect(found.slice(0, SHOWN_MISMATCHES), `${what}: ${found.length} values outside the bound`).toEqual([]);
}

const ENCODED_NUMBERS: Record<string, number> = { NaN: Number.NaN, Infinity: Number.POSITIVE_INFINITY };

export function decodedArgs(value: unknown): unknown {
  if (typeof value === 'string' && value in ENCODED_NUMBERS) {
    return ENCODED_NUMBERS[value];
  }
  if (Array.isArray(value)) {
    return value.map(decodedArgs);
  }
  if (typeof value === 'object' && value !== null) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, decodedArgs(item)]));
  }
  return value;
}

export function trackerCase(name: string): GoldenTracker {
  const found = PULSE_GOLDENS.tracker.find((golden) => golden.name === name);
  expect(found, `tracker golden ${name}`).toBeDefined();
  return found as GoldenTracker;
}

export function windowFrames(golden: GoldenWindow): { timestampsMs: number[]; colours: Matrix } {
  const source = trackerCase(golden.case).frames;
  const [first, last] = golden.frames;
  const indices = Array.from({ length: last - first + 1 }, (_, offset) => first + offset);
  return {
    timestampsMs: indices.map((index) => source.captureMs[index]),
    colours: indices.map((index) => (['forehead', 'left_cheek', 'right_cheek'] as const).flatMap((name) => source[name][index] ?? [])),
  };
}

export function percentile(values: number[], share: number): number {
  const sorted = values.toSorted((left, right) => left - right);
  const at = Math.min(sorted.length - 1, Math.max(0, Math.ceil(share * sorted.length) - 1));
  return sorted[at];
}
