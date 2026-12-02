import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { expect, test as plainTest, type Response } from '@playwright/test';
import { cspViolations, FRONTEND_ROOT, recordCspViolations, startBuiltPreview, type BuiltPreview } from '../support/built-preview';
import {
  backendModelPin,
  FINDER_READY_BUDGET_MS,
  recordSkinRegions,
  sha256Of,
  skinRegionsCount,
  test,
} from '../support/face-camera';
import { advanceRun, guidedPage, passSetupCheck } from '../support/guided-page';
import { MockBackend } from '../support/mock-backend';
import { guardOutbound, plantFetch, statsRefusals, THIRD_PARTY_PROBE, unexpectedViolations } from '../support/outbound';

const STATS_INTERVAL_PAST_MS = 61000;
const AFTER_CLOSE_MS = 5000;
const HASHED_ASSET = /^\/assets\/[\w.-]+-[\w-]{8,}\.(wasm|task)$/;
const MODEL_ASSET = /^\/assets\/face_landmarker-[\w-]{8,}\.task$/;
const WASM_ASSET = /^\/assets\/[\w.-]+-[\w-]{8,}\.wasm$/;

function filesUnder(folder: string): string[] {
  return readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(folder, join(entry.parentPath, entry.name)));
}

test.describe('face finder network', () => {
  test.describe.configure({ mode: 'default' });

  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  test('sends nothing to any host but the page origin and the local backend, with exactly one refused stats attempt, through a run past one stats interval and closing', async ({ page }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');
    const origin = new URL(url).origin;
    const outbound = await guardOutbound(page, origin);
    await recordCspViolations(page);
    await recordSkinRegions(page);
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await page.clock.install();
    await page.goto(url);

    await guided.start.click();
    await expect.poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS }).toBeGreaterThan(0);
    await passSetupCheck(page, backend);
    await advanceRun(page, backend, STATS_INTERVAL_PAST_MS);
    await guided.stop.click();
    await expect(guided.startAgain).toBeVisible();
    await page.clock.runFor(AFTER_CLOSE_MS);

    expect(outbound.seen).toEqual([]);
    expect(outbound.stopped).toEqual([]);
    const violations = await cspViolations(page);
    expect(statsRefusals(violations, origin)).toHaveLength(1);
    expect(unexpectedViolations(violations, origin)).toEqual([]);
  });

  test('refuses a planted third party fetch with the content security policy while the face finder runs', async ({ page }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');
    const origin = new URL(url).origin;
    const outbound = await guardOutbound(page, origin);
    await recordCspViolations(page);
    await recordSkinRegions(page);
    await MockBackend.attach(page);
    await page.goto(url);
    await guidedPage(page).start.click();
    await expect.poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS }).toBeGreaterThan(0);

    expect(await plantFetch(page, THIRD_PARTY_PROBE)).toBe('refused');

    const planted = `connect-src ${THIRD_PARTY_PROBE}`;
    await expect.poll(async () => (await cspViolations(page)).includes(planted)).toBe(true);
    expect(unexpectedViolations(await cspViolations(page), origin)).toEqual([planted]);
    expect(outbound.seen).toEqual([]);
    expect(outbound.stopped).toEqual([]);
  });

  test('serves the model and the wasm from the page origin under hashed names with the right bytes and types', async ({ page }) => {
    const url = site?.url ?? '';
    const outDir = site?.outDir ?? '';
    expect(url).not.toBe('');
    const origin = new URL(url).origin;
    const responses: Response[] = [];
    page.on('response', (response) => responses.push(response));
    await recordSkinRegions(page);
    await MockBackend.attach(page);
    await page.goto(url);
    await guidedPage(page).start.click();
    await expect.poll(() => skinRegionsCount(page), { timeout: FINDER_READY_BUDGET_MS }).toBeGreaterThan(0);

    const pin = backendModelPin();
    const models = responses.filter((response) => MODEL_ASSET.test(new URL(response.url()).pathname));
    expect(models.map((response) => new URL(response.url()).origin)).toEqual([origin]);
    const [model] = models;
    expect(model.status()).toBe(200);
    expect(model.headers()['content-type'] ?? '').not.toMatch(/^text\//);
    const modelBytes = await model.body();
    expect(modelBytes.length).toBe(pin.size);
    expect(sha256Of(modelBytes)).toBe(pin.sha256);

    const wasm = responses.filter((response) => new URL(response.url()).pathname.endsWith('.wasm'));
    expect(wasm.length).toBeGreaterThan(0);
    for (const response of wasm) {
      const address = new URL(response.url());
      expect(address.origin).toBe(origin);
      expect(address.pathname).toMatch(WASM_ASSET);
      expect(response.status()).toBe(200);
      expect(response.headers()['content-type']).toBe('application/wasm');
    }

    const shipped = filesUnder(outDir).filter((name) => /\.(wasm|task)$/.test(name));
    expect(shipped.length).toBeGreaterThan(1);
    expect(shipped.filter((name) => !HASHED_ASSET.test(`/${name}`))).toEqual([]);
    const shippedModels = shipped.filter((name) => MODEL_ASSET.test(`/${name}`));
    expect(shippedModels).toHaveLength(1);
    expect(sha256Of(readFileSync(join(outDir, shippedModels[0])))).toBe(pin.sha256);
    expect(filesUnder(join(FRONTEND_ROOT, 'public')).filter((name) => /\.(wasm|task)$/.test(name))).toEqual([]);
  });
});

plainTest.describe('outbound detector', () => {
  plainTest.use({ bypassCSP: true });

  let site: BuiltPreview | null = null;

  plainTest.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  plainTest.afterAll(async () => {
    await site?.close();
  });

  plainTest('catches and stops a planted third party fetch when no content security policy applies', async ({ page }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');
    const outbound = await guardOutbound(page, new URL(url).origin);
    await page.goto(url);

    expect(await plantFetch(page, THIRD_PARTY_PROBE)).toBe('refused');

    expect(outbound.seen).toEqual([THIRD_PARTY_PROBE]);
    expect(outbound.stopped).toEqual([THIRD_PARTY_PROBE]);
  });
});
