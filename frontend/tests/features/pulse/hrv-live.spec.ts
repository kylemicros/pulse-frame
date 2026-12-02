import { expect, type Page } from '@playwright/test';
import { cspViolations, recordCspViolations, startBuiltPreview, type BuiltPreview } from '../../support/built-preview';
import { expectFacePhotoCamera, paceUntilFaceFinderReady, recordSkinRegions, test } from '../../support/face-camera';
import { guidedPage, pauseClock, paceReplies } from '../../support/guided-page';
import { HRV_CONSTANTS, HRV_READING_EVENT, HRV_REPLY_KEYS, type HrvReply } from '../../support/hrv-goldens';
import { MockBackend, NO_HRV_YET } from '../../support/mock-backend';
import { guardOutbound, statsRefusals, unexpectedViolations } from '../../support/outbound';
import { collectPageErrors, longestPathCommands } from '../../support/page-helpers';

type ComparisonsWindow = Window & { hrvComparisonsSeen: HrvReply[]; pulseReadingTimes: number[] };

const PULSE_READING_EVENT = 'pulse-frame:pulse-reading';
const PACED_MS = 4000;
const SERVER_READING = { bpm: 72.4, quality_db: 9.1, state: 'ok' } as const;
const AFTER_SERVER_READING_MS = 2000;
const CSP_WORDS = 'Content Security Policy';
const LIVE_READINGS_ELEMENTS = 26;
const LIVE_READINGS_TREE = `
- region "Live readings":
  - heading "Live readings" [level=3]
  - term: Heart rate
  - definition: 72BPM
  - definition: Last 20 s
  - term: Signal quality
  - definition: Good
  - definition: Last 20 s
  - term: Beat to beat variation
  - definition: Not enough beats yet
  - definition: Starts with counting
  - term: Overall rhythm variation
  - definition: Not enough beats yet
  - definition: Starts with counting
  - paragraph: Both show how much the gap between your beats shifts, in ms (thousandths of a second). Compare them only with your own runs.
`;

async function recordComparisons(page: Page): Promise<void> {
  await page.addInitScript(
    ({ hrvEvent, pulseEvent }) => {
      const seen: unknown[] = [];
      const pulseTimes: number[] = [];
      Object.defineProperty(globalThis, 'hrvComparisonsSeen', { value: seen });
      Object.defineProperty(globalThis, 'pulseReadingTimes', { value: pulseTimes });
      globalThis.addEventListener(hrvEvent, (event) => {
        seen.push(structuredClone((event as CustomEvent).detail));
      });
      globalThis.addEventListener(pulseEvent, (event) => {
        pulseTimes.push((event as CustomEvent<{ captureMs: number }>).detail.captureMs);
      });
    },
    { hrvEvent: HRV_READING_EVENT, pulseEvent: PULSE_READING_EVENT },
  );
}

function comparisonsSeen(page: Page): Promise<{ hrv: HrvReply[]; pulseTimes: number[] }> {
  return page.evaluate(() => {
    const seen = globalThis as unknown as ComparisonsWindow;
    return { hrv: [...seen.hrvComparisonsSeen], pulseTimes: [...seen.pulseReadingTimes] };
  });
}

function serverCadence(captureTimes: number[], intervalMs: number): number[] {
  const due: number[] = [];
  for (const captureMs of captureTimes) {
    const last = due.at(-1);
    if (last === undefined || captureMs - last >= intervalMs) {
      due.push(captureMs);
    }
  }
  return due;
}

test.describe('HRV maths beside the server', () => {
  test.describe.configure({ mode: 'default' });

  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  test('publishes an empty hrv comparison at the server cadence on the still face photo before the counted minute, while the page shows only the server values and sends nothing new', async ({ page }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');
    const origin = new URL(url).origin;
    const errors = collectPageErrors(page);
    const outbound = await guardOutbound(page, origin);
    await recordCspViolations(page);
    await recordSkinRegions(page);
    await recordComparisons(page);
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.clock.install();
    await page.goto(url);
    await expectFacePhotoCamera(page);

    await guided.start.click();
    await expect.poll(() => backend.frames.length).toBeGreaterThan(1);
    await pauseClock(page);
    await paceUntilFaceFinderReady(page, backend);
    await paceReplies(page, backend, PACED_MS);
    backend.pushReading(SERVER_READING);
    await paceReplies(page, backend, AFTER_SERVER_READING_MS);

    const { hrv, pulseTimes } = await comparisonsSeen(page);
    const times = hrv.map((detail) => detail.t);
    const lastMs = times.at(-1) ?? Number.NaN;
    const sentUpToLast = backend.frames.map((frame) => Math.floor(frame.captureMs)).filter((captureMs) => captureMs <= lastMs);

    expect(hrv.length, 'HRV comparisons published').toBeGreaterThan(PACED_MS / HRV_CONSTANTS.readingIntervalMs);
    expect(hrv.filter((detail) => Object.keys(detail).toSorted().join() !== HRV_REPLY_KEYS.join()), 'the hrv reply fields only').toEqual([]);
    expect(hrv.filter((detail) => !Number.isInteger(detail.t)), 'integer capture times').toEqual([]);
    expect(times, 'comparisons at the server cadence from the first sent frame').toEqual(serverCadence(sentUpToLast, HRV_CONSTANTS.readingIntervalMs));
    expect(times[0], 'the first comparison is on the first sent frame').toBe(Math.floor(backend.frames[0].captureMs));
    expect(times, 'on the same frames as the browser pulse readings').toEqual(pulseTimes.filter((captureMs) => captureMs <= lastMs));
    expect(lastMs - times[0], 'still before the counted minute').toBeLessThan(HRV_CONSTANTS.countedAfterMs);
    expect(hrv, 'nothing measured yet').toEqual(hrv.map((detail) => ({ type: 'hrv', t: detail.t, ...NO_HRV_YET })));

    await expect(guided.liveReadings).toMatchAriaSnapshot(LIVE_READINGS_TREE);
    expect(await guided.liveReadings.evaluate((root) => root.querySelectorAll('*').length), 'elements in the live readings').toBe(LIVE_READINGS_ELEMENTS);
    await expect(guided.outlines).toHaveCount(3);
    await expect.poll(() => longestPathCommands(guided.pulseTrace)).toBeGreaterThan(10);
    expect(outbound.seen).toEqual([]);
    expect(outbound.stopped).toEqual([]);
    const violations = await cspViolations(page);
    const refused = statsRefusals(violations, origin).map((violation) => violation.split(' ')[1]);
    expect(unexpectedViolations(violations, origin)).toEqual([]);
    expect(errors.filter((error) => !refused.some((address) => error.includes(address) && error.includes(CSP_WORDS)))).toEqual([]);
  });
});
