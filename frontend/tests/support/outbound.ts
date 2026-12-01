import type { Page } from '@playwright/test';
import { STREAM_URL } from './mock-backend';

export type Outbound = { seen: string[]; stopped: string[] };

const STATS_PATH = '/v1/log';
const STATS_REFUSALS_ALLOWED = 1;
const LOOPBACK_HOSTNAMES = new Set(['127.0.0.1', 'localhost', '[::1]']);

export const THIRD_PARTY_PROBE = 'https://storage.googleapis.com/probe';

function isStatsRefusal(violation: string, origin: string): boolean {
  const [directive, blocked] = violation.split(' ');
  if (directive !== 'connect-src' || !URL.canParse(blocked)) {
    return false;
  }
  const url = new URL(blocked);
  return url.origin !== origin && !LOOPBACK_HOSTNAMES.has(url.hostname) && url.pathname === STATS_PATH;
}

export function statsRefusals(violations: string[], origin: string): string[] {
  return violations.filter((violation) => isStatsRefusal(violation, origin));
}

export function unexpectedViolations(violations: string[], origin: string): string[] {
  const refusals = statsRefusals(violations, origin);
  const others = violations.filter((violation) => !isStatsRefusal(violation, origin));
  return refusals.length > STATS_REFUSALS_ALLOWED ? [...others, ...refusals] : others;
}

export type PageSockets = 'stream only' | 'stream and dev server';

export async function guardOutbound(page: Page, origin: string, sockets: PageSockets = 'stream only'): Promise<Outbound> {
  const outbound: Outbound = { seen: [], stopped: [] };
  const pageHost = new URL(origin).host;
  const own = (url: URL): boolean => url.origin === origin || url.protocol === 'data:' || url.protocol === 'blob:';
  const allowedSocket = (address: string): boolean =>
    address === STREAM_URL || (sockets === 'stream and dev server' && new URL(address).host === pageHost);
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

export function plantFetch(page: Page, url: string): Promise<string> {
  return page.evaluate(async (target) => {
    const [outcome] = await Promise.allSettled([fetch(target, { method: 'POST', body: '{}', mode: 'no-cors' })]);
    if (outcome.status === 'fulfilled') {
      return 'sent';
    }
    return outcome.reason instanceof TypeError ? 'refused' : 'failed otherwise';
  }, url);
}
