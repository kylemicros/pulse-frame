import { expect, test } from '@playwright/test';
import { expectClose } from '../../support/golden-parts';
import { PULSE_GOLDENS, PULSE_MODULES, PULSE_TOLERANCES } from '../../support/pulse-goldens';

type Gated = { share: number; moving: boolean };

test.describe('motion gate in the browser', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  for (const track of PULSE_GOLDENS.motion) {
    test(`flags motion on the ${track.name} landmark track exactly where the backend motion gate does, with the same share of face width`, async ({ page }) => {
      const gated = await page.evaluate(
        async ({ path, frames }) => {
          const { MotionGate } = await import(path);
          const gate = new MotionGate();
          return frames.map((frame): Gated => {
            const landmarks = frame.points.map(([x, y]) => ({ x, y }));
            const moving: boolean = gate.update(landmarks, frame.width, frame.height, frame.timestampMs);
            return { share: gate.share, moving };
          });
        },
        { path: PULSE_MODULES.motion, frames: track.frames },
      );

      expect(gated.map((frame) => frame.moving), 'moving on each frame').toEqual(track.expected.map((frame) => frame.moving));
      expectClose(
        track.expected.map((frame) => frame.share),
        gated.map((frame) => frame.share),
        PULSE_TOLERANCES.motionShare,
        'share of face width moved',
      );
    });
  }
});
