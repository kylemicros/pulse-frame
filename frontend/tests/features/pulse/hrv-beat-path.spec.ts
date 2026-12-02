import { expect, type Page, test } from '@playwright/test';
import { mismatches } from '../../support/golden-parts';
import {
  decodedFrames,
  type GoldenSegment,
  HRV_CONSTANTS,
  HRV_MODULES,
  HRV_TOLERANCES,
  hrvCase,
  hrvStage,
  hrvWindows,
  type HrvWindow,
  closeModulePage,
  type ModulePage,
  openModulePage,
  peakBound,
  PEAK_SHARES,
  windowRows,
  type WindowRows,
} from '../../support/hrv-goldens';

type BrowserWindow = Omit<HrvWindow, 'name' | 'case' | 'frames' | 'lockFrames' | 'fsHz'>;

type LockInputs = { analysis: WindowRows; lock: WindowRows; rateHz: number };

type BrowserLockCheck = { segment: GoldenSegment | null; holdsTrueRate: boolean; lock: number | null };

const SHOWN_PER_WINDOW = 5;

const LOCK_SETTINGS = {
  fsHz: HRV_CONSTANTS.fsHz,
  lockSpanMs: HRV_CONSTANTS.lockSpanMs,
  widths: {
    harmonicHalfWidthHz: HRV_CONSTANTS.lockHarmonicHalfWidthHz,
    halfRateHalfWidthHz: HRV_CONSTANTS.lockHalfRateHalfWidthHz,
  },
};

function runWindow(page: Page, analysis: WindowRows, lock: WindowRows): Promise<BrowserWindow | null> {
  return page.evaluate(
    async ({ modules, rows, lockRows, settings }) => {
      const beats = await import(modules.beats);
      const hrv = await import(modules.hrv);
      const cross = await import(modules.cross);
      const stats = await import(modules.stats);
      const fsHz = settings.fsHz;
      const minuteLock = (times: number[], colours: number[][], rateHz: number): number | null => {
        const newestMs = times.at(-1) ?? Number.NaN;
        if (newestMs - times[0] < settings.lockSpanMs) {
          return null;
        }
        const inside = times.map((time) => time >= newestMs - settings.lockSpanMs);
        const pulses = hrv.regionPulses(
          times.filter((_, index) => inside[index]),
          colours.filter((_, index) => inside[index]),
          fsHz,
        );
        if (pulses === null) {
          return null;
        }
        return cross.phaseLock(hrv.agreeingRegions(pulses.regions, rateHz, fsHz), fsHz, rateHz, settings.widths);
      };
      const pulses = hrv.regionPulses(rows.timesMs, rows.colours, fsHz);
      if (pulses === null) {
        return null;
      }
      const grid = Array.from(pulses.gridMs as ArrayLike<number>);
      const regions: number[][] = pulses.regions.map((row: ArrayLike<number>) => Array.from(row));
      const firstRateHz: number = hrv.beatRateHz(regions, fsHz);
      const agreeing = Array.from(hrv.agreeingMask(regions, firstRateHz, fsHz) as ArrayLike<boolean>);
      const kept = regions.filter((_, index) => agreeing[index]);
      const guess = hrv.rateWithEstimate(kept, fsHz);
      const rateHz: number = guess.rateHz;
      const regionSnrsDb = Array.from(beats.regionSnrsDb(regions, firstRateHz, fsHz) as ArrayLike<number>);
      const weights = Array.from(beats.regionWeights(regionSnrsDb) as ArrayLike<number>);
      const shares = Array.from(hrv.keptShares(weights, agreeing) as ArrayLike<number>);
      const timingPulse = Array.from(beats.timingPulse(kept, shares, rateHz, fsHz) as ArrayLike<number>);
      const centre: number = stats.mean(timingPulse);
      const blood = timingPulse.map((value) => centre - value);
      const period = fsHz / rateHz;
      const guidePeaks = Array.from(beats.guidePeaks(beats.rateBand(blood, rateHz, fsHz), rateHz, fsHz) as ArrayLike<number>);
      const midpointsMs = Array.from(beats.upstrokeMidpoints(grid, blood, guidePeaks, period) as ArrayLike<number>);
      const segments: Array<Record<string, ArrayLike<number> | number | boolean>> = hrv.segmentBeats(rows.timesMs, rows.colours, fsHz, weights);
      return {
        gridMs: [grid[0], grid.at(-1) ?? Number.NaN, grid.length] as [number, number, number],
        firstRateHz,
        agreeing,
        rateHz,
        halfInSearch: guess.halfInSearch as boolean,
        doubled: guess.doubled as boolean,
        subharmonicRatio: guess.estimate === null ? null : (guess.estimate.subharmonicRatio as number),
        snrDb: beats.crossRegionSnrDb(kept, rateHz, fsHz) as number,
        regionSnrsDb,
        weights,
        shares,
        beatBandEdgeHz: beats.beatBandEdgeHz(rateHz) as number,
        timingPulse,
        guidePeaks,
        midpointsMs,
        matches: Array.from(beats.matchesTemplate(grid, blood, midpointsMs, period) as ArrayLike<boolean>),
        beatsMs: Array.from(beats.rateGuidedBeats(grid, timingPulse, rateHz, fsHz) as ArrayLike<number>),
        holdsTrueRate: hrv.holdsTrueRate(lockRows.timesMs, lockRows.colours, rateHz, fsHz) as boolean,
        lock: minuteLock(lockRows.timesMs, lockRows.colours, rateHz),
        segments: segments.map((segment) => ({
          firstMs: segment.firstMs as number,
          lastMs: segment.lastMs as number,
          beatsMs: Array.from(segment.beatsMs as ArrayLike<number>),
          periodMs: segment.periodMs as number,
          snrDb: segment.snrDb as number,
          doubled: segment.doubled as boolean,
          unverified: segment.unverified as boolean,
          regionSnrsDb: Array.from(segment.regionSnrsDb as ArrayLike<number>),
          heldBeatsMs: Array.from(segment.heldBeatsMs as ArrayLike<number>),
        })),
      };
    },
    { modules: HRV_MODULES, rows: analysis, lockRows: lock, settings: LOCK_SETTINGS },
  );
}

function runLockChecks(page: Page, checks: LockInputs[]): Promise<BrowserLockCheck[]> {
  return page.evaluate(
    async ({ modules, inputs, settings }) => {
      const hrv = await import(modules.hrv);
      const cross = await import(modules.cross);
      return inputs.map(({ analysis, lock, rateHz }) => {
        const segments: Array<Record<string, unknown>> = hrv.segmentBeats(analysis.timesMs, analysis.colours, settings.fsHz);
        const last = segments.at(-1);
        const newestMs = lock.timesMs.at(-1) ?? Number.NaN;
        const inside = lock.timesMs.map((time) => time >= newestMs - settings.lockSpanMs);
        const pulses =
          newestMs - lock.timesMs[0] < settings.lockSpanMs
            ? null
            : hrv.regionPulses(
                lock.timesMs.filter((_, index) => inside[index]),
                lock.colours.filter((_, index) => inside[index]),
                settings.fsHz,
              );
        return {
          segment:
            last === undefined
              ? null
              : {
                  firstMs: last.firstMs as number,
                  lastMs: last.lastMs as number,
                  beatsMs: Array.from(last.beatsMs as ArrayLike<number>),
                  periodMs: last.periodMs as number,
                  snrDb: last.snrDb as number,
                  doubled: last.doubled as boolean,
                  unverified: last.unverified as boolean,
                  regionSnrsDb: Array.from(last.regionSnrsDb as ArrayLike<number>),
                  heldBeatsMs: Array.from(last.heldBeatsMs as ArrayLike<number>),
                },
          holdsTrueRate: hrv.holdsTrueRate(lock.timesMs, lock.colours, rateHz, settings.fsHz) as boolean,
          lock:
            pulses === null
              ? null
              : (cross.phaseLock(hrv.agreeingRegions(pulses.regions, rateHz, settings.fsHz), settings.fsHz, rateHz, settings.widths) as number),
        };
      });
    },
    { modules: HRV_MODULES, inputs: checks, settings: LOCK_SETTINGS },
  );
}

function rateOf(periodMs: number): number {
  return 1000 / periodMs;
}

function segmentMismatches(expected: GoldenSegment, actual: GoldenSegment, what: string): string[] {
  return [
    ...mismatches(
      { firstMs: expected.firstMs, lastMs: expected.lastMs, doubled: expected.doubled, unverified: expected.unverified },
      { firstMs: actual.firstMs, lastMs: actual.lastMs, doubled: actual.doubled, unverified: actual.unverified },
      HRV_TOLERANCES.exact,
      `${what} bounds and flags`,
    ),
    ...mismatches(expected.beatsMs, actual.beatsMs, HRV_TOLERANCES.beatMs, `${what} beats`),
    ...mismatches(expected.heldBeatsMs, actual.heldBeatsMs, HRV_TOLERANCES.beatMs, `${what} held beats`),
    ...mismatches(rateOf(expected.periodMs), rateOf(actual.periodMs), HRV_TOLERANCES.rateHz, `${what} rate`),
    ...mismatches(expected.snrDb, actual.snrDb, HRV_TOLERANCES.snrDb, `${what} SNR`),
    ...mismatches(expected.regionSnrsDb, actual.regionSnrsDb, HRV_TOLERANCES.snrDb, `${what} region SNRs`),
  ];
}

function windowMismatches(golden: HrvWindow, found: BrowserWindow): string[] {
  const exactFields = ['gridMs', 'agreeing', 'halfInSearch', 'doubled', 'guidePeaks', 'matches', 'holdsTrueRate'] as const;
  const segments =
    golden.segments.length === found.segments.length
      ? golden.segments.flatMap((segment, index) => segmentMismatches(segment, found.segments[index], `segment ${index}`))
      : [`segments: expected ${golden.segments.length}, got ${found.segments.length}`];
  return [
    ...exactFields.flatMap((field) => mismatches(golden[field], found[field], HRV_TOLERANCES.exact, field)),
    ...mismatches(golden.firstRateHz, found.firstRateHz, HRV_TOLERANCES.rateHz, 'firstRateHz'),
    ...mismatches(golden.rateHz, found.rateHz, HRV_TOLERANCES.rateHz, 'rateHz'),
    ...mismatches(golden.beatBandEdgeHz, found.beatBandEdgeHz, HRV_TOLERANCES.rateHz, 'beatBandEdgeHz'),
    ...mismatches(golden.subharmonicRatio, found.subharmonicRatio, HRV_TOLERANCES.subharmonicRatio, 'subharmonicRatio'),
    ...mismatches(golden.snrDb, found.snrDb, HRV_TOLERANCES.snrDb, 'snrDb'),
    ...mismatches(golden.regionSnrsDb, found.regionSnrsDb, HRV_TOLERANCES.snrDb, 'regionSnrsDb'),
    ...mismatches(golden.weights, found.weights, HRV_TOLERANCES.weights, 'weights'),
    ...mismatches(golden.shares, found.shares, HRV_TOLERANCES.weights, 'shares'),
    ...mismatches(golden.timingPulse, found.timingPulse, peakBound(golden.timingPulse, PEAK_SHARES.timingPulse), 'timingPulse'),
    ...mismatches(golden.midpointsMs, found.midpointsMs, HRV_TOLERANCES.beatMs, 'midpointsMs'),
    ...mismatches(golden.beatsMs, found.beatsMs, HRV_TOLERANCES.beatMs, 'beatsMs'),
    ...mismatches(golden.lock, found.lock, HRV_TOLERANCES.lock, 'lock'),
    ...segments,
  ];
}

test.describe('HRV beat path in the browser', () => {
  test.describe.configure({ mode: 'default' });

  let shared: ModulePage;
  let page: Page;

  test.beforeAll(async ({ browser }, testInfo) => {
    shared = await openModulePage(browser, testInfo);
    page = shared.page;
  });

  test.afterAll(async () => {
    await closeModulePage(shared);
  });

  test('times the beats of every window golden like the backend: the guess, region weights, timing pulse, guide peaks, template, lock and segments, flat_cheek included', async () => {
    const windows = hrvWindows();
    expect(windows.map((golden) => golden.name)).toEqual(
      expect.arrayContaining(['near_0db_110', 'near_5db_54', 'flat_cheek', 'blocked_110', 'released_110', 'doubled_60', 'halved_100', 'pulseless_54']),
    );

    for (const golden of windows) {
      const frames = hrvCase(golden.case).frames;
      const found = await runWindow(page, windowRows(frames, golden.frames), windowRows(frames, golden.lockFrames));
      const outside = found === null ? ['the region pulses came back flat'] : windowMismatches(golden, found);
      expect.soft(outside.slice(0, SHOWN_PER_WINDOW), `${golden.name} window: ${outside.length} values outside the bound`).toEqual([]);
    }
  });

  test('keeps a guess blocked while its minute of colours holds a 2 s gap and releases it a minute later like the backend', async () => {
    const stage = hrvStage('lockGap');
    const frames = decodedFrames(stage.frames);
    const inputs = stage.checks.map((check) => ({
      analysis: windowRows(frames, check.frames),
      lock: windowRows(frames, check.lockFrames),
      rateHz: check.rateHz,
    }));

    const found = await runLockChecks(page, inputs);

    stage.checks.forEach((check, index) => {
      const what = `the check at ${check.seconds} s`;
      const result = found[index];
      expect(result.segment, `${what} newest segment`).not.toBeNull();
      const outside = segmentMismatches(check.segment, result.segment as GoldenSegment, what);
      expect.soft(outside.slice(0, SHOWN_PER_WINDOW), `${what}: ${outside.length} values outside the bound`).toEqual([]);
      expect.soft(result.holdsTrueRate, `${what} releases the guess`).toBe(check.holdsTrueRate);
      expect.soft(mismatches(check.lock, result.lock, HRV_TOLERANCES.lock, `${what} lock`)).toEqual([]);
    });
  });
});
