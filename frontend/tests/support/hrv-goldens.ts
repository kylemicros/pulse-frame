import { join } from 'node:path';
import { type Browser, expect, type Page, type TestInfo } from '@playwright/test';
import { decodedArgs, EXACT, FIXTURES, isClose, readIndex, readPart, type Tolerance } from './golden-parts';
import { type Hrv, PATCH_NAMES, type PatchName } from './mock-backend';
import { collectPageErrors } from './page-helpers';

export type Rgb = [number, number, number];
export type Matrix = number[][];
export type Complex = [number, number];
export type IntervalRow = [number, number, string];
export type CheckRow = [number, number, boolean];
export type HrvReply = { type: 'hrv'; t: number } & Hrv;

export type HrvConstants = {
  fsHz: number;
  readingIntervalMs: number;
  updateIntervalMs: number;
  maxGapMs: number;
  countedAfterMs: number;
  lockSpanMs: number;
  lockBufferMs: number;
  analysisMs: number;
  doubledLockLimit: number;
  lockHarmonicHalfWidthHz: number;
  lockHalfRateHalfWidthHz: number;
  resamples: number;
  rangeSeed: number;
  bpmPlaces: number;
} & Record<string, number | number[]>;

export type HrvFault = { call: string; args: Record<string, unknown>; code: string };

type CaseEntry = {
  name: string;
  description: string;
  truth: { bpm: number; sdnnMs: number; rmssdMs: number } | null;
  countedFromMs: number;
  frames: string[];
  updates: string[];
};

type HrvIndex = {
  schema: number;
  generator: string;
  constants: HrvConstants;
  faults: HrvFault[];
  comparison: { c1SkipsBasis: string };
  parts: { stages: Record<string, string>; windows: string[]; cases: CaseEntry[] };
};

export type HrvDesign = {
  name: string;
  rateHz: number;
  kind: 'bandpass' | 'highpass';
  edgesHz: number[];
  order: number;
  zeros: Complex[];
  poles: Complex[];
  gain: number;
  pairedSos: Matrix;
  sos: Matrix;
};

export type GoldenSegment = {
  firstMs: number;
  lastMs: number;
  beatsMs: number[];
  periodMs: number;
  snrDb: number;
  doubled: boolean;
  unverified: boolean;
  regionSnrsDb: number[];
  heldBeatsMs: number[];
};

export type GoldenSummary = {
  bpm: number | null;
  rmssdMs: number | null;
  sdnnMs: number | null;
  count: number;
  acceptedPercent: number | null;
  sdnnMinutes: number[];
  bpmLow: number | null;
  bpmHigh: number | null;
  basis: string;
};

export type GoldenNoReading = { code: string; why: string | null; clearPercent: number | null } | null;

export type CheckRun = { firstMs: number; stepMs: number; count: number; snrCycleDb: number[]; doubled: boolean };

export type EncodedMeans = { '64ths': number[] } | { runs: Array<[Rgb, number]> };

export type EncodedFrames = {
  firstFrame: number;
  count: number;
  captureMsSteps: number[];
  noFace: number[];
  moved: number[];
  lost: Record<PatchName, number[]>;
  means: Record<PatchName, EncodedMeans>;
};

export type FrameColumns = { captureMs: number[]; face: boolean[]; moved: boolean[] } & Record<PatchName, Array<Rgb | null>>;

export type HrvStages = {
  designs: { fsHz: number; designs: HrvDesign[] };
  zeroPhase: { fsHz: number; zeroPhase: Array<{ name: string; rateHz: number; padlen: number; cases: Array<{ input: number[]; output: number[] }> }> };
  fft: { fft: Array<{ input: number[]; output: Complex[] }>; hilbert: Array<{ input: number[]; phase: number[] }> };
  hilbert: { hilbert: Array<{ length: number; multiplier: number; offset: number; phase: number[] }> };
  locks: {
    locks: Array<{
      name: string;
      fsHz: number;
      rateHz: number;
      scale: number;
      rows: Matrix;
      edge: number;
      trackerLock: number;
      trackerBlocks: boolean;
      defaultLock: number;
    }>;
  };
  peaks: {
    findPeaks: Array<{ name: string; input: number[]; distance: number; peaks: number[] }>;
    guidePeaks: Array<{ rateHz: number; fsHz: number; input: number[]; distance: number; peaks: number[] }>;
  };
  median: {
    medianFilter: Array<{ input: number[]; size: number; mode: string; median: number[]; offMedian: boolean[] }>;
    templates: Array<{ beats: Matrix; correlations: number[] }>;
  };
  tTable: { alpha: number; dfDivisor: number; firstRunCount: number; lastRunCount: number; limits: number[] };
  random: {
    seed: number;
    seedSequence: { pool: string[]; state32: string[]; state64: string[] };
    pcg64: { state: string; increment: string; raw: string[]; uint32: number[] };
    bounded: Array<{ size: number; shape: [number, number]; head: number[]; tail: number[]; sum: number; weightedSum: number }>;
    wide: Array<{ high: number; draws: number[] }>;
  };
  bootstrap: {
    resamples: number;
    percentiles: number[];
    cases: Array<{
      ibisMs: number[];
      blockLength: number;
      minuteBpm: number | null;
      range: [number, number] | null;
      meansSum?: number;
      meansFirst?: number[];
      means?: number[];
    }>;
    underFloor: { ibisMs: number[]; minuteBpm: number | null; range: null | string };
  };
  summary: {
    intervalSets: Record<string, IntervalRow[]>;
    summaries: Array<{
      name: string;
      intervalSet: string;
      newestMs: number;
      checks: CheckRun;
      earlier: { settled: number; accepted: number };
      hadReading: boolean;
      reading: { rmssdMs: number | null; sdnnMs: number | null; windowMs: number | null; acceptedCount: number | null };
      readingWithoutChecks: number | null;
      summary: GoldenSummary;
      minuteSdnns: Record<string, number>;
      acceptedPercent: number | null;
      noReading: GoldenNoReading;
    }>;
  };
  labels: {
    labels: {
      beatsMs: number[];
      sampleTimesMs: number[];
      moving: number[];
      lowQuality: number[];
      stableUntilMs: number;
      intervals: IntervalRow[];
    };
    alternation: Array<{
      starts: number[];
      ibisMs: Matrix;
      values: number[];
      mean: number;
      error: number | null;
      limit: number | null;
      swings: boolean;
    }>;
    alternationGate: Array<{ name: string; intervals: IntervalRow[]; alternates: boolean; reading: number | null }>;
  };
  boundedRejection: {
    seed: number;
    cases: Array<{ size: number; threshold: number; draws: number[]; rejected: number[]; totalRejected: number }>;
  };
  pyRounding: {
    roundOnePlace: Array<[number, number]>;
    roundWhole: Array<[number, number]>;
    floorDivision: Array<[number, number, number]>;
    sum: Array<[number[], number]>;
    rounded: Array<[number | null, number | null]>;
    replies: Array<{ summary: GoldenSummary; reply: HrvReply }>;
  };
  lockGap: {
    description: string;
    frames: EncodedFrames;
    checks: Array<{
      seconds: number;
      frames: [number, number];
      lockFrames: [number, number];
      segment: GoldenSegment;
      rateHz: number;
      holdsTrueRate: boolean;
      lock: number | null;
    }>;
  };
};

export type HrvWindow = {
  name: string;
  case: string;
  frames: [number, number];
  lockFrames: [number, number];
  fsHz: number;
  gridMs: [number, number, number];
  firstRateHz: number;
  agreeing: boolean[];
  rateHz: number;
  halfInSearch: boolean;
  doubled: boolean;
  subharmonicRatio: number | null;
  snrDb: number;
  regionSnrsDb: number[];
  weights: number[];
  shares: number[];
  beatBandEdgeHz: number;
  timingPulse: number[];
  guidePeaks: number[];
  midpointsMs: number[];
  matches: boolean[];
  beatsMs: number[];
  holdsTrueRate: boolean;
  lock: number | null;
  segments: GoldenSegment[];
};

export type HrvUpdate = {
  frame: number;
  captureMs: number;
  reply: HrvReply;
  summary: GoldenSummary;
  noReading: GoldenNoReading;
  hadReading: boolean;
  intervals: IntervalRow[];
  checks: CheckRow[];
};

export type HrvCase = {
  name: string;
  description: string;
  countedFromMs: number;
  frames: FrameColumns;
  updates: HrvUpdate[];
};

type ListChange<T> = { dropped: number; kept: number; added: T[] };

type StoredUpdate = Omit<HrvUpdate, 'intervals' | 'checks'> & { intervals: ListChange<IntervalRow>; checks: ListChange<CheckRow> };

type FramesPart = EncodedFrames & { name: string };

type UpdatesPart = { name: string; firstUpdate: number; updates: StoredUpdate[] };

export const HRV_GOLDENS_PATH = join(FIXTURES, 'hrv_goldens.json');

export const HRV_GOLDENS = readIndex<HrvIndex>(HRV_GOLDENS_PATH);

export const HRV_FAULTS: HrvFault[] = HRV_GOLDENS.faults;

export const HRV_CONSTANTS: HrvConstants = HRV_GOLDENS.constants;

export const C1_SKIPS_BASIS = HRV_GOLDENS.comparison.c1SkipsBasis;

export const HRV_CASE_NAMES: string[] = HRV_GOLDENS.parts.cases.map((entry) => entry.name);

export const HRV_WINDOW_FILES: string[] = HRV_GOLDENS.parts.windows;

export const HRV_MODULES = {
  butter: '/src/features/pulse/lib/butter.ts',
  filters: '/src/features/pulse/lib/filters.ts',
  fft: '/src/features/pulse/lib/fft.ts',
  cross: '/src/features/pulse/lib/cross.ts',
  peaks: '/src/features/pulse/lib/peaks.ts',
  median: '/src/features/pulse/lib/median-filter.ts',
  random: '/src/features/pulse/lib/random.ts',
  stats: '/src/features/pulse/lib/stats.ts',
  beats: '/src/features/pulse/lib/beats.ts',
  hrv: '/src/features/pulse/lib/hrv.ts',
  summary: '/src/features/pulse/lib/summary.ts',
  bpmRange: '/src/features/pulse/lib/bpm-range.ts',
  live: '/src/features/pulse/lib/live-hrv.ts',
  feed: '/src/features/pulse/lib/frame-feed.ts',
} as const;

export const HRV_READING_EVENT = 'pulse-frame:hrv-reading';

export const HRV_FAILED_EVENT = 'pulse-frame:hrv-failed';

export const HRV_REPLY_KEYS = [
  'basis',
  'bpm_high',
  'bpm_low',
  'clear_percent',
  'minute_bpm',
  'minute_count',
  'no_reading',
  'rmssd_ms',
  'sdnn_ms',
  't',
  'type',
  'why',
];

const SLICE_B_ESTIMATE_BPM = 1e-6;

export const HRV_TOLERANCES = {
  exact: EXACT,
  beatMs: { abs: 1e-6, rel: 0 },
  snrDb: { abs: 1e-7, rel: 0 },
  minuteBpm: { abs: 1e-8, rel: 0 },
  hrvMs: { abs: 1e-7, rel: 0 },
  weights: { abs: 0, rel: 1e-7 },
  sections: { abs: 1e-10, rel: 0 },
  lock: { abs: 1e-10, rel: 0 },
  correlation: { abs: 1e-10, rel: 0 },
  meansMs: { abs: 1e-9, rel: 0 },
  rateHz: { abs: SLICE_B_ESTIMATE_BPM / 60, rel: 0 },
  subharmonicRatio: { abs: SLICE_B_ESTIMATE_BPM, rel: 0 },
} satisfies Record<string, Tolerance>;

export const PEAK_SHARES = { timingPulse: 1e-9, zeroPhase: 1e-11, fft: 1e-12 } as const;

export const PHASE_BOUND_RAD = 1e-10;

export function peakBound(values: number[], share: number): Tolerance {
  const peak = Math.max(0, ...values.map((value) => Math.abs(value)));
  return { abs: share * peak, rel: 0 };
}

export function wrappedPhaseMismatches(expected: number[], actual: number[], what: string): string[] {
  if (expected.length !== actual.length) {
    return [`${what}: expected ${expected.length} phases, got ${actual.length}`];
  }
  return expected.flatMap((phase, index) => {
    const turned = actual[index] - phase;
    const wrapped = Math.abs(Math.atan2(Math.sin(turned), Math.cos(turned)));
    return wrapped <= PHASE_BOUND_RAD ? [] : [`${what}[${index}]: expected ${phase}, got ${actual[index]}`];
  });
}

const stageCache = new Map<string, unknown>();

export function hrvStage<K extends keyof HrvStages>(name: K): HrvStages[K] {
  const file = HRV_GOLDENS.parts.stages[name];
  expect(file, `stage golden ${name} in the index`).toBeDefined();
  if (!stageCache.has(name)) {
    stageCache.set(name, decodedArgs(readPart<unknown>(file)));
  }
  return stageCache.get(name) as HrvStages[K];
}

export function hrvWindows(): HrvWindow[] {
  return HRV_WINDOW_FILES.map((file) => decodedArgs(readPart<unknown>(file)) as HrvWindow);
}

const MEANS_SCALE = 64;

function decodedMeans(encoded: EncodedMeans, count: number, what: string): Rgb[] {
  let rows: Rgb[];
  if ('64ths' in encoded) {
    const deltas = encoded['64ths'];
    const running = [0, 0, 0];
    rows = [];
    for (let at = 0; at < deltas.length; at += 3) {
      running[0] += deltas[at];
      running[1] += deltas[at + 1];
      running[2] += deltas[at + 2];
      rows.push([running[0] / MEANS_SCALE, running[1] / MEANS_SCALE, running[2] / MEANS_SCALE]);
    }
  } else {
    rows = encoded.runs.flatMap(([row, repeat]) => Array.from({ length: repeat }, (): Rgb => [row[0], row[1], row[2]]));
  }
  expect(rows.length, `${what} mean rows`).toBe(count);
  return rows;
}

export function decodedFrames(chunk: EncodedFrames): FrameColumns {
  const noFace = new Set(chunk.noFace);
  const moved = new Set(chunk.moved);
  let time = 0;
  const captureMs = chunk.captureMsSteps.map((step) => {
    time += step;
    return time;
  });
  expect(captureMs.length, 'capture times in the frames part').toBe(chunk.count);
  const indices = Array.from({ length: chunk.count }, (_, index) => index);
  const regions = Object.fromEntries(
    PATCH_NAMES.map((name) => {
      const lost = new Set(chunk.lost[name]);
      const rows = decodedMeans(chunk.means[name], chunk.count - lost.size, name);
      let next = 0;
      return [
        name,
        indices.map((index) => {
          if (lost.has(index)) {
            return null;
          }
          next += 1;
          return rows[next - 1];
        }),
      ];
    }),
  ) as Record<PatchName, Array<Rgb | null>>;
  return {
    captureMs,
    face: indices.map((index) => !noFace.has(index)),
    moved: indices.map((index) => moved.has(index)),
    ...regions,
  };
}

function appliedChange<T>(previous: T[], change: ListChange<T>): T[] {
  return [...previous.slice(change.dropped, change.dropped + change.kept), ...change.added];
}

function assembledCase(entry: CaseEntry): HrvCase {
  const columns: FrameColumns = { captureMs: [], face: [], moved: [], forehead: [], left_cheek: [], right_cheek: [] };
  for (const file of entry.frames) {
    const part = readPart<FramesPart>(file);
    expect(part.name, `${file} belongs to ${entry.name}`).toBe(entry.name);
    expect(part.firstFrame, `${file} starts where the previous part ended`).toBe(columns.captureMs.length);
    const slice = decodedFrames(part);
    columns.captureMs.push(...slice.captureMs);
    columns.face.push(...slice.face);
    columns.moved.push(...slice.moved);
    for (const name of PATCH_NAMES) {
      columns[name].push(...slice[name]);
    }
  }
  const stored: StoredUpdate[] = [];
  for (const file of entry.updates) {
    const part = readPart<UpdatesPart>(file);
    expect(part.name, `${file} belongs to ${entry.name}`).toBe(entry.name);
    expect(part.firstUpdate, `${file} starts where the previous part ended`).toBe(stored.length);
    stored.push(...(decodedArgs(part.updates) as StoredUpdate[]));
  }
  let intervals: IntervalRow[] = [];
  let checks: CheckRow[] = [];
  const updates = stored.map((update): HrvUpdate => {
    intervals = appliedChange(intervals, update.intervals);
    checks = appliedChange(checks, update.checks);
    return { ...update, intervals, checks };
  });
  expect(
    updates.filter((update) => update.reply.t !== columns.captureMs[update.frame] || update.captureMs !== update.reply.t),
    `${entry.name} updates sit on their frames`,
  ).toEqual([]);
  return { name: entry.name, description: entry.description, countedFromMs: entry.countedFromMs, frames: columns, updates };
}

const caseCache = new Map<string, HrvCase>();

export function hrvCase(name: string): HrvCase {
  const entry = HRV_GOLDENS.parts.cases.find((item) => item.name === name);
  expect(entry, `case golden ${name}`).toBeDefined();
  if (!caseCache.has(name)) {
    caseCache.set(name, assembledCase(entry as CaseEntry));
  }
  return caseCache.get(name) as HrvCase;
}

export const HRV_CLIP_GOLDEN_PATH = join(FIXTURES, 'hrv_clip_golden.json');

export const HRV_CLIP_NAME = 'fake_camera_clip';

export function hrvClipCase(): HrvCase {
  const entry = readIndex<{ parts: { cases: CaseEntry[] } }>(HRV_CLIP_GOLDEN_PATH).parts.cases.find((item) => item.name === HRV_CLIP_NAME);
  expect(entry, `case entry ${HRV_CLIP_NAME} in ${HRV_CLIP_GOLDEN_PATH}`).toBeDefined();
  return assembledCase(entry as CaseEntry);
}

export function sampledFrames(frames: FrameColumns): number[] {
  const sampled: number[] = [];
  let newestMs = Number.NEGATIVE_INFINITY;
  frames.captureMs.forEach((captureMs, index) => {
    if (PATCH_NAMES.some((name) => frames[name][index] === null) || captureMs <= newestMs) {
      return;
    }
    newestMs = captureMs;
    sampled.push(index);
  });
  return sampled;
}

export type WindowRows = { timesMs: number[]; colours: Matrix };

export function windowRows(frames: FrameColumns, [first, last]: [number, number]): WindowRows {
  const indices = sampledFrames(frames).filter((index) => index >= first && index <= last);
  expect(indices[0], 'the window starts on a sampled frame').toBe(first);
  expect(indices.at(-1), 'the window ends on a sampled frame').toBe(last);
  return {
    timesMs: indices.map((index) => frames.captureMs[index]),
    colours: indices.map((index) => PATCH_NAMES.flatMap((name) => frames[name][index] ?? [])),
  };
}

export function checkRows(run: CheckRun): CheckRow[] {
  return Array.from({ length: run.count }, (_, index): CheckRow => [
    run.firstMs + index * run.stepMs,
    run.snrCycleDb[index % run.snrCycleDb.length],
    run.doubled,
  ]);
}

export function intervalMismatches(expected: IntervalRow[], actual: IntervalRow[], tolerance: Tolerance, what: string): string[] {
  if (expected.length !== actual.length) {
    return [`${what}: expected ${expected.length} intervals, got ${actual.length}`];
  }
  return expected.flatMap(([start, end, flag], index) => {
    const [foundStart, foundEnd, foundFlag] = actual[index];
    const timesOff = !isClose(start, foundStart, tolerance) || !isClose(end, foundEnd, tolerance);
    return timesOff || flag !== foundFlag
      ? [`${what}[${index}]: expected ${JSON.stringify([start, end, flag])}, got ${JSON.stringify(actual[index])}`]
      : [];
  });
}

export function checkMismatches(expected: CheckRow[], actual: CheckRow[], tolerance: Tolerance, what: string): string[] {
  if (expected.length !== actual.length) {
    return [`${what}: expected ${expected.length} window checks, got ${actual.length}`];
  }
  return expected.flatMap(([tMs, snrDb, doubled], index) => {
    const [foundT, foundSnr, foundDoubled] = actual[index];
    return tMs !== foundT || !isClose(snrDb, foundSnr, tolerance) || doubled !== foundDoubled
      ? [`${what}[${index}]: expected ${JSON.stringify([tMs, String(snrDb), doubled])}, got ${JSON.stringify([foundT, String(foundSnr), foundDoubled])}`]
      : [];
  });
}

export type ModulePage = { page: Page; errors: string[] };

export async function openModulePage(browser: Browser, testInfo: TestInfo): Promise<ModulePage> {
  const page = await browser.newPage({ baseURL: testInfo.project.use.baseURL });
  const errors = collectPageErrors(page);
  await page.goto(HRV_MODULES.stats);
  return { page, errors };
}

export async function closeModulePage({ page, errors }: ModulePage): Promise<void> {
  await page.close();
  expect(errors, 'page errors on the shared module page').toEqual([]);
}
