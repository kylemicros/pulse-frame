import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { FRONTEND_ROOT } from './built-preview';

export const FIXTURES = join(FRONTEND_ROOT, '..', 'backend', 'tests', 'fixtures');

export type Tolerance = { abs: number; rel: number };

export const EXACT: Tolerance = { abs: 0, rel: 0 };

export function readIndex<T>(path: string): T {
  expect(existsSync(path), `golden index ${path}`).toBe(true);
  return JSON.parse(readFileSync(path, 'utf8')) as T;
}

export function readPart<T>(name: string): T {
  const path = join(FIXTURES, name);
  expect(existsSync(path), `golden part ${path}`).toBe(true);
  return JSON.parse(readFileSync(path, 'utf8')) as T;
}

export function isClose(expected: number, actual: number, tolerance: Tolerance): boolean {
  if (expected === actual || (Number.isNaN(expected) && Number.isNaN(actual))) {
    return true;
  }
  if (!Number.isFinite(expected) || !Number.isFinite(actual)) {
    return false;
  }
  const allowed = Math.max(tolerance.abs, tolerance.rel * Math.max(Math.abs(expected), Math.abs(actual)));
  return Math.abs(expected - actual) <= allowed;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function mismatches(expected: unknown, actual: unknown, tolerance: Tolerance, path = '$'): string[] {
  if (typeof expected === 'number' && typeof actual === 'number') {
    return isClose(expected, actual, tolerance) ? [] : [`${path}: expected ${expected}, got ${actual}`];
  }
  if (Array.isArray(expected) && Array.isArray(actual)) {
    if (expected.length !== actual.length) {
      return [`${path}: expected length ${expected.length}, got ${actual.length}`];
    }
    return expected.flatMap((item, index) => mismatches(item, actual[index], tolerance, `${path}[${index}]`));
  }
  if (isRecord(expected) && isRecord(actual)) {
    const expectedKeys = Object.keys(expected).toSorted();
    const actualKeys = Object.keys(actual).toSorted();
    if (expectedKeys.join() !== actualKeys.join()) {
      return [`${path}: expected keys ${expectedKeys.join()}, got ${actualKeys.join()}`];
    }
    return expectedKeys.flatMap((key) => mismatches(expected[key], actual[key], tolerance, `${path}.${key}`));
  }
  if (expected === actual) {
    return [];
  }
  return [`${path}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`];
}

const SHOWN_MISMATCHES = 5;

export function expectNoMismatches(found: string[], what: string): void {
  expect(found.slice(0, SHOWN_MISMATCHES), `${what}: ${found.length} values outside the bound`).toEqual([]);
}

export function expectClose(expected: unknown, actual: unknown, tolerance: Tolerance, what: string): void {
  expectNoMismatches(mismatches(expected, actual, tolerance), what);
}

const P95 = 0.95;
const MEDIAN = 0.5;

export function percentile(values: number[], share: number): number {
  const sorted = values.toSorted((left, right) => left - right);
  const at = Math.min(sorted.length - 1, Math.max(0, Math.ceil(share * sorted.length) - 1));
  return sorted[at];
}

export function describeCost(what: string, spentMs: number[]): string {
  return `${what}: median ${percentile(spentMs, MEDIAN).toFixed(1)} ms, p95 ${percentile(spentMs, P95).toFixed(1)} ms, max ${Math.max(...spentMs).toFixed(1)} ms over ${spentMs.length}`;
}

const ENCODED_NUMBERS: Record<string, number> = {
  NaN: Number.NaN,
  Infinity: Number.POSITIVE_INFINITY,
  '-Infinity': Number.NEGATIVE_INFINITY,
};

export function decodedArgs(value: unknown): unknown {
  if (typeof value === 'string' && value in ENCODED_NUMBERS) {
    return ENCODED_NUMBERS[value];
  }
  if (Array.isArray(value)) {
    return value.map(decodedArgs);
  }
  if (typeof value === 'object' && value !== null) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, decodedArgs(item)]));
  }
  return value;
}
