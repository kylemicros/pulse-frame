import { expect, test, type Page } from '@playwright/test';
import { expectClose } from '../../support/golden-parts';
import {
  type GoldenEstimate,
  type GoldenLooks,
  type Matrix,
  PULSE_GOLDENS,
  posBound,
  PULSE_MODULES,
  PULSE_TOLERANCES,
  windowFrames,
} from '../../support/pulse-goldens';

type BrowserLooks = Omit<GoldenLooks, 'full' | 'firstHalf' | 'secondHalf'> & {
  full: GoldenEstimate | null;
  firstHalf: GoldenEstimate | null;
  secondHalf: GoldenEstimate | null;
};

type BrowserChain = {
  gridMs: number[];
  resampled: Matrix;
  pos: Matrix;
  filtered: Matrix;
  unitVariance: Matrix | null;
  looks: BrowserLooks | null;
};

const { constants, filter, stages } = PULSE_GOLDENS;

function runLooks(page: Page, pulses: Matrix, fsHz: number): Promise<BrowserLooks> {
  return page.evaluate(
    async ({ path, unit, rate }) => {
      const cross = await import(path);
      const estimate = (part: number[][], limit: number) => {
        const found = cross.estimateCrossRate(part, rate);
        if (found === null) {
          return null;
        }
        return {
          bpm: found.bpm,
          prominenceDb: found.prominenceDb,
          regionBpms: [...found.regionBpms],
          flank: found.flank,
          subharmonicRatio: found.subharmonicRatio,
          subharmonicLimit: limit,
          gates: {
            regionsAgree: cross.regionsAgree(found),
            prominent: cross.isProminent(found),
            notFlank: !found.flank,
            unambiguous: cross.isUnambiguous(found, limit),
          },
          passes: cross.passes(found, limit),
        };
      };
      const spectrum = cross.crossSpectrum(unit, rate);
      const peak: number = spectrum.peakIndex;
      const regionPeaks: number[] = [...spectrum.regionPeakIndices];
      const [first, second] = cross.splitHalves(unit);
      const full = cross.estimateCrossRate(unit, rate);
      const firstHalf = cross.estimateCrossRate(first, rate);
      const secondHalf = cross.estimateCrossRate(second, rate);
      const reading = cross.gatedReading(unit, rate);
      return {
        spectrum: {
          nFft: spectrum.freqsHz.length * 2 - 2,
          peakIndex: peak,
          peakFreqHz: spectrum.freqsHz[peak],
          crossAroundPeak: Array.from(spectrum.cross.slice(peak - 1, peak + 2) as ArrayLike<number>),
          regionPeakIndices: regionPeaks,
          regionPowerAroundPeaks: regionPeaks.map((index, region) =>
            Array.from(spectrum.own[region].slice(index - 1, index + 2) as ArrayLike<number>),
          ),
        },
        full: estimate(unit, cross.FULL_SUBHARMONIC_LIMIT),
        firstHalf: estimate(first, cross.HALF_SUBHARMONIC_LIMIT),
        secondHalf: estimate(second, cross.HALF_SUBHARMONIC_LIMIT),
        halvesSamples: [first[0].length, second[0].length],
        reliable: cross.isReliable(full, firstHalf, secondHalf),
        reading: { state: reading.state, bpm: reading.bpm, qualityDb: reading.qualityDb },
      };
    },
    { path: PULSE_MODULES.cross, unit: pulses, rate: fsHz },
  ) as Promise<BrowserLooks>;
}

async function runChain(page: Page, timestampsMs: number[], colours: Matrix): Promise<BrowserChain> {
  const chain = await page.evaluate(
    async ({ modules, times, rows, fsHz, posWindowS }) => {
      const resample = await import(modules.resample);
      const pos = await import(modules.pos);
      const filters = await import(modules.filters);
      const cross = await import(modules.cross);
      const { gridMs, resampled } = resample.resampleUniform(times, rows, fsHz);
      const grid: number[] = Array.from(gridMs as ArrayLike<number>);
      const resampledRows: number[][] = resampled.map((row: ArrayLike<number>) => Array.from(row));
      const regionRows: number[][][] = [0, 1, 2].map((region) =>
        resampledRows.map((row) => row.slice(region * 3, region * 3 + 3)),
      );
      const pulses: number[][] = regionRows.map((rgb) => Array.from(pos.posPulse(rgb, fsHz, posWindowS) as ArrayLike<number>));
      const filtered: number[][] = pulses.map((pulse) => Array.from(filters.bandpass(pulse, fsHz) as ArrayLike<number>));
      const unitRows: ArrayLike<number>[] | null = cross.unitVariance(filtered);
      const unit: number[][] | null = unitRows === null ? null : unitRows.map((row) => Array.from(row));
      return { gridMs: grid, resampled: resampledRows, pos: pulses, filtered, unitVariance: unit };
    },
    { modules: PULSE_MODULES, times: timestampsMs, rows: colours, fsHz: constants.fsHz, posWindowS: constants.posWindowS },
  );
  const looks = chain.unitVariance === null ? null : await runLooks(page, chain.unitVariance, constants.fsHz);
  return { ...chain, looks };
}

function expectEstimate(expected: GoldenEstimate | null, actual: GoldenEstimate | null, what: string): void {
  if (expected === null || actual === null) {
    expect(actual, `${what} estimate`).toEqual(expected);
    return;
  }
  expectClose(expected.bpm, actual.bpm, PULSE_TOLERANCES.estimate, `${what} bpm`);
  expectClose(expected.prominenceDb, actual.prominenceDb, PULSE_TOLERANCES.estimate, `${what} prominence in dB`);
  expectClose(expected.regionBpms, actual.regionBpms, PULSE_TOLERANCES.estimate, `${what} per region bpm`);
  expectClose(expected.subharmonicRatio, actual.subharmonicRatio, PULSE_TOLERANCES.estimate, `${what} ambiguity ratio`);
  expect(actual.subharmonicLimit, `${what} ambiguity limit`).toBe(expected.subharmonicLimit);
  expect(actual.flank, `${what} flank`).toBe(expected.flank);
  expect(actual.gates, `${what} gates`).toEqual(expected.gates);
  expect(actual.passes, `${what} passes`).toBe(expected.passes);
}

function expectLooks(expected: GoldenLooks, actual: BrowserLooks | null, what: string): void {
  expect(actual, `${what} looks`).not.toBeNull();
  const looks = actual as BrowserLooks;
  const spectrum = expected.spectrum;
  expect(spectrum, `${what} golden spectrum`).not.toBeNull();
  if (spectrum !== null) {
    expect(looks.spectrum?.nFft, `${what} FFT size`).toBe(spectrum.nFft);
    expect(looks.spectrum?.peakIndex, `${what} cross peak bin`).toBe(spectrum.peakIndex);
    expect(looks.spectrum?.regionPeakIndices, `${what} region peak bins`).toEqual(spectrum.regionPeakIndices);
    expectClose(spectrum.peakFreqHz, looks.spectrum?.peakFreqHz, PULSE_TOLERANCES.spectrum, `${what} peak frequency`);
    expectClose(spectrum.crossAroundPeak, looks.spectrum?.crossAroundPeak, PULSE_TOLERANCES.spectrum, `${what} cross spectrum at the peak`);
    expectClose(
      spectrum.regionPowerAroundPeaks,
      looks.spectrum?.regionPowerAroundPeaks,
      PULSE_TOLERANCES.spectrum,
      `${what} region power at their peaks`,
    );
  }
  expectEstimate(expected.full, looks.full, `${what} full window`);
  expectEstimate(expected.firstHalf, looks.firstHalf, `${what} first half`);
  expectEstimate(expected.secondHalf, looks.secondHalf, `${what} second half`);
  expect(looks.halvesSamples, `${what} halves sizes`).toEqual(expected.halvesSamples);
  expect(looks.reliable, `${what} reliable`).toBe(expected.reliable);
  expect(looks.reading.state, `${what} reading state`).toBe(expected.reading.state);
  expectClose(expected.reading.bpm, looks.reading.bpm, PULSE_TOLERANCES.bpm, `${what} reading bpm`);
  expectClose(expected.reading.qualityDb, looks.reading.qualityDb, PULSE_TOLERANCES.qualityDb, `${what} reading quality`);
}

test.describe('pulse maths stages in the browser', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('stores the band-pass filter sections exactly as the backend designs them', async ({ page }) => {
    const stored = await page.evaluate(async (path) => {
      const filters = await import(path);
      return filters.BANDPASS_SECTIONS.map((section: number[]) => [...section]);
    }, PULSE_MODULES.filters);

    expect(stored).toEqual(filter.sos);
  });

  test('resamples uneven, repeated and backward capture times onto the 30 Hz grid like the backend', async ({ page }) => {
    const found = await page.evaluate(
      async ({ path, cases }) => {
        const resample = await import(path);
        return cases.map((golden) => {
          const { gridMs, resampled } = resample.resampleUniform(golden.timestampsMs, golden.values, golden.fsHz);
          return { gridMs: [...gridMs], resampled: resampled.map((row: number[]) => [...row]) };
        });
      },
      { path: PULSE_MODULES.resample, cases: stages.resample },
    );

    stages.resample.forEach((golden, index) => {
      expectClose(golden.gridMs, found[index].gridMs, PULSE_TOLERANCES.gridMs, `resample case ${index} grid`);
      expectClose(golden.resampled, found[index].resampled, PULSE_TOLERANCES.resampled, `resample case ${index} values`);
    });
  });

  test('builds the POS pulse with overlap add like the backend, a zero channel and a single row included', async ({ page }) => {
    const found = await page.evaluate(
      async ({ path, cases }) => {
        const pos = await import(path);
        return cases.map((golden) => [...pos.posPulse(golden.rgb, golden.fsHz, golden.windowS)] as number[]);
      },
      { path: PULSE_MODULES.pos, cases: stages.pos },
    );

    stages.pos.forEach((golden, index) => {
      expectClose(golden.pulse, found[index], posBound(golden.pulse), `POS case ${index} with ${golden.rgb.length} rows`);
    });
  });

  test('band-passes forwards and backwards with the backend padding on every length, both ends included', async ({ page }) => {
    const found = await page.evaluate(
      async ({ path, cases, fsHz }) => {
        const filters = await import(path);
        return cases.map((golden) => [...filters.bandpass(golden.input, fsHz)] as number[]);
      },
      { path: PULSE_MODULES.filters, cases: stages.bandpass, fsHz: constants.fsHz },
    );

    stages.bandpass.forEach((golden, index) => {
      expectClose(golden.output, found[index], PULSE_TOLERANCES.filtered, `band-pass on ${golden.input.length} samples`);
    });
  });

  test('gives the zero phase gain of the band-pass on the frequency grid and at the FFT bins like the backend', async ({ page }) => {
    const found = await page.evaluate(
      async ({ path, grid, bins, fsHz }) => {
        const filters = await import(path);
        return {
          grid: [...filters.zeroPhaseCrossGain(grid, fsHz)] as number[],
          bins: [...filters.zeroPhaseCrossGain(bins, fsHz)] as number[],
        };
      },
      { path: PULSE_MODULES.filters, grid: filter.gain.freqsHz, bins: filter.fftBinGain.freqsHz, fsHz: filter.fsHz },
    );

    expectClose(filter.gain.values, found.grid, PULSE_TOLERANCES.gain, 'gain on the 0.1 Hz grid');
    expectClose(filter.fftBinGain.values, found.bins, PULSE_TOLERANCES.gain, 'gain at the FFT bins');
  });

  test('scales each region to unit variance and gives nothing when a region is flat', async ({ page }) => {
    const found = await page.evaluate(
      async ({ path, cases }) => {
        const cross = await import(path);
        return cases.map((golden) => {
          const rows: ArrayLike<number>[] | null = cross.unitVariance(golden.input);
          return rows === null ? null : rows.map((row) => Array.from(row));
        });
      },
      { path: PULSE_MODULES.cross, cases: stages.unitVariance },
    );

    stages.unitVariance.forEach((golden, index) => {
      if (golden.output === null) {
        expect(found[index], `unit variance case ${index}`).toBeNull();
        return;
      }
      expectClose(golden.output, found[index], PULSE_TOLERANCES.unitVariance, `unit variance case ${index}`);
    });
  });

  test('runs resampling, POS, the band-pass, unit variance and the estimate on 3 s of the 90 BPM recording stage by stage like the backend', async ({ page }) => {
    const chain = stages.chain;
    const { timestampsMs, colours } = windowFrames(chain);

    const found = await runChain(page, timestampsMs, colours);

    expectClose(chain.gridMs, found.gridMs, PULSE_TOLERANCES.gridMs, 'chain grid');
    expectClose(chain.resampled, found.resampled, PULSE_TOLERANCES.resampled, 'chain resampled colours');
    chain.pos.forEach((row, region) => {
      expectClose(row, found.pos[region], posBound(row), `chain POS pulse of region ${region}`);
    });
    expectClose(chain.filtered, found.filtered, PULSE_TOLERANCES.filtered, 'chain band-passed pulses');
    expectClose(chain.unitVariance, found.unitVariance, PULSE_TOLERANCES.unitVariance, 'chain unit variance pulses');
    expectLooks(chain, found.looks, 'chain');
  });

  for (const golden of stages.windows) {
    test(`estimates the ${golden.case} 20 s window with the same spectrum peak, fields, gates and reading as the backend`, async ({ page }) => {
      const { timestampsMs, colours } = windowFrames(golden);

      const found = await runChain(page, timestampsMs, colours);

      expectLooks(golden, found.looks, golden.case);
    });
  }

  for (const golden of PULSE_GOLDENS.gates) {
    test(`decides the ${golden.name} gate case with the same estimate, gates, halves and reliable verdict as the backend`, async ({ page }) => {
      const found = await runLooks(page, golden.pulses, golden.fsHz);

      expectLooks(golden, found, golden.name);
    });
  }
});
