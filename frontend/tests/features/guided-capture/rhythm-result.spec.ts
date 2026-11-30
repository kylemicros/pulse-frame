import { expect, test, type Locator, type Page } from '@playwright/test';
import { barRect, pageExtent, rectOf, shell } from '../../support/app-shell';
import { backgroundBehind, contrastRatio } from '../../support/brand';
import {
  advanceRun,
  advanceRunUntil,
  advanceStalledRunUntil,
  expectCurrentStep,
  expectQuietRef,
  guidedPage,
  setHrvAndConfirm,
  startRun,
  termLines,
} from '../../support/guided-page';
import { hrv, MockBackend, rhythmHrv } from '../../support/mock-backend';
import { CODED_ALERT_TEXT } from '../../support/page-helpers';
import { PAGE_BACKGROUND, pageBackground } from '../../support/settings';
import {
  bpmLine,
  clippedOrScrolling,
  drawnTextSizes,
  fontPx,
  ms,
  reachResult,
  READING_SIZE_PX,
  resultHero,
  RHYTHM_BPM,
  RHYTHM_LABEL,
  RHYTHM_LEAD,
  RHYTHM_READING,
  RHYTHM_SPOKEN,
  RHYTHM_TITLE,
  RHYTHM_WINDOW_LINE,
  scrollPageToTop,
  WATCH_TIP,
} from '../../support/result-states';

const BEAT_TO_BEAT = 'Beat to beat variation';
const OVERALL = 'Overall rhythm variation';
const NOT_THIS_TIME = 'Not enough beats this time';
const AVERAGE_LINE = 'Average over the last counted minute.';
const BEAT_TITLE = 'Done. Nice sitting.';
const NO_READING_TITLE = 'Done, but no reading this time.';
const NO_READING_LINE =
  'Not enough steady beats came through in the last counted minute. Hold still with your shoulders loose, then press Start again.';
const EARLIER_NUMBERS = /\b(39|45|68)\b/;
const TEXT_CONTRAST = 4.5;

const VIEWPORTS = [
  { name: 'desktop', size: { width: 1280, height: 800 } },
  { name: 'tablet', size: { width: 820, height: 1180 } },
  { name: 'phone', size: { width: 390, height: 844 } },
] as const;

const THEMES = ['light', 'dark'] as const;

function textColour(locator: Locator): Promise<string> {
  return locator.evaluate((element) => getComputedStyle(element).color);
}

async function expectReadable(locator: Locator, what: string): Promise<void> {
  await expect(locator).toBeVisible();
  const colour = await textColour(locator);
  const background = await backgroundBehind(locator);
  expect(contrastRatio(colour, background), `${what}: ${colour} on ${background}`).toBeGreaterThanOrEqual(
    TEXT_CONTRAST,
  );
}

async function expectRhythmCard(page: Page): Promise<void> {
  const guided = guidedPage(page);
  const hero = resultHero(page);
  await expect(hero.hero).toBeVisible();
  await expect(hero.rhythmLabel).toBeVisible();
  await expect(hero.number(RHYTHM_BPM)).toBeVisible();
  await expect(hero.rhythmWindowLine).toBeVisible();
  await expect(guided.headline(RHYTHM_TITLE)).toBeVisible();
}

test.describe('the rhythm reading result', () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test('labels a rhythm reading "Heart rate, from the rhythm" with its heart rate rounded half up and the rhythm window line', async ({
    page,
  }) => {
    await reachResult(page, RHYTHM_READING);
    const guided = guidedPage(page);
    const hero = resultHero(page);

    await expectRhythmCard(page);
    await expectCurrentStep(page, 'Result');
    await expect(guided.main.getByRole('definition').filter({ hasText: 'BPM' })).toHaveText(
      new RegExp(`^\\s*${RHYTHM_BPM}\\s*BPM\\s*$`),
    );
    await expect.poll(() => termLines(hero.hero, RHYTHM_LABEL)).toEqual([bpmLine(RHYTHM_BPM), RHYTHM_WINDOW_LINE]);
    await expect.poll(() => termLines(guided.main, 'Heart rate')).toEqual(['0 terms named Heart rate']);
    await expect(guided.main.getByText(RHYTHM_LABEL, { exact: true })).toHaveCount(1);
    await expect(guided.main.getByText(AVERAGE_LINE)).toHaveCount(0);
    await expect(guided.main).not.toContainText(/likely/i);
    await expect(guided.main).not.toContainText(/\b66(\.5)?\b/);
  });

  test('shows both variation tiles as "Not enough beats this time" with no window line and no ms line, even after earlier beat values', async ({
    page,
  }) => {
    await reachResult(page, RHYTHM_READING);
    const guided = guidedPage(page);
    const hero = resultHero(page);
    await expectRhythmCard(page);

    await expect.poll(() => termLines(hero.hero, BEAT_TO_BEAT)).toEqual([NOT_THIS_TIME]);
    await expect.poll(() => termLines(hero.hero, OVERALL)).toEqual([NOT_THIS_TIME]);
    await expect(hero.hero.getByText(NOT_THIS_TIME, { exact: true })).toHaveCount(2);
    await expect(hero.variationLine).toHaveCount(0);
    await expect(guided.main.getByRole('definition').filter({ hasText: /\bms\b/ })).toHaveCount(0);
    await expect(guided.main).not.toContainText(EARLIER_NUMBERS);
    await expect(guided.main).not.toContainText(/RMSSD|SDNN/);
  });

  test('titles the side panel "Done. Read from the rhythm." with the plain lead and the watch tip, and no Ref line', async ({
    page,
  }) => {
    await reachResult(page, RHYTHM_READING);
    const guided = guidedPage(page);
    const panel = shell(page).panel;
    await expectRhythmCard(page);

    await expect(panel.getByRole('heading', { name: RHYTHM_TITLE, exact: true })).toBeVisible();
    await expect(panel.getByText(RHYTHM_LEAD, { exact: true })).toBeVisible();
    await expect(panel.getByText(WATCH_TIP)).toBeVisible();
    const lead = await rectOf(panel.getByText(RHYTHM_LEAD, { exact: true }));
    const tip = await rectOf(panel.getByText(WATCH_TIP));
    expect(tip.top, 'the watch tip comes after the lead').toBeGreaterThanOrEqual(lead.bottom - 1);
    await expect(guided.main.getByText(/^Ref: /)).toHaveCount(0);
    await expect(guided.main).not.toContainText(CODED_ALERT_TEXT);
    await expect(guided.alert).toHaveCount(0);
    await expect(guided.headline(BEAT_TITLE)).toHaveCount(0);
    await expect(guided.headline(NO_READING_TITLE)).toHaveCount(0);
    await expect(resultHero(page).noReading).toHaveCount(0);
    await expect(guided.startAgain).toBeVisible();
  });

  test('says the done status once as a rhythm reading, with no variation clauses', async ({ page }) => {
    await reachResult(page, RHYTHM_READING);
    const guided = guidedPage(page);
    await expectRhythmCard(page);

    await expect(guided.milestones).toHaveText(RHYTHM_SPOKEN);
    await expect(guided.milestones).not.toContainText(/variation|likely|milliseconds/i);
  });

  test('keeps the beat reading exactly as built when the last message names beats', async ({ page }) => {
    await reachResult(
      page,
      hrv({ rmssd_ms: 41.2, sdnn_ms: 46.7, minute_bpm: 67.8, minute_count: 72, basis: 'beats' }),
    );
    const guided = guidedPage(page);

    await expect(guided.headline(BEAT_TITLE)).toBeVisible();
    await expect.poll(() => termLines(guided.main, 'Heart rate')).toEqual([bpmLine(68), AVERAGE_LINE]);
    await expect.poll(() => termLines(guided.main, BEAT_TO_BEAT)).toEqual([ms(41), 'Over the whole counted part.']);
    await expect.poll(() => termLines(guided.main, OVERALL)).toEqual([ms(47), 'Last counted minute.']);
    await expect(resultHero(page).variationLine).toBeVisible();
    await expect(guided.main).not.toContainText(/from the rhythm|steady repeat/i);
    await expect(guided.headline(RHYTHM_TITLE)).toHaveCount(0);
    await expect(guided.milestones).toHaveText(
      'Done. Heart rate 68 beats per minute. Beat to beat variation 41 milliseconds. Overall rhythm variation 47 milliseconds.',
    );
  });

  test('goes by the last message: an earlier rhythm reading gives way to a later beat reading', async ({ page }) => {
    await page.clock.install();
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await startRun(page, backend);
    await advanceRunUntil(page, backend, guided.countedTimer);
    await setHrvAndConfirm(page, backend, rhythmHrv(72.4, 3));
    await advanceRun(page, backend, 60000);

    await setHrvAndConfirm(page, backend, hrv({ rmssd_ms: 35.5, minute_bpm: 70.2, minute_count: 48 }));
    await advanceRunUntil(page, backend, guided.startAgain);

    await expect(guided.headline(BEAT_TITLE)).toBeVisible();
    await expect.poll(() => termLines(guided.main, 'Heart rate')).toEqual([bpmLine(70), AVERAGE_LINE]);
    await expect(guided.main).not.toContainText(/from the rhythm|\b72(\.4)?\b/i);
    await expect(guided.milestones).toHaveText('Done. Heart rate 70 beats per minute. Beat to beat variation 36 milliseconds.');
  });

  test('shows nothing of a rhythm message while counting', async ({ page }) => {
    await page.clock.install();
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await startRun(page, backend);
    await advanceRunUntil(page, backend, guided.countedTimer);

    await setHrvAndConfirm(page, backend, rhythmHrv(66.5, 0));
    await advanceRun(page, backend, 3000, 500);

    await expect(guided.headline('Counting. Hold still.')).toBeVisible();
    await expect(guided.main).not.toContainText(/from the rhythm|steady repeat/i);
    await expect(guided.main).not.toContainText(/\b(66(\.5)?|67)\b/);
    await expect(guided.notEnoughBeats).toHaveCount(2);
    await expect(guided.main.getByText(/^Ref: /)).toHaveCount(0);
    await expect(guided.stop).toBeVisible();
  });

  test('ends with no reading, never the rhythm heart rate, when the pulse reader stalls after a rhythm message', async ({
    page,
  }) => {
    await page.clock.install();
    const backend = await MockBackend.attach(page);
    const guided = guidedPage(page);
    await startRun(page, backend);
    await advanceRunUntil(page, backend, guided.countedTimer);
    await advanceRun(page, backend, 50000);
    await setHrvAndConfirm(page, backend, RHYTHM_READING);
    await advanceRun(page, backend, 2000, 500);

    backend.holdReplies();
    await advanceStalledRunUntil(page, guided.startAgain);

    await expect(guided.headline(NO_READING_TITLE)).toBeVisible();
    await expectQuietRef(guided.main, NO_READING_LINE, 'NO_READING');
    await expect(guided.main).not.toContainText(/from the rhythm|\b(66(\.5)?|67)\b/i);
    await expect(guided.milestones).toHaveText(/^Done\. No reading this time\.?$/);
  });
});

for (const theme of THEMES) {
  for (const viewport of VIEWPORTS) {
    test.describe(`the rhythm reading result in the ${theme} theme at ${viewport.name} width`, () => {
      test.use({ viewport: viewport.size, colorScheme: theme });

      test(`lays the rhythm reading out like a beat reading, every word readable, at ${viewport.name} width in the ${theme} theme`, async ({
        page,
      }) => {
        await reachResult(page, RHYTHM_READING);
        const guided = guidedPage(page);
        const hero = resultHero(page);
        const panel = shell(page).panel;
        await expectRhythmCard(page);
        await scrollPageToTop(page);

        await expect.poll(() => pageBackground(page)).toBe(PAGE_BACKGROUND[theme]);
        const sizes = await drawnTextSizes(hero.hero);
        expect(sizes[0]?.text, 'the largest text in the card').toBe(String(RHYTHM_BPM));
        expect(sizes[1]?.px ?? 0, 'the next largest text against the heart rate').toBeLessThanOrEqual(
          (sizes[0]?.px ?? 0) * 0.6,
        );
        expect(await fontPx(hero.rhythmWindowLine), 'the window line font size').toBeGreaterThanOrEqual(READING_SIZE_PX);
        const label = await rectOf(hero.rhythmLabel);
        const number = await rectOf(hero.number(RHYTHM_BPM));
        const line = await rectOf(hero.rhythmWindowLine);
        expect(label.bottom, 'the label sits above the number').toBeLessThanOrEqual(number.top + 1);
        expect(line.top, 'the window line sits under the number').toBeGreaterThanOrEqual(number.bottom - 1);
        expect(await clippedOrScrolling(hero.hero), 'parts of the card that scroll or clip').toEqual([]);
        const extent = await pageExtent(page);
        expect(extent.scrollWidth, 'the page scrolls sideways').toBeLessThanOrEqual(extent.innerWidth);

        await expectReadable(hero.rhythmLabel, 'the label');
        await expectReadable(hero.number(RHYTHM_BPM), 'the heart rate');
        await expectReadable(hero.rhythmWindowLine, 'the window line');
        await expectReadable(hero.hero.getByText(NOT_THIS_TIME, { exact: true }).first(), 'the tile words');
        await expectReadable(panel.getByRole('heading', { name: RHYTHM_TITLE, exact: true }), 'the panel title');
        await expectReadable(panel.getByText(RHYTHM_LEAD, { exact: true }), 'the panel lead');

        const card = await rectOf(hero.hero);
        if (viewport.name === 'desktop') {
          const side = await rectOf(panel);
          expect(card.right, 'the card sits left of the side panel').toBeLessThanOrEqual(side.left + 1);
        } else {
          const title = await rectOf(guided.headline(RHYTHM_TITLE));
          expect(card.bottom, 'the card comes before the title').toBeLessThanOrEqual(title.top);
        }
        await expect(hero.rhythmLabel).toBeInViewport({ ratio: 1 });
        await expect(hero.number(RHYTHM_BPM)).toBeInViewport({ ratio: 1 });
        const bar = await barRect(page);
        if (viewport.name === 'phone') {
          expect(bar, 'the phone has a bottom bar').not.toBeNull();
          expect(number.bottom, 'the heart rate ends above the bottom bar').toBeLessThanOrEqual(bar?.top ?? 0);
        }
      });
    });
  }
}
