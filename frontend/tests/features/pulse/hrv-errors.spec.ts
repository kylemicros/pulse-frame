import { expect, test } from '@playwright/test';
import { decodedArgs } from '../../support/golden-parts';
import { HRV_CONSTANTS, HRV_FAILED_EVENT, HRV_FAULTS, HRV_MODULES, HRV_READING_EVENT, hrvCase } from '../../support/hrv-goldens';
import { collectPageErrors } from '../../support/page-helpers';

type Raised = { code: unknown; message: unknown; action: unknown } | null;

const FAULT_CALLS = new Set([
  'HrvTracker',
  'HrvTracker.add',
  'LiveHrv.add',
  'beat_band',
  'rate_guided_beats',
  'region_weights',
  'timing_pulse',
  'label_intervals',
  'phase_lock',
  'hrv_reading',
  'highpass',
  'bandpass',
]);

const GOOD_CASE = 'rate_54';

test.describe('HRV maths input checks and failure path', () => {
  test('raises the same coded error as the backend, in the same check order, for every bad HRV input', async ({ page }) => {
    await page.goto('/');
    expect(HRV_FAULTS).toHaveLength(33);
    expect(HRV_FAULTS.filter((fault) => !FAULT_CALLS.has(fault.call)), 'every fault call is one this spec makes').toEqual([]);
    const faults = HRV_FAULTS.map((fault) => ({ call: fault.call, args: decodedArgs(fault.args) as Record<string, unknown> }));

    const raised = await page.evaluate(
      async ({ modules, cases, fsHz, widths }) => {
        const beats = await import(modules.beats);
        const hrv = await import(modules.hrv);
        const cross = await import(modules.cross);
        const filters = await import(modules.filters);
        const { LiveHrv } = await import(modules.live);
        const calls: Record<string, (args: Record<string, unknown>) => unknown> = {
          HrvTracker: (args) => new hrv.HrvTracker({ fsHz: args.fsHz }),
          'HrvTracker.add': (args) => new hrv.HrvTracker().add(args.timestampMs, args.regions),
          'LiveHrv.add': (args) => new LiveHrv().add(args.timestampMs, args.regions),
          beat_band: (args) => beats.beatBand(args.values, args.rateHz, fsHz),
          rate_guided_beats: (args) => beats.rateGuidedBeats(args.timestampsMs, args.pulse, args.rateHz, fsHz),
          region_weights: (args) => beats.regionWeights(args.snrsDb),
          timing_pulse: (args) => beats.timingPulse(args.regions, args.weights, args.rateHz, fsHz),
          label_intervals: (args) =>
            beats.labelIntervals(args.beatsMs, {
              sampleTimesMs: args.sampleTimesMs,
              moving: args.moving,
              lowQuality: args.lowQuality,
              stableUntilMs: args.stableUntilMs,
            }),
          phase_lock: (args) => cross.phaseLock(args.pulses, args.fsHz, args.rateHz, widths),
          hrv_reading: (args) => hrv.hrvReading([], args.newestMs),
          highpass: (args) => filters.zeroPhase(args.values, filters.highpassSections(fsHz, args.cutoffHz)),
          bandpass: (args) => filters.zeroPhase(args.values, filters.bandpassSections(fsHz, args.lowHz, args.highHz)),
        };
        const outcomes = await Promise.allSettled(cases.map(async (fault) => calls[fault.call](fault.args)));
        return outcomes.map((outcome): Raised => {
          if (outcome.status === 'fulfilled') {
            return null;
          }
          const reason = outcome.reason as { code?: unknown; message?: unknown; action?: unknown };
          return { code: reason.code, message: reason.message, action: reason.action };
        });
      },
      {
        modules: HRV_MODULES,
        cases: faults,
        fsHz: HRV_CONSTANTS.fsHz,
        widths: {
          harmonicHalfWidthHz: HRV_CONSTANTS.lockHarmonicHalfWidthHz,
          halfRateHalfWidthHz: HRV_CONSTANTS.lockHalfRateHalfWidthHz,
        },
      },
    );

    HRV_FAULTS.forEach((fault, index) => {
      const found = raised[index];
      const what = `${fault.call} ${JSON.stringify(fault.args).slice(0, 120)}`;
      expect.soft(found?.code, `${what} code`).toBe(fault.code);
      expect.soft(typeof found?.message === 'string' && found.message.length > 0, `${what} says what happened`).toBe(true);
      expect.soft(typeof found?.action === 'string' && found.action.length > 0, `${what} says what to do`).toBe(true);
    });
  });

  test('reports the first failure of the browser HRV maths once with its code only and then publishes no more HRV comparisons', async ({ page }) => {
    const errors = collectPageErrors(page);
    await page.goto(HRV_MODULES.feed);
    const good = hrvCase(GOOD_CASE).frames;
    const goodMeans = { forehead: good.forehead[0], left_cheek: good.left_cheek[0], right_cheek: good.right_cheek[0] };

    const outcomes = await page.evaluate(
      async ({ path, readingEvent, failedEvent, means, intervalMs }) => {
        const { FrameFeed } = await import(path);
        const plants = [
          { ...means, forehead: [Number.NaN, 1, 1] },
          { ...means, left_cheek: [1, Number.POSITIVE_INFINITY, 1] },
        ];
        return plants.map((bad) => {
          const failures: unknown[] = [];
          let readings = 0;
          const onFailure = (event: Event) => {
            failures.push(structuredClone((event as CustomEvent).detail));
          };
          const onReading = () => {
            readings += 1;
          };
          globalThis.addEventListener(failedEvent, onFailure);
          globalThis.addEventListener(readingEvent, onReading);
          const feed = new FrameFeed();
          feed.frame({ captureMs: 1000, moving: false, means });
          const before = readings;
          feed.frame({ captureMs: 1033, moving: false, means: bad });
          feed.frame({ captureMs: 1066, moving: false, means: bad });
          const atFailure = readings;
          [1, 2, 3].forEach((step) => feed.frame({ captureMs: 1066 + step * intervalMs, moving: false, means }));
          globalThis.removeEventListener(failedEvent, onFailure);
          globalThis.removeEventListener(readingEvent, onReading);
          return { before, after: readings - atFailure, failures };
        });
      },
      {
        path: HRV_MODULES.feed,
        readingEvent: HRV_READING_EVENT,
        failedEvent: HRV_FAILED_EVENT,
        means: goodMeans,
        intervalMs: HRV_CONSTANTS.readingIntervalMs,
      },
    );

    ['NaN', 'Infinity'].forEach((planted, index) => {
      const outcome = outcomes[index];
      expect(outcome.before, `${planted}: an HRV comparison on the first frame`).toBe(1);
      expect(outcome.failures, `${planted}: one HRV failure event with its code only`).toEqual([{ code: 'BAD_VALUES' }]);
      expect(outcome.after, `${planted}: HRV comparisons after the failure`).toBe(0);
    });
    expect(errors).toEqual([]);
  });
});
