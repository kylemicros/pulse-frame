import { expect, test, type Page } from '@playwright/test';
import {
  clipGolden,
  expectClose,
  type GoldenTracker,
  percentile,
  PULSE_GOLDENS,
  PULSE_MODULES,
  PULSE_TOLERANCES,
  type PulseState,
  trackerCase,
  type WavePoint,
} from '../../support/pulse-goldens';

type FedUpdate = {
  frame: number;
  captureMs: number;
  state: PulseState;
  bpm: number | null;
  qualityDb: number | null;
  waveform: WavePoint[];
};

type Fed = { states: PulseState[]; moving: boolean[]; updates: FedUpdate[] };

type Timed = { spentMs: number; publishes: boolean };

const { constants } = PULSE_GOLDENS;

const CAP_OVERFLOW_SAMPLES = 500;
const CAP_SPACING_MS = 5;
const CAP_START_MS = 50000;
const COST_RUN_S = 75;
const LOOP_GAP_MS = 33;
const P95 = 0.95;
const MEDIAN = 0.5;

function feedCase(page: Page, golden: GoldenTracker): Promise<Fed> {
  return page.evaluate(
    async ({ path, frames }) => {
      const { FrameFeed } = await import(path);
      const feed = new FrameFeed();
      const fed: Fed = { states: [], moving: [], updates: [] };
      frames.captureMs.forEach((captureMs, index) => {
        const result = feed.frame({
          captureMs,
          moving: frames.moved[index],
          means: {
            forehead: frames.forehead[index],
            left_cheek: frames.left_cheek[index],
            right_cheek: frames.right_cheek[index],
          },
        });
        fed.states.push(result.state);
        fed.moving.push(result.moving);
        if (result.update !== null) {
          fed.updates.push({
            frame: index,
            captureMs: result.update.captureMs,
            state: result.update.state,
            bpm: result.update.bpm,
            qualityDb: result.update.qualityDb,
            waveform: result.update.waveform.map((point: WavePoint) => [point[0], point[1]]),
          });
        }
      });
      return fed;
    },
    { path: PULSE_MODULES.feed, frames: golden.frames },
  );
}

function expectTrackerGolden(golden: GoldenTracker, fed: Fed): void {
  expect(fed.states, 'state on every frame').toEqual(golden.expected.state);
  expect(fed.moving, 'motion flag on every frame').toEqual(golden.expected.moving);
  expect(
    fed.updates.map((update) => update.frame),
    'frames that publish a reading',
  ).toEqual(golden.updates.map((update) => update.frame));
  golden.updates.forEach((expected, index) => {
    const found = fed.updates[index];
    const at = `update at ${expected.captureMs} ms`;
    expect(found.captureMs, `${at} capture time`).toBe(expected.captureMs);
    expect(found.state, `${at} state`).toBe(expected.state);
    expectClose(expected.bpm, found.bpm, PULSE_TOLERANCES.bpm, `${at} bpm`);
    expectClose(expected.qualityDb, found.qualityDb, PULSE_TOLERANCES.qualityDb, `${at} quality in dB`);
    expect(found.waveform.length, `${at} waveform samples`).toBe(expected.waveformSamples);
    if (expected.waveform !== null) {
      expectClose(
        expected.waveform.map(([time]) => time),
        found.waveform.map(([time]) => time),
        PULSE_TOLERANCES.exact,
        `${at} waveform times`,
      );
      expectClose(
        expected.waveform.map(([, value]) => value),
        found.waveform.map(([, value]) => value),
        PULSE_TOLERANCES.waveform,
        `${at} waveform values`,
      );
    }
  });
}

function trackerEstimateFrames(captureTimes: number[]): Set<number> {
  const startedMs = captureTimes[0];
  let nextMs = startedMs + constants.updateIntervalMs;
  const frames = new Set<number>();
  captureTimes.forEach((captureMs, order) => {
    if (captureMs < nextMs) {
      return;
    }
    nextMs += constants.updateIntervalMs * Math.floor((captureMs - nextMs) / constants.updateIntervalMs + 1);
    if (captureMs - startedMs >= constants.minWindowS * 1000) {
      frames.add(order);
    }
  });
  return frames;
}

function describeCost(what: string, spentMs: number[]): string {
  return `${what}: median ${percentile(spentMs, MEDIAN).toFixed(1)} ms, p95 ${percentile(spentMs, P95).toFixed(1)} ms, max ${Math.max(...spentMs).toFixed(1)} ms over ${spentMs.length}`;
}

test.describe('pulse tracker in the browser', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  for (const golden of PULSE_GOLDENS.tracker) {
    test(`gives the backend's state and motion flag on every frame and its readings and waveform at the server cadence for the ${golden.name} recording`, async ({ page }) => {
      const fed = await feedCase(page, golden);

      expectTrackerGolden(golden, fed);
    });
  }

  test('gives the backend readings on the region means and capture times recorded from the browser on the fake camera clip', async ({ page }) => {
    const golden = clipGolden();

    const fed = await feedCase(page, golden);

    expectTrackerGolden(golden, fed);
  });

  test('caps its buffer at the backend capacity when frames come faster than the highest input rate', async ({ page }) => {
    expect(constants.maxInputFps, 'the highest input rate in the goldens').toBeGreaterThan(0);
    const capacity = Math.ceil(constants.windowS * constants.maxInputFps) + 1;
    const times = Array.from({ length: capacity + CAP_OVERFLOW_SAMPLES }, (_, index) => CAP_START_MS + index * CAP_SPACING_MS);

    const firstWaveTime = await page.evaluate(
      async ({ path, fed }) => {
        const { PulseTracker } = await import(path);
        const tracker = new PulseTracker();
        fed.forEach((timestampMs, index) => {
          const level = 120 + (index % 7) * 0.25;
          tracker.add(timestampMs, { forehead: [level, 110, 100], left_cheek: [level, 111, 101], right_cheek: [level, 112, 102] });
        });
        const waveform: WavePoint[] = tracker.waveform();
        return waveform.length === 0 ? null : waveform[0][0];
      },
      { path: PULSE_MODULES.tracker, fed: times },
    );

    expect(firstWaveTime, 'the oldest sample kept').toBe(times[times.length - capacity]);
  });

  test('measures the main thread cost of the once a second estimate apart from the reading frames and the other frames', async ({ page }, testInfo) => {
    const golden = trackerCase('rate_90');
    const span = (golden.frames.captureMs.at(-1) ?? 0) - golden.frames.captureMs[0] + LOOP_GAP_MS;
    const loops = Math.ceil((COST_RUN_S * 1000) / span);
    const captureTimes = Array.from({ length: loops }, (_, loop) => golden.frames.captureMs.map((captureMs) => captureMs + loop * span)).flat();
    const estimateFrames = trackerEstimateFrames(captureTimes);
    const firstReading = golden.expected.state.findIndex((state) => state !== 'acquiring');
    expect(firstReading, 'the golden leaves acquiring').toBeGreaterThan(0);
    expect(estimateFrames.has(firstReading), 'the first estimate frame is where the golden leaves acquiring').toBe(true);
    expect(Math.min(...estimateFrames), 'no estimate frame before it').toBe(firstReading);

    const timed = await page.evaluate(
      async ({ path, frames, times }) => {
        const { FrameFeed } = await import(path);
        const feed = new FrameFeed();
        const count = frames.captureMs.length;
        return times.map((captureMs, order): Timed => {
          const index = order % count;
          const input = {
            captureMs,
            moving: false,
            means: { forehead: frames.forehead[index], left_cheek: frames.left_cheek[index], right_cheek: frames.right_cheek[index] },
          };
          const started = performance.now();
          const out = feed.frame(input);
          return { spentMs: performance.now() - started, publishes: out.update !== null };
        });
      },
      { path: PULSE_MODULES.feed, frames: golden.frames, times: captureTimes },
    );

    const estimate = timed.filter((_, order) => estimateFrames.has(order));
    const reading = timed.filter((frame, order) => frame.publishes && !estimateFrames.has(order));
    const other = timed.filter((frame, order) => !frame.publishes && !estimateFrames.has(order));
    const both = estimate.filter((frame) => frame.publishes).length;
    const measured = [
      describeCost('tracker estimate frames', estimate.map((frame) => frame.spentMs)) + `, ${both} of them also publish a reading`,
      describeCost('reading frames without an estimate', reading.map((frame) => frame.spentMs)),
      describeCost('all other frames', other.map((frame) => frame.spentMs)),
    ].join('; ');
    testInfo.annotations.push({ type: 'measured', description: measured });
    console.log(measured);
    expect(estimate.length).toBeGreaterThan(0);
    expect(timed.every((frame) => Number.isFinite(frame.spentMs) && frame.spentMs >= 0)).toBe(true);
  });
});
