import { expect, type Page } from '@playwright/test';
import { startBuiltPreview, type BuiltPreview } from '../../support/built-preview';
import {
  everyRegionFound,
  expectFacePhotoCamera,
  paceUntilFaceFinderReady,
  recordSkinRegions,
  skinRegionsSeen,
  test,
} from '../../support/face-camera';
import { guidedPage, pauseClock, paceReplies } from '../../support/guided-page';
import { MockBackend } from '../../support/mock-backend';
import { guardOutbound } from '../../support/outbound';
import { collectPageErrors, longestPathCommands } from '../../support/page-helpers';
import { PULSE_GOLDENS, type PulseState, type WavePoint } from '../../support/pulse-goldens';

type PulseReadingDetail = {
  captureMs: number;
  state: PulseState;
  bpm: number | null;
  qualityDb: number | null;
  waveform: WavePoint[];
};

type ReadingsWindow = Window & { pulseReadingsSeen: PulseReadingDetail[] };

type FedDetail = { captureMs: unknown; moving: unknown };

const PULSE_READING_EVENT = 'pulse-frame:pulse-reading';
const DETAIL_KEYS = ['bpm', 'captureMs', 'qualityDb', 'state', 'waveform'];
const PACE_CHUNK_MS = 1000;
const PAST_WINDOW_MS = 4000;
const SERVER_READING = { bpm: 72.4, quality_db: 9.1, state: 'ok' } as const;
const AFTER_SERVER_READING_MS = 2000;
const RECENT_REGIONS = 30;

const { constants } = PULSE_GOLDENS;

async function recordPulseReadings(page: Page): Promise<void> {
  await page.addInitScript((eventName) => {
    const seen: unknown[] = [];
    Object.defineProperty(globalThis, 'pulseReadingsSeen', { value: seen });
    globalThis.addEventListener(eventName, (event) => {
      seen.push(structuredClone((event as CustomEvent).detail));
    });
  }, PULSE_READING_EVENT);
}

function pulseReadingsSeen(page: Page): Promise<PulseReadingDetail[]> {
  return page.evaluate(() => [...(globalThis as unknown as ReadingsWindow).pulseReadingsSeen]);
}

async function paceUntilLowQuality(page: Page, backend: MockBackend, budgetMs: number): Promise<void> {
  let spentMs = 0;
  while (!(await pulseReadingsSeen(page)).some((reading) => reading.state === 'low_quality')) {
    expect(spentMs, 'page time paced waiting for a low quality browser pulse reading').toBeLessThan(budgetMs);
    await paceReplies(page, backend, PACE_CHUNK_MS);
    spentMs += PACE_CHUNK_MS;
  }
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

test.describe('pulse maths beside the server', () => {
  test.describe.configure({ mode: 'default' });

  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  test('publishes a browser pulse reading at the server cadence that goes acquiring then low quality on the still face photo, while the page shows only the server values and sends nothing new', async ({ page }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');
    const errors = collectPageErrors(page);
    const outbound = await guardOutbound(page, new URL(url).origin);
    await recordSkinRegions(page);
    await recordPulseReadings(page);
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.clock.install();
    await page.goto(url);
    await expectFacePhotoCamera(page);

    await guided.start.click();
    await expect.poll(() => backend.frames.length).toBeGreaterThan(1);
    await pauseClock(page);
    await paceUntilFaceFinderReady(page, backend);
    await paceUntilLowQuality(page, backend, constants.minWindowS * 1000 + PAST_WINDOW_MS);
    backend.pushReading(SERVER_READING);
    await paceReplies(page, backend, AFTER_SERVER_READING_MS);

    const readings = await pulseReadingsSeen(page);
    const regions = await skinRegionsSeen(page);
    const fed = regions.map((entry) => entry.detail as unknown as FedDetail);
    const sentTimes = new Set(backend.frames.map((frame) => Math.floor(frame.captureMs)));
    const lastReadingMs = readings.at(-1)?.captureMs ?? Number.NaN;
    const sentUpToLastReading = backend.frames.map((frame) => Math.floor(frame.captureMs)).filter((captureMs) => captureMs <= lastReadingMs);

    expect(fed.every((detail) => Number.isInteger(detail.captureMs)), 'skin regions carry an integer capture time').toBe(true);
    expect(fed.every((detail) => typeof detail.moving === 'boolean'), 'skin regions carry the motion flag').toBe(true);
    expect(fed.filter((detail) => !sentTimes.has(detail.captureMs as number)), 'skin regions only for frames sent to the server').toEqual([]);
    expect(everyRegionFound(regions.slice(-RECENT_REGIONS)), 'the face finder still finds all three regions').toBe(true);

    expect(readings.every((reading) => Object.keys(reading).toSorted().join() === DETAIL_KEYS.join()), 'reading detail fields').toBe(true);
    expect(readings.map((reading) => reading.captureMs), 'readings at the server cadence from the first sent frame').toEqual(
      serverCadence(sentUpToLastReading, constants.readingIntervalMs),
    );
    expect(readings[0].captureMs, 'the first browser reading is on the first sent frame').toBe(
      Math.floor(backend.frames[0].captureMs),
    );
    const states = readings.map((reading) => reading.state);
    const firstLow = states.indexOf('low_quality');
    expect(firstLow, 'a low quality reading').toBeGreaterThan(0);
    expect(states.slice(0, firstLow).every((state) => state === 'acquiring'), 'acquiring before').toBe(true);
    expect(states.slice(firstLow).every((state) => state === 'low_quality'), 'low quality after').toBe(true);
    expect(readings[firstLow].captureMs - readings[0].captureMs, 'acquiring for the 20 s window').toBeGreaterThanOrEqual(
      constants.minWindowS * 1000,
    );
    expect(readings.every((reading) => reading.bpm === null), 'no heart rate from a still photo').toBe(true);
    expect(readings[0].waveform, 'no waveform on the first frame').toEqual([]);
    const lastWave = readings.at(-1)?.waveform ?? [];
    expect(lastWave.length, 'the latest waveform covers the window').toBeGreaterThan(constants.posWindowS * constants.fsHz);
    expect(lastWave.every(([time], index) => index === 0 || time > lastWave[index - 1][0]), 'waveform times rise').toBe(true);
    expect(lastWave.at(-1)?.[0] ?? Number.NaN, 'waveform ends by the reading').toBeLessThanOrEqual(lastReadingMs);

    await expect(guided.liveReadings.getByText(/^(72\.4|72)$/)).toBeVisible();
    await expect(guided.liveReadings.getByText('Good', { exact: true })).toBeVisible();
    await expect(guided.liveReadings.getByText('Weak', { exact: true })).toHaveCount(0);
    await expect(guided.outlines).toHaveCount(3);
    await expect.poll(() => longestPathCommands(guided.pulseTrace)).toBeGreaterThan(10);
    expect(outbound.seen).toEqual([]);
    expect(outbound.stopped).toEqual([]);
    expect(errors).toEqual([]);
  });
});
