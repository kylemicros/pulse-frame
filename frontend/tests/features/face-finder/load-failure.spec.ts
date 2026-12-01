import { expect, type Page } from '@playwright/test';
import { startBuiltPreview, type BuiltPreview } from '../../support/built-preview';
import { recordSkinRegions, skinRegionsCount, test } from '../../support/face-camera';
import { guidedPage } from '../../support/guided-page';
import { MockBackend } from '../../support/mock-backend';
import { longestPathCommands } from '../../support/page-helpers';

const FRAMES_AFTER_FAILURE = 30;
const FAILURE_BUDGET_MS = 5000;
const BROWSER_LOAD_NOTICE = /^Failed to load resource: /;
const FAILED_EVENT = 'pulse-frame:face-finder-failed';

type Breakage = 'model missing' | 'wasm refused';

type Said = { line: string; url: string };

type FailedWindow = Window & { faceFinderFailures: unknown[] };

async function breakFaceFinder(page: Page, breakage: Breakage): Promise<string[]> {
  const broken: string[] = [];
  if (breakage === 'model missing') {
    await page.route(/\/assets\/face_landmarker-[\w-]+\.task$/, (route) => {
      broken.push(route.request().url());
      return route.fulfill({ status: 404, body: '' });
    });
  } else {
    await page.route(/\/assets\/[\w.-]+\.wasm$/, (route) => {
      broken.push(route.request().url());
      return route.abort('failed');
    });
  }
  return broken;
}

function recordConsole(page: Page): Said[] {
  const said: Said[] = [];
  page.on('console', (message) =>
    said.push({ line: `${message.type()} ${message.text()}`, url: message.location().url }),
  );
  page.on('pageerror', (error) => said.push({ line: `pageerror ${error.message}`, url: '' }));
  return said;
}

function unexplained(said: Said[], broken: string[]): string[] {
  return said
    .filter(({ line, url }) => !(BROWSER_LOAD_NOTICE.test(line.replace(/^\w+ /, '')) && broken.includes(url)))
    .map(({ line }) => line);
}

async function recordFailures(page: Page): Promise<void> {
  await page.addInitScript((eventName) => {
    const reported: unknown[] = [];
    Object.defineProperty(globalThis, 'faceFinderFailures', { value: reported });
    globalThis.addEventListener(eventName, (event) => {
      reported.push(structuredClone((event as CustomEvent).detail));
    });
  }, FAILED_EVENT);
}

function failures(page: Page): Promise<unknown[]> {
  return page.evaluate(() => [...(globalThis as unknown as FailedWindow).faceFinderFailures]);
}

test.describe('face finder load failure', () => {
  test.describe.configure({ mode: 'default' });

  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  for (const [breakage, what] of [
    ['model missing', 'model is missing'],
    ['wasm refused', 'wasm is refused'],
  ] as const) {
    test(`reports one coded load failure and keeps the run working with no regions and no console output when the face finder ${what}`, async ({ page }) => {
      const said = recordConsole(page);
      const broken = await breakFaceFinder(page, breakage);
      await recordFailures(page);
      await recordSkinRegions(page);
      const backend = await MockBackend.attach(page);
      const guided = guidedPage(page);
      await page.goto(site?.url ?? '');

      await guided.start.click();
      await expect.poll(() => broken.length).toBeGreaterThan(0);
      await expect
        .poll(async () => (await failures(page)).length, { timeout: FAILURE_BUDGET_MS })
        .toBeGreaterThan(0);
      const framesBefore = backend.frames.length;
      await expect.poll(() => backend.frames.length).toBeGreaterThanOrEqual(framesBefore + FRAMES_AFTER_FAILURE);
      await expect(guided.outlines).toHaveCount(3);
      backend.pushReading({ bpm: 68.6, quality_db: 8.1, state: 'ok' });
      await expect(guided.liveReadings.getByText(/^(68\.6|69)$/)).toBeVisible();
      await expect.poll(() => longestPathCommands(guided.pulseTrace)).toBeGreaterThan(10);

      expect(await failures(page)).toEqual([{ code: 'FACE_FINDER_LOAD_FAILED' }]);
      expect(await skinRegionsCount(page)).toBe(0);
      expect(unexplained(said, broken)).toEqual([]);
    });
  }
});
