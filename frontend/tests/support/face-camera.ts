import { createHash } from 'node:crypto';
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';
import { performance } from 'node:perf_hooks';
import { FRONTEND_ROOT } from './built-preview';
import { paceReplies } from './guided-page';
import { PATCH_NAMES, type MockBackend, type PatchName } from './mock-backend';

type Rgb = [number, number, number];
type Point = [number, number];
type Box = [number, number, number, number];

export type BrowserRegion = { mean: Rgb; outline: Point[] };

export type SkinRegionsDetail = { regions: Record<PatchName, BrowserRegion | null> };

export type SkinRegionsSeen = { at: number; detail: SkinRegionsDetail };

type ServerRegion = { mean: Rgb; box: Box };

type RegionsWindow = Window & { skinRegionsSeen: SkinRegionsSeen[] };

export const SKIN_REGIONS_EVENT = 'pulse-frame:skin-regions';

export const FAKE_CAMERA_FLAGS = ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'];

export const FACE_PHOTO = join(FRONTEND_ROOT, '..', 'backend', 'tests', 'fixtures', 'astronaut.jpg');

export const FACE_PHOTO_SIDE_PX = 256;

const MODEL_SOURCE = join(FRONTEND_ROOT, '..', 'backend', 'src', 'pulse_frame', 'vision', 'model.py');

export const SERVER_REGIONS: Record<PatchName, ServerRegion> = {
  forehead: { mean: [187.04, 154.72, 118.21], box: [0.3824, 0.0315, 0.5022, 0.0699] },
  left_cheek: { mean: [209.68, 172.69, 140.49], box: [0.4609, 0.1297, 0.5204, 0.2148] },
  right_cheek: { mean: [235.8, 201.84, 173.15], box: [0.36, 0.1191, 0.4161, 0.2059] },
};

export const MEAN_TOLERANCE: Record<PatchName, number> = {
  forehead: 15,
  left_cheek: 4,
  right_cheek: 3,
};

export const BOX_TOLERANCE = 0.01;

export const COMPARED_EVENTS = { from: 10, to: 40 };

export const FINDER_READY_BUDGET_MS = 15000;

export const REGION_EVENTS_BUDGET_MS = 15000;

const PACED_READY_STEP_MS = 170;

export async function paceUntilFaceFinderReady(page: Page, backend: MockBackend): Promise<void> {
  const started = performance.now();
  while ((await skinRegionsCount(page)) === 0) {
    expect(performance.now() - started, 'real time waiting for the face finder').toBeLessThan(FINDER_READY_BUDGET_MS);
    await paceReplies(page, backend, PACED_READY_STEP_MS);
  }
}

export const test = base.extend({
  launchOptions: [
    async ({ launchOptions }, use) => {
      const args = launchOptions.args ?? [];
      expect(FAKE_CAMERA_FLAGS.filter((flag) => !args.includes(flag))).toEqual([]);
      const folder = mkdtempSync(join(tmpdir(), 'pulse-frame-face-camera-'));
      const clip = join(folder, 'face.mjpeg');
      copyFileSync(FACE_PHOTO, clip);
      await use({ ...launchOptions, args: [...args, `--use-file-for-fake-video-capture=${clip}`] });
      rmSync(folder, { recursive: true, force: true });
    },
    { scope: 'worker' },
  ],
});

export async function expectFacePhotoCamera(page: Page): Promise<void> {
  const cameras = await page.evaluate(async () =>
    (await navigator.mediaDevices.enumerateDevices()).filter((device) => device.kind === 'videoinput').map((device) => device.label),
  );
  expect(cameras).toHaveLength(1);
  expect(cameras[0]).toMatch(/face\.mjpeg$/);
}

export async function recordSkinRegions(page: Page): Promise<void> {
  await page.addInitScript((eventName) => {
    const seen: Array<{ at: number; detail: unknown }> = [];
    Object.defineProperty(globalThis, 'skinRegionsSeen', { value: seen });
    globalThis.addEventListener(eventName, (event) => {
      seen.push({ at: performance.now(), detail: structuredClone((event as CustomEvent).detail) });
    });
  }, SKIN_REGIONS_EVENT);
}

export function skinRegionsSeen(page: Page): Promise<SkinRegionsSeen[]> {
  return page.evaluate(() => [...(globalThis as unknown as RegionsWindow).skinRegionsSeen]);
}

export async function skinRegionsCount(page: Page): Promise<number> {
  return (await skinRegionsSeen(page)).length;
}

export function averageMean(seen: SkinRegionsSeen[], name: PatchName): Rgb {
  const means = seen.map((entry) => entry.detail.regions[name]?.mean ?? [Number.NaN, Number.NaN, Number.NaN]);
  return [0, 1, 2].map((channel) => means.reduce((sum, mean) => sum + mean[channel], 0) / means.length) as Rgb;
}

export function averageBox(seen: SkinRegionsSeen[], name: PatchName): Box {
  const boxes = seen.map((entry): Box => {
    const outline = entry.detail.regions[name]?.outline ?? [];
    const xs = outline.map(([x]) => x);
    const ys = outline.map(([, y]) => y);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  });
  return [0, 1, 2, 3].map((side) => boxes.reduce((sum, box) => sum + box[side], 0) / boxes.length) as Box;
}

export function largestGap(found: number[], expected: number[]): number {
  return Math.max(...found.map((value, index) => (Number.isFinite(value) ? Math.abs(value - expected[index]) : Infinity)));
}

export function everyRegionFound(seen: SkinRegionsSeen[]): boolean {
  return seen.every((entry) => PATCH_NAMES.every((name) => entry.detail.regions[name] !== null));
}

export type ModelPin = { size: number; sha256: string };

export function backendModelPin(): ModelPin {
  const source = readFileSync(MODEL_SOURCE, 'utf8');
  const size = /^MODEL_SIZE = ([\d_]+)$/m.exec(source)?.[1];
  const sha256 = /^MODEL_SHA256 = "([0-9a-f]{64})"$/m.exec(source)?.[1];
  expect(size, 'MODEL_SIZE in the backend model pin').toBeDefined();
  expect(sha256, 'MODEL_SHA256 in the backend model pin').toBeDefined();
  return { size: Number((size ?? '').replaceAll('_', '')), sha256: sha256 ?? '' };
}

export function sha256Of(bytes: Buffer): string {
  return createHash('sha256').update(bytes).digest('hex');
}
