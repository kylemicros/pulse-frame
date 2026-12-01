import { readdirSync, statSync } from 'node:fs';
import { extname, join } from 'node:path';
import { expect } from '@playwright/test';
import { startBuiltPreview, type BuiltPreview } from '../../support/built-preview';
import {
  averageBox,
  averageMean,
  BOX_TOLERANCE,
  COMPARED_EVENTS,
  everyRegionFound,
  expectFacePhotoCamera,
  FACE_PHOTO_SIDE_PX,
  FINDER_READY_BUDGET_MS,
  largestGap,
  MEAN_TOLERANCE,
  recordSkinRegions,
  REGION_EVENTS_BUDGET_MS,
  SERVER_REGIONS,
  skinRegionsCount,
  skinRegionsSeen,
  test,
} from '../../support/face-camera';
import { guidedPage } from '../../support/guided-page';
import { MockBackend, PATCH_NAMES } from '../../support/mock-backend';
import { collectPageErrors, longestPathCommands, videoIsPlaying } from '../../support/page-helpers';

const JPEG_START = [0xff, 0xd8];
const MORE_FRAMES = 20;

function assetBytes(outDir: string): Record<string, number> {
  const totals: Record<string, number> = {};
  for (const name of readdirSync(join(outDir, 'assets'))) {
    const kind = extname(name).slice(1);
    totals[kind] = (totals[kind] ?? 0) + statSync(join(outDir, 'assets', name)).size;
  }
  return totals;
}

test.describe('face finder in the browser', () => {
  test.describe.configure({ mode: 'default' });

  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  test('finds the three skin regions on the fake camera face and matches the backend region goldens measured on the frames this page sends', async ({ page }) => {
    await recordSkinRegions(page);
    await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.goto(site?.url ?? '');
    await expectFacePhotoCamera(page);

    await guided.start.click();
    await expect
      .poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS + REGION_EVENTS_BUDGET_MS })
      .toBeGreaterThanOrEqual(COMPARED_EVENTS.to);

    const seen = (await skinRegionsSeen(page)).slice(COMPARED_EVENTS.from, COMPARED_EVENTS.to);
    expect(everyRegionFound(seen)).toBe(true);
    for (const name of PATCH_NAMES) {
      expect(largestGap(averageMean(seen, name), SERVER_REGIONS[name].mean), `${name} mean colour`).toBeLessThanOrEqual(
        MEAN_TOLERANCE[name],
      );
      expect(largestGap(averageBox(seen, name), SERVER_REGIONS[name].box), `${name} outline box`).toBeLessThanOrEqual(
        BOX_TOLERANCE,
      );
    }
  });

  test('keeps sending frames to the local backend and shows its outlines and reading while the face finder runs', async ({ page }) => {
    const errors = collectPageErrors(page);
    await recordSkinRegions(page);
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.goto(site?.url ?? '');

    await guided.start.click();
    await expect.poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS }).toBeGreaterThan(0);
    const framesBefore = backend.frames.length;
    const regionsBefore = await skinRegionsCount(page);
    await expect
      .poll(() => backend.frames.length, { timeout: REGION_EVENTS_BUDGET_MS })
      .toBeGreaterThanOrEqual(framesBefore + MORE_FRAMES);
    await expect
      .poll(() => skinRegionsCount(page), { timeout: REGION_EVENTS_BUDGET_MS })
      .toBeGreaterThanOrEqual(regionsBefore + MORE_FRAMES);

    expect(await guided.video.evaluate((video: HTMLVideoElement) => [video.videoWidth, video.videoHeight])).toEqual([
      FACE_PHOTO_SIDE_PX,
      FACE_PHOTO_SIDE_PX,
    ]);
    expect(backend.frames.every((frame) => frame.jpeg[0] === JPEG_START[0] && frame.jpeg[1] === JPEG_START[1])).toBe(true);
    await expect.poll(() => videoIsPlaying(guided.video)).toBe(true);
    await expect(guided.outlines).toHaveCount(3);
    backend.pushReading({ bpm: 72.4, quality_db: 7.2, state: 'ok' });
    await expect(guided.liveReadings.getByText(/^(72\.4|72)$/)).toBeVisible();
    await expect.poll(() => longestPathCommands(guided.pulseTrace)).toBeGreaterThan(10);
    expect(errors).toEqual([]);
  });

  test('measures the time from Start to the first landmarks and the added download', async ({ page }, testInfo) => {
    await recordSkinRegions(page);
    await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.goto(site?.url ?? '');

    const pressedAt = await page.evaluate(() => performance.now());
    await guided.start.click();
    await expect.poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS }).toBeGreaterThan(0);
    const [first] = await skinRegionsSeen(page);
    const firstLandmarksMs = Math.round(first.at - pressedAt);
    await expect
      .poll(() => skinRegionsCount(page), { timeout: REGION_EVENTS_BUDGET_MS })
      .toBeGreaterThanOrEqual(COMPARED_EVENTS.to);
    const timed = (await skinRegionsSeen(page)).slice(COMPARED_EVENTS.from, COMPARED_EVENTS.to);
    const spanS = ((timed.at(-1)?.at ?? Number.NaN) - (timed.at(0)?.at ?? Number.NaN)) / 1000;
    const landmarksPerSecond = Math.round(((timed.length - 1) / spanS) * 10) / 10;
    const download = assetBytes(site?.outDir ?? '');

    const measured = `start to first landmarks ${firstLandmarksMs} ms; landmarks per second ${landmarksPerSecond}; built assets in bytes ${JSON.stringify(download)}`;
    testInfo.annotations.push({ type: 'landmarks per second', description: String(landmarksPerSecond) });
    testInfo.annotations.push({ type: 'measured', description: measured });
    console.log(measured);
    expect(firstLandmarksMs).toBeGreaterThan(0);
    expect(landmarksPerSecond).toBeGreaterThan(0);
    expect(download.wasm ?? 0).toBeGreaterThan(0);
    expect(download.task ?? 0).toBeGreaterThan(0);
  });
});
