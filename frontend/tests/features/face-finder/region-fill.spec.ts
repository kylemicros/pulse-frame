import { expect, test } from '@playwright/test';
import { PATCH_NAMES } from '../../support/mock-backend';
import { BACKEND_FILL, FILL_MEAN_TOLERANCE, fillInBrowser } from '../../support/region-fill';

test.describe('skin region fill', () => {
  test('fills each region on fixed landmarks over a gradient with the backend region mask pixel count and mean', async ({ page }) => {
    await page.goto('/');

    const filled = await fillInBrowser(page);

    for (const name of PATCH_NAMES) {
      const found = filled[name];
      expect(found, `${name} filled`).not.toBeNull();
      expect(found?.count, `${name} pixel count`).toBe(BACKEND_FILL[name].count);
      BACKEND_FILL[name].mean.forEach((channel, index) => {
        expect(Math.abs((found?.mean[index] ?? Number.NaN) - channel), `${name} channel ${index}`).toBeLessThanOrEqual(
          FILL_MEAN_TOLERANCE,
        );
      });
    }
  });
});
