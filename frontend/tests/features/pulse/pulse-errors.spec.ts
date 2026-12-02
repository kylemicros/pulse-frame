import { expect, test } from '@playwright/test';
import { collectPageErrors } from '../../support/page-helpers';
import { decodedArgs } from '../../support/golden-parts';
import { PULSE_GOLDENS, PULSE_MODULES } from '../../support/pulse-goldens';

const PULSE_FAILED_EVENT = 'pulse-frame:pulse-failed';

type Raised = { code: unknown; message: unknown; action: unknown } | null;

test.describe('pulse maths input checks', () => {
  test('raises the same coded error as the backend, in the same check order, for every bad input', async ({ page }) => {
    await page.goto('/');
    const faults = PULSE_GOLDENS.faults.map((fault) => ({ call: fault.call, args: decodedArgs(fault.args) as Record<string, unknown> }));

    const raised = await page.evaluate(
      async ({ modules, cases }) => {
        const resample = await import(modules.resample);
        const pos = await import(modules.pos);
        const filters = await import(modules.filters);
        const cross = await import(modules.cross);
        const { PulseTracker } = await import(modules.tracker);
        const calls: Record<string, (args: Record<string, unknown>) => unknown> = {
          PulseTracker: (args) => new PulseTracker(args),
          'PulseTracker.add': (args) => new PulseTracker().add(args.timestampMs, args.regions),
          'PulseTracker.tick': (args) => new PulseTracker().tick(args.timestampMs),
          resample_uniform: (args) => resample.resampleUniform(args.timestampsMs, args.values, args.fsHz),
          pos_pulse: (args) => pos.posPulse(args.rgb, args.fsHz, args.windowS),
          bandpass: (args) => filters.bandpass(args.signal, args.fsHz),
          estimate_cross_rate: (args) => cross.estimateCrossRate(args.pulses, args.fsHz),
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
      { modules: PULSE_MODULES, cases: faults },
    );

    PULSE_GOLDENS.faults.forEach((fault, index) => {
      const found = raised[index];
      const what = `${fault.call} ${JSON.stringify(fault.args)}`;
      expect(found?.code, `${what} code`).toBe(fault.code);
      expect(typeof found?.message === 'string' && found.message.length > 0, `${what} says what happened`).toBe(true);
      expect(typeof found?.action === 'string' && found.action.length > 0, `${what} says what to do`).toBe(true);
    });
  });

  test('reports the first failure of the browser pulse maths once with its code only and then stops publishing readings', async ({ page }) => {
    await page.goto('/');
    const errors = collectPageErrors(page);
    const good = PULSE_GOLDENS.tracker[0].frames;
    const goodMeans = { forehead: good.forehead[0], left_cheek: good.left_cheek[0], right_cheek: good.right_cheek[0] };

    const outcomes = await page.evaluate(
      async ({ path, eventName, means, intervalMs }) => {
        const { FrameFeed } = await import(path);
        const plants = [
          { ...means, forehead: [Number.NaN, 1, 1] },
          { ...means, left_cheek: [1, Number.POSITIVE_INFINITY, 1] },
        ];
        return plants.map((bad) => {
          const failures: unknown[] = [];
          const listen = (event: Event) => {
            failures.push(structuredClone((event as CustomEvent).detail));
          };
          globalThis.addEventListener(eventName, listen);
          const feed = new FrameFeed();
          const before = feed.frame({ captureMs: 1000, moving: false, means });
          feed.frame({ captureMs: 1033, moving: false, means: bad });
          feed.frame({ captureMs: 1066, moving: false, means: bad });
          const after = [1, 2, 3].map((step) => feed.frame({ captureMs: 1066 + step * intervalMs, moving: false, means }));
          globalThis.removeEventListener(eventName, listen);
          return {
            publishedBefore: before.update !== null,
            publishedAfter: after.filter((result: { update: unknown }) => result.update !== null).length,
            failures,
          };
        });
      },
      {
        path: PULSE_MODULES.feed,
        eventName: PULSE_FAILED_EVENT,
        means: goodMeans,
        intervalMs: PULSE_GOLDENS.constants.readingIntervalMs,
      },
    );

    ['NaN', 'Infinity'].forEach((planted, index) => {
      const outcome = outcomes[index];
      expect(outcome.publishedBefore, `${planted}: a reading before the failure`).toBe(true);
      expect(outcome.failures, `${planted}: one failure event with its code only`).toEqual([{ code: 'BAD_VALUES' }]);
      expect(outcome.publishedAfter, `${planted}: readings after the failure`).toBe(0);
    });
    expect(errors).toEqual([]);
  });
});
