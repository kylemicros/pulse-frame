import { expect, type Page, test } from '@playwright/test';
import { describeCost, expectNoMismatches, mismatches } from '../../support/golden-parts';
import {
  C1_SKIPS_BASIS,
  checkMismatches,
  type CheckRow,
  type GoldenNoReading,
  type GoldenSummary,
  HRV_CASE_NAMES,
  HRV_CONSTANTS,
  HRV_MODULES,
  HRV_READING_EVENT,
  HRV_TOLERANCES,
  hrvCase,
  type HrvCase,
  hrvClipCase,
  type HrvUpdate,
  intervalMismatches,
  type IntervalRow,
  closeModulePage,
  type ModulePage,
  openModulePage,
  sampledFrames,
} from '../../support/hrv-goldens';

type SeenEvent = { frame: number; detail: unknown };

type LiveUpdate = {
  frame: number;
  summary: GoldenSummary;
  noReading: GoldenNoReading;
  hadReading: boolean;
  intervals: IntervalRow[];
  checks: CheckRow[];
};

type CaseRun = { events: SeenEvent[]; updates: LiveUpdate[] };

type Timed = { spentMs: number; published: boolean };

const COST_CASE = 'fast_110';

function runCase(page: Page, golden: HrvCase): Promise<CaseRun> {
  return page.evaluate(
    async ({ modules, frames, eventName, intervalMs }) => {
      const { FrameFeed } = await import(modules.feed);
      const { LiveHrv } = await import(modules.live);
      const events: Array<{ frame: number; detail: unknown }> = [];
      let current = -1;
      const listen = (event: Event) => {
        events.push({ frame: current, detail: structuredClone((event as CustomEvent).detail) });
      };
      globalThis.addEventListener(eventName, listen);
      const feed = new FrameFeed();
      const live = new LiveHrv();
      const updates: LiveUpdate[] = [];
      let latched = false;
      let lastMs: number | null = null;
      frames.captureMs.forEach((captureMs, index) => {
        current = index;
        const means = { forehead: frames.forehead[index], left_cheek: frames.left_cheek[index], right_cheek: frames.right_cheek[index] };
        const moved = frames.moved[index];
        feed.frame({ captureMs, moving: moved, means });
        if (means.forehead === null || means.left_cheek === null || means.right_cheek === null) {
          latched = latched || moved;
          live.add(captureMs, null, moved);
        } else {
          live.add(captureMs, means, moved || latched);
          latched = false;
        }
        if (lastMs !== null && captureMs - lastMs < intervalMs) {
          return;
        }
        lastMs = captureMs;
        const summary = live.summary();
        const decision = live.noReading();
        updates.push({
          frame: index,
          summary: {
            bpm: summary.bpm,
            rmssdMs: summary.rmssdMs,
            sdnnMs: summary.sdnnMs,
            count: summary.count,
            acceptedPercent: summary.acceptedPercent,
            sdnnMinutes: Array.from(summary.sdnnMinutes as ArrayLike<number>),
            bpmLow: summary.bpmLow,
            bpmHigh: summary.bpmHigh,
            basis: summary.basis,
          },
          noReading: decision === null ? null : { code: decision.code, why: decision.why, clearPercent: decision.clearPercent },
          hadReading: live.hadReading,
          intervals: live.intervals().map((interval: { startMs: number; endMs: number; flag: string }) => [interval.startMs, interval.endMs, interval.flag]),
          checks: live.windowChecks().map((check: { tMs: number; snrDb: number; doubled: boolean }) => [check.tMs, check.snrDb, check.doubled]),
        });
      });
      globalThis.removeEventListener(eventName, listen);
      return { events, updates };
    },
    { modules: HRV_MODULES, frames: golden.frames, eventName: HRV_READING_EVENT, intervalMs: HRV_CONSTANTS.readingIntervalMs },
  );
}

function summaryMismatches(expected: GoldenSummary, actual: GoldenSummary, what: string): string[] {
  const { bpm, rmssdMs, sdnnMs, bpmLow, bpmHigh, ...counted } = expected;
  return [
    ...mismatches(counted, { count: actual.count, acceptedPercent: actual.acceptedPercent, sdnnMinutes: actual.sdnnMinutes, basis: actual.basis }, HRV_TOLERANCES.exact, `${what} summary counts`),
    ...mismatches([bpm, bpmLow, bpmHigh], [actual.bpm, actual.bpmLow, actual.bpmHigh], HRV_TOLERANCES.minuteBpm, `${what} minute BPM and range`),
    ...mismatches([rmssdMs, sdnnMs], [actual.rmssdMs, actual.sdnnMs], HRV_TOLERANCES.hrvMs, `${what} RMSSD and SDNN`),
  ];
}

function updateMismatches(name: string, expected: HrvUpdate, event: SeenEvent | undefined, live: LiveUpdate | undefined): string[] {
  const what = `${name} update at ${expected.captureMs} ms`;
  const shared = [
    ...intervalMismatches(expected.intervals, live?.intervals ?? [], HRV_TOLERANCES.beatMs, `${what} intervals`),
    ...checkMismatches(expected.checks, live?.checks ?? [], HRV_TOLERANCES.snrDb, `${what} window checks`),
    ...mismatches(expected.hadReading, live?.hadReading, HRV_TOLERANCES.exact, `${what} had a reading`),
  ];
  if (expected.summary.basis === C1_SKIPS_BASIS) {
    return shared;
  }
  return [
    ...mismatches(expected.reply, event?.detail, HRV_TOLERANCES.exact, `${what} comparison event`),
    ...(live === undefined ? [`${what}: no summary`] : summaryMismatches(expected.summary, live.summary, what)),
    ...mismatches(expected.noReading, live?.noReading, HRV_TOLERANCES.exact, `${what} no reading decision`),
    ...shared,
  ];
}

function beatPathFrames(captureTimes: number[], sampled: Set<number>): Set<number> {
  const frames = new Set<number>();
  let nextMs: number | null = null;
  let newestMs = Number.NEGATIVE_INFINITY;
  captureTimes.forEach((captureMs, index) => {
    if (!sampled.has(index) || captureMs <= newestMs) {
      return;
    }
    newestMs = captureMs;
    if (nextMs === null) {
      nextMs = captureMs + HRV_CONSTANTS.updateIntervalMs;
    } else if (captureMs >= nextMs) {
      nextMs = captureMs + HRV_CONSTANTS.updateIntervalMs;
      frames.add(index);
    }
  });
  return frames;
}

test.describe('HRV comparison through the frame feed', () => {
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

  for (const name of HRV_CASE_NAMES) {
    test(`gives the backend's hrv reply through the frame feed, and LiveHrv's intervals and window checks, at every server cadence update, except the rhythm based updates the C1 comparison skips, for the ${name} recording`, async () => {
      const golden = hrvCase(name);

      const run = await runCase(page, golden);

      expect(run.events.map((event) => event.frame), 'frames that publish an HRV comparison').toEqual(golden.updates.map((update) => update.frame));
      expect(run.updates.map((update) => update.frame), 'the server cadence').toEqual(golden.updates.map((update) => update.frame));
      expectNoMismatches(
        golden.updates.flatMap((expected, index) => updateMismatches(name, expected, run.events[index], run.updates[index])),
        `${name}: ${golden.updates.length} updates`,
      );
    });
  }

  test("gives the backend's hrv reply through the frame feed, and LiveHrv's intervals and window checks, at every server cadence update, except the rhythm based updates the C1 comparison skips, on the region means and capture times recorded from the browser on the fake camera clip", async () => {
    const golden = hrvClipCase();

    const run = await runCase(page, golden);

    expect(run.events.map((event) => event.frame), 'frames that publish an HRV comparison').toEqual(golden.updates.map((update) => update.frame));
    expect(run.updates.map((update) => update.frame), 'the server cadence').toEqual(golden.updates.map((update) => update.frame));
    expectNoMismatches(
      golden.updates.flatMap((expected, index) => updateMismatches(golden.name, expected, run.events[index], run.updates[index])),
      `${golden.name}: ${golden.updates.length} updates`,
    );
  });

  test('measures the main thread cost of the frame feed on the beat path frames apart from all frames', async () => {
    const testInfo = test.info();
    const golden = hrvCase(COST_CASE);
    const sampled = new Set(sampledFrames(golden.frames));
    const beatFrames = beatPathFrames(golden.frames.captureMs, sampled);

    const timed = await page.evaluate(
      async ({ path, frames, eventName }) => {
        const { FrameFeed } = await import(path);
        let published = 0;
        const listen = () => {
          published += 1;
        };
        globalThis.addEventListener(eventName, listen);
        const feed = new FrameFeed();
        const spent = frames.captureMs.map((captureMs, index): Timed => {
          const before = published;
          const means = { forehead: frames.forehead[index], left_cheek: frames.left_cheek[index], right_cheek: frames.right_cheek[index] };
          const started = performance.now();
          feed.frame({ captureMs, moving: frames.moved[index], means });
          return { spentMs: performance.now() - started, published: published > before };
        });
        globalThis.removeEventListener(eventName, listen);
        return spent;
      },
      { path: HRV_MODULES.feed, frames: golden.frames, eventName: HRV_READING_EVENT },
    );

    const beat = timed.filter((_, index) => beatFrames.has(index));
    const measured = [
      describeCost(`beat path update frames of ${COST_CASE}`, beat.map((frame) => frame.spentMs)),
      describeCost('all frames', timed.map((frame) => frame.spentMs)),
    ].join('; ');
    testInfo.annotations.push({ type: 'measured', description: measured });
    console.log(measured);
    expect(timed.filter((frame) => frame.published).length, 'HRV comparisons published during the run').toBe(golden.updates.length);
    expect(beat.length).toBeGreaterThan(0);
  });
});
