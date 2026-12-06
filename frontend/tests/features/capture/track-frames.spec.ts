import { expect, test, type Page } from '@playwright/test';
import { gapsBetween } from '../../support/frame-timing';
import { FRAME_SPACING_MS, guidedPage, openGuidedRun } from '../../support/guided-page';
import { MockBackend } from '../../support/mock-backend';
import { installLitCamera } from '../../support/lit-camera';
import { cameraTrackStates, pageNow, spyOnCamera } from '../../support/page-helpers';
import {
  breakTrackReading,
  failTrackWorker,
  frameCallbackCounts,
  handedTrackFrames,
  mostInAnySecond,
  perSecond,
  sendsOver,
  stampTrackFrames,
  throttleFrameCallbacks,
  trackWatch,
  watchTrackReading,
  type HandedFrame,
  type TrackFailure,
  type TrackStamps,
  type TrackWatch,
} from '../../support/track-frames';

const WARM_MS = 1500;
const WINDOW_MS = 3000;
const KEEP_ONE_IN = 3;
const TRACK_MIN_SHARE = 0.8;
const THROTTLED_MAX_PER_SECOND = 15;
const CAMERA_SPEED_LINE_PER_SECOND = 20;
const BACKEND_ADMITS_PER_SECOND = 30;
const STAMP_LAG_MAX_MS = 200;
const REPLY_DELAY_MS = 60;
const DELAYED_MIN_SENDS = 20;
const STAMPED_MIN_SENDS = 20;
const FIRST_FRAMES = 5;
const CAMERA_FRAME_MS = 1000 / 30;
const SAME_MS = 0.002;
const QUIET_AFTER_FAILURE_MS = 500;
const STAMPS: TrackStamps = { shiftMs: 3_600_000, repeatEvery: 4, backEvery: 7, backMs: 5 };
const MIN_SHAPED_FRAMES = 3;
const FAILURES: Record<TrackFailure, (watch: TrackWatch) => number> = {
  'the frame worker cannot start': (watch) => watch.workerAttempts,
  'the track processor cannot start': (watch) => watch.processorAttempts,
  'the frame worker fails before its first frame': (watch) => watch.workerUrls.length,
};

type TrackRun = {
  trackProcessor?: boolean;
  keepOneIn?: number;
  replyDelayMs?: number;
  stamps?: TrackStamps;
  failure?: TrackFailure;
};

async function openTrackRun(page: Page, run: TrackRun = {}): Promise<MockBackend> {
  const backend = await MockBackend.attach(page, 'browser', run.trackProcessor === false ? 'video element' : 'camera track');
  await watchTrackReading(page);
  if (run.stamps !== undefined) {
    await stampTrackFrames(page, run.stamps);
  }
  if (run.failure !== undefined) {
    await breakTrackReading(page, run.failure);
  }
  if (run.keepOneIn !== undefined) {
    await throttleFrameCallbacks(page, run.keepOneIn);
  }
  await installLitCamera(page, 'even');
  await spyOnCamera(page);
  backend.setReplyDelay(run.replyDelayMs ?? 0);
  await openGuidedRun(page);
  await guidedPage(page).start.click();
  return backend;
}

function sentWhileAwaitingReply(backend: MockBackend): number[] {
  return backend.frames.filter((frame) => frame.arrivedWhileAwaitingReply).map((frame) => frame.captureMs);
}

function wholeMsDrops(stamps: number[]): number[] {
  return gapsBetween(stamps.map((stamp) => Math.floor(stamp))).filter((gap) => gap <= 0);
}

async function expectTrackPath(page: Page): Promise<void> {
  const watch = await trackWatch(page);
  expect(watch.processorAttempts, 'track processors made').toBeGreaterThanOrEqual(1);
  expect(watch.workerUrls.length, 'frame workers started').toBeGreaterThanOrEqual(1);
}

async function expectSessionEnded(page: Page, backend: MockBackend): Promise<void> {
  const guided = guidedPage(page);
  await expect(guided.main.getByText('Ref: FRAME_CAPTURE_FAILED', { exact: true })).toBeVisible();
  await expect(guided.startAgain).toBeVisible();
  await expect(guided.start).toHaveCount(0);
  await expect.poll(() => cameraTrackStates(page)).toEqual(expect.arrayContaining(['ended']));
  expect((await cameraTrackStates(page)).every((state) => state === 'ended'), 'every camera track ended').toBe(true);
  await expect.poll(() => backend.openConnections().length).toBe(0);
}

function matchedFrame(fresh: HandedFrame[], stamp: number): HandedFrame | undefined {
  return fresh.findLast((frame) => frame.at <= stamp + SAME_MS);
}

test.describe('camera frames read from the camera track', () => {
  test("keeps sending at least 0.8 of the camera's frames when the video frame callback brings only one frame in three", async ({
    page,
  }) => {
    const backend = await openTrackRun(page, { keepOneIn: KEEP_ONE_IN });
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);
    const before = await frameCallbackCounts(page);

    const measured = await sendsOver(page, WARM_MS, WINDOW_MS);

    const after = await frameCallbackCounts(page);
    const delivered = after.delivered - before.delivered;
    expect(measured.cameraPresents, 'camera frames presented in the window').toBeGreaterThan(0);
    expect(measured.sends.length, `frames sent against ${measured.cameraPresents} camera frames`).toBeGreaterThanOrEqual(
      TRACK_MIN_SHARE * measured.cameraPresents,
    );
    expect(
      perSecond(measured.sends.length, WINDOW_MS),
      'frames sent a second against video frame callbacks delivered a second',
    ).toBeGreaterThan(2 * perSecond(delivered, WARM_MS + WINDOW_MS));
    await expectTrackPath(page);
    await expect(guidedPage(page).alert).toHaveCount(0);
  });

  test('drops to the throttled callback rate, under 15 frames a second, when the browser cannot read frames from the camera track', async ({
    page,
  }) => {
    const backend = await openTrackRun(page, { trackProcessor: false, keepOneIn: KEEP_ONE_IN });
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);
    const before = await frameCallbackCounts(page);

    const measured = await sendsOver(page, WARM_MS, WINDOW_MS);

    const after = await frameCallbackCounts(page);
    const delivered = after.delivered - before.delivered;
    expect(perSecond(measured.sends.length, WINDOW_MS), 'frames sent a second').toBeLessThan(THROTTLED_MAX_PER_SECOND);
    expect(measured.sends.length, 'frames sent against video frame callbacks delivered').toBeLessThanOrEqual(delivered);
    expect(after.fired - before.fired, 'video frame callbacks fired against those delivered').toBeGreaterThanOrEqual(
      (KEEP_ONE_IN - 1) * delivered,
    );
    expect((await trackWatch(page)).workerAttempts, 'frame workers tried').toBe(0);
  });

  test('sends one frame at a time, at least 34 ms apart, stamped on the page clock with rising whole ms, from a 30 fps camera and replies that come straight back', async ({
    page,
  }) => {
    const backend = await openTrackRun(page);
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);

    const measured = await sendsOver(page, WARM_MS, WINDOW_MS);

    await expectTrackPath(page);
    expect(measured.videoDraws, 'video frames drawn on the page while reading the track').toBe(0);
    expect(perSecond(measured.sends.length, WINDOW_MS), 'frames sent a second').toBeGreaterThanOrEqual(
      CAMERA_SPEED_LINE_PER_SECOND,
    );
    const sendTimes = measured.sends.map((send) => send.at);
    expect(Math.min(...gapsBetween(sendTimes)), 'closest two sends, in ms').toBeGreaterThanOrEqual(FRAME_SPACING_MS);
    expect(mostInAnySecond(sendTimes), 'most frames sent in any 1000 ms').toBeLessThanOrEqual(BACKEND_ADMITS_PER_SECOND);
    expect(wholeMsDrops(backend.frames.map((frame) => frame.captureMs)), 'whole ms stamps that did not rise').toEqual([]);
    for (const [index, send] of measured.sends.entries()) {
      expect(send.captureMs, `frame ${index} stamp against its send time`).toBeLessThanOrEqual(send.at);
      expect(send.at - send.captureMs, `frame ${index} send time minus its stamp, in ms`).toBeLessThan(STAMP_LAG_MAX_MS);
    }
    expect(sentWhileAwaitingReply(backend), 'frames sent while a reply was awaited').toEqual([]);
    expect(backend.textMessages).toEqual([]);
    await expect(guidedPage(page).alert).toHaveCount(0);
  });

  test('waits for each reply before sending the next frame read from the camera track when replies take 60 ms', async ({
    page,
  }) => {
    const backend = await openTrackRun(page, { replyDelayMs: REPLY_DELAY_MS });
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);

    const measured = await sendsOver(page, WARM_MS, WINDOW_MS);

    await expectTrackPath(page);
    expect(measured.videoDraws, 'video frames drawn on the page while reading the track').toBe(0);
    expect(measured.sends.length, `frames sent in ${WINDOW_MS} ms`).toBeGreaterThanOrEqual(DELAYED_MIN_SENDS);
    expect(Math.min(...gapsBetween(measured.sends.map((send) => send.at))), 'closest two sends, in ms').toBeGreaterThanOrEqual(
      REPLY_DELAY_MS,
    );
    expect(sentWhileAwaitingReply(backend), 'frames sent while a reply was awaited').toEqual([]);
    expect(wholeMsDrops(backend.frames.map((frame) => frame.captureMs)), 'whole ms stamps that did not rise').toEqual([]);
  });

  test("stamps each frame with its track timestamp moved onto the page clock by the lowest offset seen so far, and never sends a repeated or older timestamp", async ({
    page,
  }) => {
    const backend = await openTrackRun(page, { stamps: STAMPS });
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);

    const measured = await sendsOver(page, WARM_MS, WINDOW_MS);

    const handed = await handedTrackFrames(page);
    expect(handed.filter((frame) => frame.kind === 'repeat').length, 'frames handed with a repeated timestamp').toBeGreaterThanOrEqual(
      MIN_SHAPED_FRAMES,
    );
    expect(handed.filter((frame) => frame.kind === 'back').length, 'frames handed with an older timestamp').toBeGreaterThanOrEqual(
      MIN_SHAPED_FRAMES,
    );
    expect(wholeMsDrops(backend.frames.map((frame) => frame.captureMs)), 'whole ms stamps that did not rise').toEqual([]);
    expect(measured.sends.length, `frames sent in ${WINDOW_MS} ms`).toBeGreaterThanOrEqual(STAMPED_MIN_SENDS);
    const fresh = handed.filter((frame) => frame.kind === 'fresh');
    const offsets: number[] = [];
    const pictures: number[] = [];
    for (const [index, send] of measured.sends.entries()) {
      const frame = matchedFrame(fresh, send.captureMs);
      expect(frame, `frame ${index} matches a frame handed out by the track`).toBeDefined();
      const offset = send.captureMs - (frame?.at ?? Number.NaN);
      expect(offset, `frame ${index} stamp after its handed out time, in ms`).toBeGreaterThanOrEqual(-SAME_MS);
      expect(offset, `frame ${index} stamp after its handed out time, in ms`).toBeLessThan(CAMERA_FRAME_MS);
      expect(send.captureMs, `frame ${index} stamp against its send time`).toBeLessThanOrEqual(send.at);
      offsets.push(offset);
      pictures.push(frame?.at ?? Number.NaN);
    }
    expect(
      gapsBetween(offsets).filter((rise) => rise > SAME_MS),
      'offsets that rose instead of keeping the lowest seen',
    ).toEqual([]);
    expect(new Set(pictures).size, 'distinct track frames among the frames sent').toBe(pictures.length);
    expect(backend.textMessages).toEqual([]);
    await expect(guidedPage(page).alert).toHaveCount(0);
  });

  test('stops the frame worker and the camera when Stop is pressed while frames are read from the camera track', async ({
    page,
  }) => {
    const backend = await openTrackRun(page);
    const guided = guidedPage(page);
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);
    await expectTrackPath(page);

    await guided.stop.click();

    await expect(guided.start).toBeVisible();
    await expect.poll(async () => (await trackWatch(page)).workersEnded, 'frame workers ended').toBeGreaterThanOrEqual(1);
    await expect.poll(() => cameraTrackStates(page)).toEqual(expect.arrayContaining(['ended']));
    expect((await cameraTrackStates(page)).every((state) => state === 'ended'), 'every camera track ended').toBe(true);
    await expect.poll(() => backend.openConnections().length).toBe(0);
  });

  for (const [failure, attemptsOf] of Object.entries(FAILURES) as Array<[TrackFailure, (watch: TrackWatch) => number]>) {
    test(`falls back to the video frame callback when ${failure}`, async ({ page }) => {
      const backend = await openTrackRun(page, { failure });
      const guided = guidedPage(page);

      await expect.poll(() => backend.frames.length, 'frames sent after falling back').toBeGreaterThan(FIRST_FRAMES);

      expect(attemptsOf(await trackWatch(page)), `tries to read the track before ${failure}`).toBeGreaterThanOrEqual(1);
      const measured = await sendsOver(page, 0, WINDOW_MS);
      expect(measured.videoDraws, 'video frames drawn on the page after falling back').toBeGreaterThan(0);
      expect(Math.min(...gapsBetween(measured.sends.map((send) => send.at))), 'closest two sends, in ms').toBeGreaterThanOrEqual(
        FRAME_SPACING_MS,
      );
      expect(wholeMsDrops(backend.frames.map((frame) => frame.captureMs)), 'whole ms stamps that did not rise').toEqual([]);
      await expect(guided.main.getByText('Ref: FRAME_CAPTURE_FAILED', { exact: true })).toHaveCount(0);
      await expect(guided.alert).toHaveCount(0);
    });
  }

  test('ends the session with FRAME_CAPTURE_FAILED when the frame worker fails after frames were sent', async ({ page }) => {
    const backend = await openTrackRun(page);
    await expect.poll(() => backend.frames.length).toBeGreaterThan(FIRST_FRAMES);

    expect(await failTrackWorker(page), 'frame workers told to fail').toBeGreaterThanOrEqual(1);

    await expectSessionEnded(page, backend);
    const sent = backend.frames.length;
    const quietUntil = (await pageNow(page)) + QUIET_AFTER_FAILURE_MS;
    await page.waitForFunction((until) => performance.now() >= until, quietUntil);
    expect(backend.frames.length, 'frames sent after the session ended').toBe(sent);
  });
});
