import { expect, test } from '@playwright/test';
import { hrv, MockBackend, STREAM_URL } from '../support/mock-backend';
import { advanceRun, advanceRunUntil, guidedPage, pushAndConfirm, startRun } from '../support/guided-page';
import { waitForMoreFrames } from '../support/page-helpers';
import { cspViolations, recordCspViolations } from '../support/built-preview';
import { guardOutbound } from '../support/outbound';
import { FRAME_SOURCES, startRunReading } from '../support/track-frames';

const PAGE_ORIGIN = 'http://127.0.0.1:5173';

test.describe('data stays on this machine', () => {
  for (const source of FRAME_SOURCES) {
    test(`sends frames and readings only to the local backend socket, reading the ${source}`, async ({ page }) => {
      const strayStreams: string[] = [];
      const realSockets: string[] = [];
      const outbound = await guardOutbound(page, PAGE_ORIGIN);
      await recordCspViolations(page);
      page.on('websocket', (socket) => realSockets.push(socket.url()));
      await page.routeWebSocket(
        (url) => url.href !== STREAM_URL && url.host !== '127.0.0.1:5173',
        (ws) => {
          strayStreams.push(ws.url());
          void ws.close({ code: 1008 });
        },
      );
      const guided = guidedPage(page);
      const backend = await startRunReading(page, source);

      await expect(guided.outlines).toHaveCount(3);
      backend.pushReading({ bpm: 73.3, quality_db: 9.4, state: 'ok' });
      await expect(guided.liveReadings.getByText(/^(73\.3|73)$/)).toBeVisible();
      await waitForMoreFrames(backend, 5);
      await guided.stop.click();
      await expect(guided.startAgain).toBeVisible();

      expect(backend.connections.length).toBeGreaterThan(0);
      expect(backend.connections.every((connection) => connection.closedAt !== null)).toBe(true);
      expect(strayStreams).toEqual([]);
      expect(realSockets.filter((url) => new URL(url).host !== '127.0.0.1:5173')).toEqual([]);
      expect(outbound.seen).toEqual([]);
      expect(outbound.stopped).toEqual([]);
      expect(await cspViolations(page)).toEqual([]);
    });
  }

  test('keeps guided run readings in page memory: no storage writes and nothing sent but frames', async ({ page }) => {
    const sameOriginSends: string[] = [];
    const outbound = await guardOutbound(page, PAGE_ORIGIN);
    await recordCspViolations(page);
    page.on('request', (request) => {
      if (request.url().startsWith(`${PAGE_ORIGIN}/`) && request.method() !== 'GET') {
        sameOriginSends.push(`${request.method()} ${request.url()}`);
      }
    });
    await page.addInitScript(() => {
      const writes: string[] = [];
      Object.defineProperty(globalThis, 'storageWrites', { value: writes });
      const setItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function recordSetItem(this: Storage, key: string, value: string) {
        writes.push(`storage:${key}`);
        setItem.call(this, key, value);
      };
      const open = IDBFactory.prototype.open;
      IDBFactory.prototype.open = function recordOpen(this: IDBFactory, name: string, version?: number) {
        writes.push(`indexedDB:${name}`);
        return open.call(this, name, version);
      };
      const cookie = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
      Object.defineProperty(Document.prototype, 'cookie', {
        configurable: true,
        get(this: Document) {
          return cookie?.get?.call(this) ?? '';
        },
        set(this: Document, value: string) {
          writes.push('cookie');
          cookie?.set?.call(this, value);
        },
      });
      const cacheOpen = CacheStorage.prototype.open;
      CacheStorage.prototype.open = function recordCacheOpen(this: CacheStorage, name: string) {
        writes.push(`cache:${name}`);
        return cacheOpen.call(this, name);
      };
    });
    await page.clock.install();
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await startRun(page, backend);

    backend.setHrv(hrv({ rmssd_ms: 42.3, sdnn_ms: 48.8, minute_bpm: 69.1, minute_count: 71 }));
    await pushAndConfirm(page, backend, { bpm: 69.1, quality_db: 9.3, state: 'ok' });
    await advanceRun(page, backend, 100000);
    await pushAndConfirm(page, backend, { bpm: 68.9, quality_db: 9.3, state: 'ok' });
    await advanceRunUntil(page, backend, guided.startAgain);
    await expect(guided.milestones).toHaveText(/^Done\. Heart rate 69 beats per minute\b/);

    const writes = await page.evaluate(() => [...(globalThis as unknown as { storageWrites: string[] }).storageWrites]);
    const stored = await page.evaluate(async () => ({
      local: localStorage.length,
      session: sessionStorage.length,
      databases: (await indexedDB.databases()).length,
      cookies: document.cookie,
    }));
    expect(writes).toEqual([]);
    expect(stored).toEqual({ local: 0, session: 0, databases: 0, cookies: '' });
    expect(backend.textMessages).toEqual([]);
    expect(sameOriginSends).toEqual([]);
    expect(outbound.seen).toEqual([]);
    expect(outbound.stopped).toEqual([]);
    expect(await cspViolations(page)).toEqual([]);
  });
});
