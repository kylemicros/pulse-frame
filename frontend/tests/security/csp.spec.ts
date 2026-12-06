import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { cspViolations, recordCspViolations, startBuiltPreview, type BuiltPreview } from '../support/built-preview';
import {
  BUILT_POLICY,
  DEV_POLICY_WITHOUT_NONCE,
  nonceSources,
  parsePolicy,
  sortedPolicy,
  withoutNonces,
} from '../support/csp-policy';
import { guidedPage } from '../support/guided-page';
import { MockBackend } from '../support/mock-backend';
import { collectPageErrors, longestPathCommands, videoIsPlaying } from '../support/page-helpers';

const INLINE_SCRIPT = /<script\b(?![^>]*\bsrc=)([^>]*)>/gi;

const HTML_ENTITIES: Record<string, string> = {
  '&#39;': "'",
  '&#x27;': "'",
  '&apos;': "'",
  '&quot;': '"',
  '&#34;': '"',
  '&lt;': '<',
  '&gt;': '>',
  '&amp;': '&',
};

function decodeEntities(value: string): string {
  return value.replaceAll(/&(?:#39|#x27|apos|quot|#34|lt|gt|amp);/gi, (entity) => HTML_ENTITIES[entity.toLowerCase()]);
}

function metaPolicies(html: string): string[] {
  return Array.from(
    html.matchAll(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]*)"/gi),
    (match) => decodeEntities(match[1]),
  );
}

test.describe('content security policy', () => {
  let site: BuiltPreview | null = null;

  test.beforeAll(async () => {
    site = await startBuiltPreview();
  });

  test.afterAll(async () => {
    await site?.close();
  });

  test('builds index.html with the strict content security policy', () => {
    const outDir = site?.outDir ?? '';
    expect(outDir).not.toBe('');
    const policies = metaPolicies(readFileSync(join(outDir, 'index.html'), 'utf8'));

    expect(policies).toHaveLength(1);
    expect(parsePolicy(policies[0])).toEqual(sortedPolicy(BUILT_POLICY));
  });

  test('serves the built page with no content security policy violation during a guided run with the skin outline', async ({ page }) => {
    const errors = collectPageErrors(page);
    await recordCspViolations(page);
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    const url = site?.url ?? '';
    expect(url).not.toBe('');

    await page.goto(url);
    await guided.start.click();
    await expect.poll(() => backend.frames.length).toBeGreaterThan(3);
    await expect.poll(() => videoIsPlaying(guided.video)).toBe(true);
    await expect(guided.outlines).toHaveCount(3);
    backend.pushReading({ bpm: 71.2, quality_db: 6.1, state: 'ok' });
    await expect(guided.liveReadings.getByText(/^(71\.2|71)$/)).toBeVisible();
    await expect.poll(() => longestPathCommands(guided.pulseTrace)).toBeGreaterThan(10);

    expect(await cspViolations(page)).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('serves the built preview page with the built policy as a Content-Security-Policy header', async ({ request }) => {
    const url = site?.url ?? '';
    expect(url).not.toBe('');

    const response = await request.get(url);

    const header = response.headers()['content-security-policy'] ?? '';
    expect(header, 'the preview policy header').not.toBe('');
    expect(parsePolicy(header)).toEqual(sortedPolicy(BUILT_POLICY));
  });

  test('starts the frame worker from the built page with no content security policy violation, its script served under the built policy', async ({
    page,
    request,
  }) => {
    const errors = collectPageErrors(page);
    await recordCspViolations(page);
    const backend = await MockBackend.attach(page, 'browser', 'camera track');
    const url = site?.url ?? '';
    expect(url).not.toBe('');

    await page.goto(url);
    await guidedPage(page).start.click();
    await expect.poll(() => page.workers().length, 'frame workers started').toBeGreaterThan(0);
    await expect.poll(() => backend.frames.length).toBeGreaterThan(3);

    const [worker] = page.workers();
    expect(new URL(worker.url()).origin, 'the frame worker origin').toBe(new URL(url).origin);
    const script = await request.get(worker.url());
    expect(parsePolicy(script.headers()['content-security-policy'] ?? '')).toEqual(sortedPolicy(BUILT_POLICY));
    expect(await cspViolations(page)).toEqual([]);
    expect(errors).toEqual([]);
  });
});

test.describe('dev server content security policy', () => {
  test('serves the dev page with the built policy as a header plus the reload socket and one nonce for its inline scripts and styles', async ({ request }) => {
    const response = await request.get('/');
    const header = response.headers()['content-security-policy'] ?? '';
    expect(header).not.toBe('');
    const policy = parsePolicy(header);

    const nonces = nonceSources(policy);
    expect(Object.keys(nonces).toSorted()).toEqual(['script-src', 'style-src']);
    expect(nonces['script-src']).toHaveLength(1);
    expect(nonces['style-src']).toEqual(nonces['script-src']);
    expect(withoutNonces(policy)).toEqual(sortedPolicy(DEV_POLICY_WITHOUT_NONCE));

    const html = await response.text();
    const inline = Array.from(html.matchAll(INLINE_SCRIPT), (match) => match[1]);
    expect(inline.length).toBeGreaterThan(0);
    expect(inline.filter((attributes) => !attributes.includes(`nonce="${nonces['script-src'][0]}"`))).toEqual([]);
  });

  test('loads the dev page and opens the reload socket with no content security policy violation', async ({ page, baseURL }) => {
    const errors = collectPageErrors(page);
    await recordCspViolations(page);
    const pageHost = new URL(baseURL ?? '').host;
    const reloadMessages: string[] = [];
    page.on('websocket', (socket) => {
      if (new URL(socket.url()).host === pageHost) {
        socket.on('framereceived', (frame) => reloadMessages.push(String(frame.payload)));
      }
    });

    await page.goto('/');
    await expect(guidedPage(page).start).toBeVisible();
    await expect.poll(() => reloadMessages.some((message) => message.includes('"connected"'))).toBe(true);

    expect(await cspViolations(page)).toEqual([]);
    expect(errors).toEqual([]);
  });

  test('starts the frame worker on the dev page with no content security policy violation, its script served under the dev policy', async ({
    page,
    request,
    baseURL,
  }) => {
    const errors = collectPageErrors(page);
    await recordCspViolations(page);
    const backend = await MockBackend.attach(page, 'browser', 'camera track');

    await page.goto('/');
    await guidedPage(page).start.click();
    await expect.poll(() => page.workers().length, 'frame workers started').toBeGreaterThan(0);
    await expect.poll(() => backend.frames.length).toBeGreaterThan(3);

    const [worker] = page.workers();
    expect(new URL(worker.url()).origin, 'the frame worker origin').toBe(new URL(baseURL ?? '').origin);
    const script = await request.get(worker.url());
    const policy = parsePolicy(script.headers()['content-security-policy'] ?? '');
    expect(withoutNonces(policy)).toEqual(sortedPolicy(DEV_POLICY_WITHOUT_NONCE));
    expect(await cspViolations(page)).toEqual([]);
    expect(errors).toEqual([]);
  });
});
