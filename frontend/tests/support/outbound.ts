import type { Page } from '@playwright/test';
import { STREAM_URL } from './mock-backend';

export type Outbound = { seen: string[]; stopped: string[] };

export async function guardOutbound(page: Page, origin: string): Promise<Outbound> {
  const outbound: Outbound = { seen: [], stopped: [] };
  const pageHost = new URL(origin).host;
  const own = (url: URL): boolean => url.origin === origin || url.protocol === 'data:' || url.protocol === 'blob:';
  const allowedSocket = (address: string): boolean => address === STREAM_URL || new URL(address).host === pageHost;
  page.on('request', (request) => {
    if (!own(new URL(request.url()))) {
      outbound.seen.push(request.url());
    }
  });
  page.on('websocket', (socket) => {
    if (!allowedSocket(socket.url())) {
      outbound.seen.push(socket.url());
    }
  });
  await page.route(
    (url) => !own(url),
    (route) => {
      outbound.stopped.push(route.request().url());
      return route.abort('blockedbyclient');
    },
  );
  return outbound;
}
