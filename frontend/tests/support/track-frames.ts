import { expect, type Page } from '@playwright/test';
import { timingSince } from './frame-timing';
import { guidedPage, openGuidedRun, startRun } from './guided-page';
import { installLitCamera } from './lit-camera';
import { MockBackend, type FrameSource } from './mock-backend';
import { pageNow, type CadenceWindow } from './page-helpers';
import type { FrameSend } from './socket-recorder';

const TRACK_SETUP_PASS_BUDGET_MS = 8000;

export const FRAME_SOURCES: FrameSource[] = ['video element', 'camera track'];

export type TrackWatch = { processorAttempts: number; workerAttempts: number; workerUrls: string[]; workersEnded: number };

type TrackWatchWindow = Window & { trackWatch: TrackWatch; trackWorkers: Worker[] };

type CallbackCounts = { fired: number; delivered: number };

type CallbackWindow = Window & { frameCallbackCounts: CallbackCounts };

export type HandedFrame = { at: number; timestampUs: number; kind: 'fresh' | 'repeat' | 'back' };

type HandedWindow = Window & { handedTrackFrames: HandedFrame[] };

type ProcessorClass = new (init: unknown) => { readable: ReadableStream<VideoFrame> };

export type TrackStamps = { shiftMs: number; repeatEvery: number; backEvery: number; backMs: number };

export type TrackFailure =
  | 'the frame worker cannot start'
  | 'the track processor cannot start'
  | 'the frame worker fails before its first frame';

export async function watchTrackReading(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const watch: TrackWatch = { processorAttempts: 0, workerAttempts: 0, workerUrls: [], workersEnded: 0 };
    const workers: Worker[] = [];
    Object.defineProperty(globalThis, 'trackWatch', { value: watch });
    Object.defineProperty(globalThis, 'trackWorkers', { value: workers });
    const Processor = Reflect.get(globalThis, 'MediaStreamTrackProcessor') as ProcessorClass | undefined;
    if (Processor !== undefined) {
      class WatchedProcessor extends Processor {
        constructor(init: unknown) {
          watch.processorAttempts += 1;
          super(init);
        }
      }
      Object.defineProperty(globalThis, 'MediaStreamTrackProcessor', {
        value: WatchedProcessor,
        configurable: true,
        writable: true,
      });
    }
    const NativeWorker = globalThis.Worker;
    class WatchedWorker extends NativeWorker {
      constructor(url: string | URL, options?: WorkerOptions) {
        watch.workerAttempts += 1;
        super(url, options);
        watch.workerUrls.push(String(url));
        workers.push(this);
      }

      override terminate(): void {
        watch.workersEnded += 1;
        super.terminate();
      }
    }
    Object.defineProperty(globalThis, 'Worker', { value: WatchedWorker, configurable: true, writable: true });
  });
}

export function trackWatch(page: Page): Promise<TrackWatch> {
  return page.evaluate(() => structuredClone((globalThis as unknown as TrackWatchWindow).trackWatch));
}

export async function breakTrackReading(page: Page, failure: TrackFailure): Promise<void> {
  await page.addInitScript((how) => {
    const watch = (globalThis as unknown as TrackWatchWindow).trackWatch;
    if (how === 'the frame worker cannot start') {
      const refusedWorker = function RefusedWorker(): never {
        watch.workerAttempts += 1;
        throw new DOMException('The frame worker was refused in the test', 'SecurityError');
      };
      Object.defineProperty(globalThis, 'Worker', { value: refusedWorker, configurable: true, writable: true });
      return;
    }
    if (how === 'the frame worker fails before its first frame') {
      const later = globalThis.setTimeout.bind(globalThis);
      class SilentProcessor {
        readonly readable = new ReadableStream<VideoFrame>();

        constructor() {
          watch.processorAttempts += 1;
        }
      }
      const StartedWorker = globalThis.Worker;
      class FailingWorker extends StartedWorker {
        constructor(url: string | URL, options?: WorkerOptions) {
          super(url, options);
          later(() => this.dispatchEvent(new ErrorEvent('error', { message: 'The frame worker failed in the test' })), 0);
        }
      }
      Object.defineProperty(globalThis, 'MediaStreamTrackProcessor', {
        value: SilentProcessor,
        configurable: true,
        writable: true,
      });
      Object.defineProperty(globalThis, 'Worker', { value: FailingWorker, configurable: true, writable: true });
      return;
    }
    if (Reflect.get(globalThis, 'MediaStreamTrackProcessor') === undefined) {
      throw new Error('This browser has no MediaStreamTrackProcessor to break');
    }
    const refusedProcessor = function RefusedProcessor(): never {
      watch.processorAttempts += 1;
      throw new TypeError('The track processor was refused in the test');
    };
    Object.defineProperty(globalThis, 'MediaStreamTrackProcessor', {
      value: refusedProcessor,
      configurable: true,
      writable: true,
    });
  }, failure);
}

export function failTrackWorker(page: Page): Promise<number> {
  return page.evaluate(() => {
    const workers = (globalThis as unknown as TrackWatchWindow).trackWorkers;
    for (const worker of workers) {
      worker.dispatchEvent(new ErrorEvent('error', { message: 'The frame worker failed in the test' }));
    }
    return workers.length;
  });
}

export async function throttleFrameCallbacks(page: Page, every: number): Promise<void> {
  await page.addInitScript((keepOneIn) => {
    const counts: CallbackCounts = { fired: 0, delivered: 0 };
    Object.defineProperty(globalThis, 'frameCallbackCounts', { value: counts });
    const request = HTMLVideoElement.prototype.requestVideoFrameCallback;
    const cancel = HTMLVideoElement.prototype.cancelVideoFrameCallback;
    const waiting = new Map<number, number>();
    let lastHandle = 0;
    HTMLVideoElement.prototype.requestVideoFrameCallback = function throttledFrameCallback(
      this: HTMLVideoElement,
      callback: VideoFrameRequestCallback,
    ) {
      lastHandle += 1;
      const handle = lastHandle;
      const wait = (video: HTMLVideoElement) => {
        waiting.set(
          handle,
          request.call(video, (now, metadata) => {
            counts.fired += 1;
            if (counts.fired % keepOneIn !== 0) {
              wait(video);
              return;
            }
            waiting.delete(handle);
            counts.delivered += 1;
            callback(now, metadata);
          }),
        );
      };
      wait(this);
      return handle;
    };
    HTMLVideoElement.prototype.cancelVideoFrameCallback = function cancelThrottledFrameCallback(
      this: HTMLVideoElement,
      handle: number,
    ) {
      const real = waiting.get(handle);
      if (real !== undefined) {
        cancel.call(this, real);
        waiting.delete(handle);
      }
    };
  }, every);
}

export function frameCallbackCounts(page: Page): Promise<CallbackCounts> {
  return page.evaluate(() => ({ ...(globalThis as unknown as CallbackWindow).frameCallbackCounts }));
}

export async function stampTrackFrames(page: Page, stamps: TrackStamps): Promise<void> {
  await page.addInitScript(({ shiftMs, repeatEvery, backEvery, backMs }) => {
    const Processor = Reflect.get(globalThis, 'MediaStreamTrackProcessor') as ProcessorClass | undefined;
    if (Processor === undefined) {
      throw new Error('This browser has no MediaStreamTrackProcessor to stamp');
    }
    const handed: HandedFrame[] = [];
    Object.defineProperty(globalThis, 'handedTrackFrames', { value: handed });
    const later = globalThis.setTimeout.bind(globalThis);
    const closeAfterMs = 100;
    class StampedProcessor {
      readonly readable: ReadableStream<VideoFrame>;

      constructor(init: unknown) {
        const real = new Processor(init);
        let count = 0;
        let last: number | null = null;
        this.readable = real.readable.pipeThrough(
          new TransformStream<VideoFrame, VideoFrame>({
            transform(frame, controller) {
              count += 1;
              const at = performance.now();
              let kind: HandedFrame['kind'] = 'fresh';
              let timestampUs = Math.round((at + shiftMs) * 1000);
              if (last !== null && count % repeatEvery === 0) {
                kind = 'repeat';
                timestampUs = last;
              } else if (last !== null && count % backEvery === 0) {
                kind = 'back';
                timestampUs = last - backMs * 1000;
              }
              const stamped = new VideoFrame(frame, { timestamp: timestampUs });
              frame.close();
              last = timestampUs;
              handed.push({ at, timestampUs, kind });
              controller.enqueue(stamped);
              later(() => stamped.close(), closeAfterMs);
            },
          }),
        );
      }
    }
    Object.defineProperty(globalThis, 'MediaStreamTrackProcessor', {
      value: StampedProcessor,
      configurable: true,
      writable: true,
    });
  }, stamps);
}

export function handedTrackFrames(page: Page): Promise<HandedFrame[]> {
  return page.evaluate(() => structuredClone((globalThis as unknown as HandedWindow).handedTrackFrames));
}

export type SendWindow = { from: number; to: number; sends: FrameSend[]; videoDraws: number; cameraPresents: number };

export async function sendsOver(page: Page, warmMs: number, windowMs: number): Promise<SendWindow> {
  const from = (await pageNow(page)) + warmMs;
  const to = from + windowMs;
  await page.waitForFunction((until) => performance.now() >= until, to);
  const { sends, draws } = await timingSince(page, 0);
  const presents = await page.evaluate(() => [...(globalThis as unknown as CadenceWindow).cameraPresents]);
  const inWindow = (at: number) => at >= from && at < to;
  return {
    from,
    to,
    sends: sends.filter((send) => inWindow(send.at)),
    videoDraws: draws.filter((draw) => inWindow(draw.at)).length,
    cameraPresents: presents.filter(inWindow).length,
  };
}

export async function videoDrawsOnPage(page: Page): Promise<number> {
  return (await timingSince(page, 0)).draws.length;
}

export async function prepareTrackSession(page: Page): Promise<MockBackend> {
  const backend = await MockBackend.attach(page, 'browser', 'camera track');
  await watchTrackReading(page);
  await installLitCamera(page, 'even');
  return backend;
}

export async function startTrackSession(page: Page, backend: MockBackend): Promise<void> {
  const guided = guidedPage(page);
  await openGuidedRun(page);
  await guided.start.click();
  await expect.poll(() => backend.frames.length).toBeGreaterThan(1);
  await expect(guided.warmUpTimer).toBeVisible({ timeout: TRACK_SETUP_PASS_BUDGET_MS });
  expect((await trackWatch(page)).workerUrls.length, 'frame workers started').toBeGreaterThanOrEqual(1);
  expect(await videoDrawsOnPage(page), 'video frames drawn on the page while reading the track').toBe(0);
}

export async function startRunReading(page: Page, source: FrameSource): Promise<MockBackend> {
  if (source === 'camera track') {
    const backend = await prepareTrackSession(page);
    await startTrackSession(page, backend);
    return backend;
  }
  const backend = await MockBackend.attach(page);
  await startRun(page, backend);
  return backend;
}

export function perSecond(count: number, windowMs: number): number {
  return (count * 1000) / windowMs;
}

export function mostInAnySecond(times: number[]): number {
  return Math.max(0, ...times.map((start) => times.filter((time) => time >= start && time < start + 1000).length));
}
