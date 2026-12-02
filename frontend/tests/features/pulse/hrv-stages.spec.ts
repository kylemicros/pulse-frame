import { expect, type Page, test } from '@playwright/test';
import { expectClose, expectNoMismatches, mismatches } from '../../support/golden-parts';
import {
  checkRows,
  type Complex,
  HRV_CONSTANTS,
  HRV_MODULES,
  HRV_TOLERANCES,
  hrvStage,
  intervalMismatches,
  type IntervalRow,
  closeModulePage,
  type ModulePage,
  openModulePage,
  peakBound,
  PEAK_SHARES,
  wrappedPhaseMismatches,
} from '../../support/hrv-goldens';

type PhasePair = { first: number[]; second: number[] };

const { fsHz } = HRV_CONSTANTS;

function signalInput(length: number, multiplier: number, offset: number): number[] {
  return Array.from({ length }, (_, index) => (((index * multiplier + offset) % 97) - 48) / 32);
}

function turnedHalf(phases: number[]): number[] {
  return phases.map((phase) => Math.atan2(-Math.sin(phase), -Math.cos(phase)));
}

function pairedPhases(page: Page, inputs: number[][]): Promise<PhasePair[]> {
  return page.evaluate(
    async ({ path, cases }) => {
      const fft = await import(path);
      return cases.map((input) => {
        const flipped = input.map((value) => -value);
        const [first, second]: ArrayLike<number>[] = fft.hilbertPair(input, flipped);
        return {
          first: input.map((value, index) => Math.atan2(first[index], value)),
          second: flipped.map((value, index) => Math.atan2(second[index], value)),
        };
      });
    },
    { path: HRV_MODULES.fft, cases: inputs },
  );
}

test.describe('HRV maths stages in the browser', () => {
  test.describe.configure({ mode: 'default' });

  let shared: ModulePage;
  let page: Page;

  test.beforeAll(async ({ browser }, testInfo) => {
    shared = await openModulePage(browser, testInfo);
    page = shared.page;
  });

  test.afterAll(async () => {
    await closeModulePage(shared);
  });

  test('designs the guide, beat, lock and look Butterworth filters with the backend poles, zeros, gain and section pairing at every rate', async () => {
    const { designs } = hrvStage('designs');

    const found = await page.evaluate(
      async ({ modules, cases, rate }) => {
        const butter = await import(modules.butter);
        const filters = await import(modules.filters);
        return cases.map((design) => {
          const [low, high] = design.edgesHz;
          const highpass = design.kind === 'highpass';
          const zpk = butter.butterZpk(design.order, highpass ? low : [low, high], design.kind, rate);
          const sections: ArrayLike<number>[] = highpass
            ? filters.highpassSections(rate, low, design.order)
            : filters.bandpassSections(rate, low, high, design.order);
          const paired: ArrayLike<number>[] = butter.zpk2sos(design.zeros, design.poles, design.gain);
          return {
            zeros: zpk.zeros.map((value: ArrayLike<number>) => [value[0], value[1]]),
            poles: zpk.poles.map((value: ArrayLike<number>) => [value[0], value[1]]),
            gain: zpk.gain as number,
            pairedSos: paired.map((row) => Array.from(row)),
            sos: sections.map((row) => Array.from(row)),
          };
        });
      },
      { modules: HRV_MODULES, cases: designs, rate: fsHz },
    );

    const bound = HRV_TOLERANCES.sections;
    const outside = designs.flatMap((design, index) => {
      const what = `${design.name} ${design.kind} at ${design.rateHz} Hz`;
      return [
        ...mismatches(design.zeros, found[index].zeros, bound, `${what} zeros`),
        ...mismatches(design.poles, found[index].poles, bound, `${what} poles`),
        ...mismatches(design.gain, found[index].gain, bound, `${what} gain`),
        ...mismatches(design.pairedSos, found[index].pairedSos, bound, `${what} sections paired from the backend zeros and poles`),
        ...mismatches(design.sos, found[index].sos, bound, `${what} designed sections`),
      ];
    });
    expectNoMismatches(outside, `${designs.length} filter designs`);
  });

  test('filters forwards and backwards through designed sections with the backend padding on every length', async () => {
    const { zeroPhase } = hrvStage('zeroPhase');
    const { designs } = hrvStage('designs');
    const cases = zeroPhase.flatMap((golden) => {
      const design = designs.find((item) => item.name === golden.name && item.rateHz === golden.rateHz);
      expect(design, `${golden.name} design at ${golden.rateHz} Hz`).toBeDefined();
      return golden.cases.map((item) => ({ what: `${golden.name} at ${golden.rateHz} Hz on ${item.input.length} samples`, sos: design?.sos ?? [], ...item }));
    });

    const found = await page.evaluate(
      async ({ path, inputs }) => {
        const filters = await import(path);
        return inputs.map((item) => Array.from(filters.zeroPhase(item.input, item.sos) as ArrayLike<number>));
      },
      { path: HRV_MODULES.filters, inputs: cases },
    );

    expectNoMismatches(
      cases.flatMap((item, index) => mismatches(item.output, found[index], peakBound(item.output, PEAK_SHARES.zeroPhase), item.what)),
      `${cases.length} zero phase runs`,
    );
  });

  test('transforms every length with an FFT that matches numpy, odd and prime lengths included', async () => {
    const { fft } = hrvStage('fft');

    const found = await page.evaluate(
      async ({ path, cases }) => {
        const transforms = await import(path);
        return cases.map((input) => {
          const spectrum = transforms.fft(input);
          return { re: Array.from(spectrum.re as ArrayLike<number>), im: Array.from(spectrum.im as ArrayLike<number>) };
        });
      },
      { path: HRV_MODULES.fft, cases: fft.map((golden) => golden.input) },
    );

    expectNoMismatches(
      fft.flatMap((golden, index) => {
        const bound = peakBound(golden.output.map(([re, im]) => Math.hypot(re, im)), PEAK_SHARES.fft);
        const pairs: Complex[] = found[index].re.map((re, at) => [re, found[index].im[at]]);
        return mismatches(golden.output, pairs, bound, `FFT of ${golden.input.length} samples`);
      }),
      `${fft.length} transforms`,
    );
  });

  test('gives the Hilbert phases of scipy for two rows per transform, at short lengths and at a minute of samples', async () => {
    const rows = [
      ...hrvStage('fft').hilbert.map((golden) => ({ input: golden.input, phase: golden.phase })),
      ...hrvStage('hilbert').hilbert.map((golden) => ({ input: signalInput(golden.length, golden.multiplier, golden.offset), phase: golden.phase })),
    ];

    const found = await pairedPhases(page, rows.map((row) => row.input));

    expectNoMismatches(
      rows.flatMap((row, index) => [
        ...wrappedPhaseMismatches(row.phase, found[index].first, `first row phase on ${row.input.length} samples`),
        ...wrappedPhaseMismatches(turnedHalf(row.phase), found[index].second, `second row, the first negated, on ${row.input.length} samples`),
      ]),
      'Hilbert phases',
    );
  });

  test('measures the rate over two phase lock with the tracker widths and the default widths like the backend', async () => {
    const { locks } = hrvStage('locks');

    const found = await page.evaluate(
      async ({ path, cases, widths }) => {
        const cross = await import(path);
        return cases.map((golden) => {
          const pulses = golden.rows.map((row) => row.map((value) => value / golden.scale));
          return {
            trackerLock: cross.phaseLock(pulses, golden.fsHz, golden.rateHz, widths) as number,
            defaultLock: cross.phaseLock(pulses, golden.fsHz, golden.rateHz) as number,
          };
        });
      },
      {
        path: HRV_MODULES.cross,
        cases: locks,
        widths: {
          harmonicHalfWidthHz: HRV_CONSTANTS.lockHarmonicHalfWidthHz,
          halfRateHalfWidthHz: HRV_CONSTANTS.lockHalfRateHalfWidthHz,
        },
      },
    );

    locks.forEach((golden, index) => {
      expectClose(golden.trackerLock, found[index].trackerLock, HRV_TOLERANCES.lock, `${golden.name} lock at the tracker widths`);
      expectClose(golden.defaultLock, found[index].defaultLock, HRV_TOLERANCES.lock, `${golden.name} lock at the default widths`);
      expect(found[index].trackerLock >= HRV_CONSTANTS.doubledLockLimit, `${golden.name} blocks the guess`).toBe(golden.trackerBlocks);
    });
  });

  test('finds the same peaks as scipy with its plateau, edge and tie rules and the same guide peaks', async () => {
    const { findPeaks, guidePeaks } = hrvStage('peaks');

    const found = await page.evaluate(
      async ({ modules, plain, guided }) => {
        const peaks = await import(modules.peaks);
        const beats = await import(modules.beats);
        return {
          plain: plain.map((golden) => Array.from(peaks.findPeaks(golden.input, golden.distance) as ArrayLike<number>)),
          guided: guided.map((golden) => Array.from(beats.guidePeaks(golden.input, golden.rateHz, golden.fsHz) as ArrayLike<number>)),
        };
      },
      { modules: HRV_MODULES, plain: findPeaks, guided: guidePeaks },
    );

    findPeaks.forEach((golden, index) => {
      expect(found.plain[index], `${golden.name} peaks at distance ${golden.distance}`).toEqual(golden.peaks);
    });
    guidePeaks.forEach((golden, index) => {
      expect(found.guided[index], `guide peaks at ${golden.rateHz} Hz`).toEqual(golden.peaks);
    });
  });

  test('takes the size 11 median with nearest edges, flags intervals off it and correlates beats with their template like the backend', async () => {
    const { medianFilter, templates } = hrvStage('median');

    const found = await page.evaluate(
      async ({ modules, medians, beatSets }) => {
        const median = await import(modules.median);
        const beats = await import(modules.beats);
        return {
          medians: medians.map((golden) => Array.from(median.medianFilter(golden.input, golden.size) as ArrayLike<number>)),
          offMedian: medians.map((golden) => Array.from(beats.offLocalMedian(golden.input) as ArrayLike<boolean>)),
          correlations: beatSets.map((golden) => Array.from(beats.templateCorrelations(golden.beats) as ArrayLike<number>)),
        };
      },
      { modules: HRV_MODULES, medians: medianFilter, beatSets: templates },
    );

    medianFilter.forEach((golden, index) => {
      expect(golden.mode).toBe('nearest');
      expect(found.medians[index], `median of ${golden.input.length} intervals`).toEqual(golden.median);
      expect(found.offMedian[index], `off median flags on ${golden.input.length} intervals`).toEqual(golden.offMedian);
    });
    templates.forEach((golden, index) => {
      expectClose(golden.correlations, found.correlations[index], HRV_TOLERANCES.correlation, `template correlations of ${golden.beats.length} beats`);
    });
  });

  test("rounds ties to even, floor divides and sums with compensation exactly as Python's round, // and sum do", async () => {
    const rounding = hrvStage('pyRounding');

    const found = await page.evaluate(
      async ({ path, onePlace, whole, divisions, sums }) => {
        const stats = await import(path);
        return {
          onePlace: onePlace.map(([value]) => stats.roundedTo(value, 1) as number),
          whole: whole.map(([value]) => stats.roundHalfEven(value) as number),
          divisions: divisions.map(([numerator, denominator]) => stats.floorDivide(numerator, denominator) as number),
          sums: sums.map(([values]) => stats.pythonSum(values) as number),
        };
      },
      {
        path: HRV_MODULES.stats,
        onePlace: rounding.roundOnePlace,
        whole: rounding.roundWhole,
        divisions: rounding.floorDivision,
        sums: rounding.sum,
      },
    );

    expect(found.onePlace, 'round to one place').toEqual(rounding.roundOnePlace.map(([, expected]) => expected));
    expect(found.whole, 'round half to even').toEqual(rounding.roundWhole.map(([, expected]) => expected));
    expect(found.divisions, 'floor division, signed zeros included').toEqual(rounding.floorDivision.map(([, , expected]) => expected));
    expect(found.sums, 'compensated sums').toEqual(rounding.sum.map(([, expected]) => expected));
  });

  test('shapes the hrv reply like the backend: rounded to the reply places, non finite values sent as null, the basis only with a minute BPM', async () => {
    const rounding = hrvStage('pyRounding');
    const template = rounding.replies[0].summary;
    const minuteCases = rounding.rounded.map(([value]) => ({ ...template, bpm: value, bpmLow: null, bpmHigh: null }));

    const found = await page.evaluate(
      async ({ path, summaries, minutes }) => {
        const feed = await import(path);
        return {
          replies: summaries.map((summary) => feed.hrvMessage(1000, summary, null) as unknown),
          minutes: minutes.map((summary) => (feed.hrvMessage(1000, summary, null) as { minute_bpm: number | null }).minute_bpm),
        };
      },
      { path: HRV_MODULES.feed, summaries: rounding.replies.map((item) => item.summary), minutes: minuteCases },
    );

    expect(found.replies, 'replies from the stored summaries').toEqual(rounding.replies.map((item) => item.reply));
    expect(found.minutes, 'minute BPM rounded to the reply places, null kept').toEqual(rounding.rounded.map(([, expected]) => expected));
  });

  test('gives the stored Student t limit for every run count an alternation block can hold', async () => {
    const table = hrvStage('tTable');
    const counts = Array.from({ length: table.lastRunCount - table.firstRunCount + 1 }, (_, index) => table.firstRunCount + index);

    const found = await page.evaluate(
      async ({ path, runCounts }) => {
        const hrv = await import(path);
        return runCounts.map((count) => hrv.significanceLimit(count) as number);
      },
      { path: HRV_MODULES.hrv, runCounts: counts },
    );

    expect(found).toEqual(table.limits);
  });

  test("copies numpy's seed sequence, PCG64 stream, 32 bit halves and bounded draws exactly at the range seed", async () => {
    const random = hrvStage('random');

    const found = await page.evaluate(
      async ({ path, seed, bounded, wide, rawCount, halfCount }) => {
        const numpyRandom = await import(path);
        const seeds = new numpyRandom.SeedSequence(seed);
        const raw = new numpyRandom.Pcg64(seed);
        const state = {
          state: (raw.state as bigint).toString(16).padStart(32, '0'),
          increment: (raw.increment as bigint).toString(16).padStart(32, '0'),
        };
        const rawDraws = Array.from({ length: rawCount }, () => (raw.nextUint64() as bigint).toString(16).padStart(16, '0'));
        const halves = new numpyRandom.Pcg64(seed);
        return {
          seedSequence: {
            pool: Array.from(seeds.pool as ArrayLike<number>, (word) => word.toString(16).padStart(8, '0')),
            state32: Array.from(seeds.generateState32(8) as ArrayLike<number>, (word) => word.toString(16).padStart(8, '0')),
            state64: Array.from(seeds.generateState64(4) as ArrayLike<bigint>, (word) => word.toString(16).padStart(16, '0')),
          },
          pcg64: { ...state, raw: rawDraws, uint32: Array.from({ length: halfCount }, () => halves.nextUint32() as number) },
          wide: wide.map((golden) => ({
            high: golden.high,
            draws: Array.from(numpyRandom.defaultRng(seed).integers(0, golden.high, golden.draws.length) as ArrayLike<number>),
          })),
          bounded: bounded.map((golden) => {
            const count = golden.shape[0] * golden.shape[1];
            const draws = Array.from(numpyRandom.defaultRng(seed).integers(0, golden.size, count) as ArrayLike<number>);
            return {
              size: golden.size,
              shape: golden.shape,
              head: draws.slice(0, golden.head.length),
              tail: draws.slice(draws.length - golden.tail.length),
              sum: draws.reduce((total, value) => total + value, 0),
              weightedSum: draws.reduce((total, value, index) => total + value * ((index % 7) + 1), 0),
            };
          }),
        };
      },
      {
        path: HRV_MODULES.random,
        seed: random.seed,
        bounded: random.bounded,
        wide: random.wide,
        rawCount: random.pcg64.raw.length,
        halfCount: random.pcg64.uint32.length,
      },
    );

    expect(random.seed).toBe(HRV_CONSTANTS.rangeSeed);
    expect(found.seedSequence, 'seed sequence pool and states').toEqual(random.seedSequence);
    expect(found.pcg64, 'PCG64 state, increment, raw draws and 32 bit halves').toEqual(random.pcg64);
    expect(found.bounded, 'bounded draws for each resample shape').toEqual(random.bounded);
    expect(random.wide.length, 'golden draws at ranges near 2^32').toBeGreaterThan(0);
    expect(found.wide, 'bounded draws at ranges near 2^32, where the rejection step runs').toEqual(random.wide);
  });

  test("rejects and redraws exactly where numpy's bounded draw does, a leftover one under the threshold included", async () => {
    const { seed, cases } = hrvStage('boundedRejection');
    expect(seed).toBe(HRV_CONSTANTS.rangeSeed);
    expect(cases.some((golden) => golden.totalRejected > 0), 'the golden reaches the rejection step').toBe(true);

    const found = await page.evaluate(
      async ({ path, rangeSeed, sizes }) => {
        const numpyRandom = await import(path);
        return sizes.map(({ size, count }) => Array.from(numpyRandom.defaultRng(rangeSeed).integers(0, size, count) as ArrayLike<number>));
      },
      { path: HRV_MODULES.random, rangeSeed: seed, sizes: cases.map((golden) => ({ size: golden.size, count: golden.draws.length })) },
    );

    cases.forEach((golden, index) => {
      expect(found[index], `${golden.draws.length} draws below ${golden.size}, ${golden.totalRejected} of them redrawn`).toEqual(golden.draws);
    });
  });

  test('gives the minute BPM, the block length, the resampled means and the likely range of the backend bootstrap', async () => {
    const bootstrap = hrvStage('bootstrap');
    expect(bootstrap.resamples).toBe(HRV_CONSTANTS.resamples);

    const found = await page.evaluate(
      async ({ path, cases, slow }) => {
        const range = await import(path);
        const look = (ibis: number[], wantMeans: boolean) => {
          const length = range.blockLength(ibis.length) as number;
          const spread = range.bpmRange(ibis);
          return {
            blockLength: length,
            minuteBpm: range.minuteBpm(ibis) as number | null,
            range: spread === null ? null : [spread.low as number, spread.high as number],
            means: wantMeans ? Array.from(range.resampledMeans(ibis, length) as ArrayLike<number>) : null,
          };
        };
        return { cases: cases.map((golden) => look(golden.ibisMs, golden.meansSum !== undefined)), slow: look(slow, false) };
      },
      { path: HRV_MODULES.bpmRange, cases: bootstrap.cases, slow: bootstrap.underFloor.ibisMs },
    );

    bootstrap.cases.forEach((golden, index) => {
      const what = `${golden.ibisMs.length} intervals`;
      const result = found.cases[index];
      expect(result.blockLength, `${what} block length`).toBe(golden.blockLength);
      expectClose(golden.minuteBpm, result.minuteBpm, HRV_TOLERANCES.minuteBpm, `${what} minute BPM`);
      expectClose(golden.range, result.range, HRV_TOLERANCES.minuteBpm, `${what} likely range`);
      if (golden.meansSum !== undefined) {
        const means = result.means ?? [];
        expect(means.length, `${what} resamples`).toBe(bootstrap.resamples);
        expectClose(golden.meansFirst, means.slice(0, golden.meansFirst?.length), HRV_TOLERANCES.meansMs, `${what} first resampled means`);
        expectClose(
          golden.meansSum,
          means.reduce((total, value) => total + value, 0),
          { abs: HRV_TOLERANCES.meansMs.abs * bootstrap.resamples, rel: 0 },
          `${what} sum of the resampled means`,
        );
        if (golden.means !== undefined) {
          expectClose(golden.means, means, HRV_TOLERANCES.meansMs, `${what} every resampled mean`);
        }
      }
    });
    expect(found.slow.minuteBpm, 'no minute BPM under the 42 BPM floor').toBeNull();
    expect(found.slow.range, 'no range under the 42 BPM floor').toBeNull();
  });

  test('summarises the counted part, the per minute SDNN, the accepted share and the no reading decision like the backend', async () => {
    const { intervalSets, summaries } = hrvStage('summary');
    const cases = summaries.map((golden) => ({ ...golden, intervals: intervalSets[golden.intervalSet], checkList: checkRows(golden.checks) }));

    const found = await page.evaluate(
      async ({ modules, inputs }) => {
        const hrv = await import(modules.hrv);
        const summary = await import(modules.summary);
        return inputs.map((golden) => {
          const intervals = golden.intervals.map(([startMs, endMs, flag]) => ({ startMs, endMs, flag }));
          const checks = golden.checkList.map(([tMs, snrDb, doubled]) => ({ tMs, snrDb, doubled }));
          const reading = hrv.hrvReading(intervals, golden.newestMs, checks);
          const result = summary.summarise(intervals, golden.newestMs, checks, golden.earlier);
          const decision = summary.decideNoReading(result, checks, golden.newestMs, golden.hadReading);
          const sdnns: Map<number, number> = summary.minuteSdnns(intervals, golden.newestMs);
          return {
            reading: {
              rmssdMs: reading.rmssdMs as number | null,
              sdnnMs: reading.sdnnMs as number | null,
              windowMs: reading.windowMs as number | null,
              acceptedCount: reading.acceptedCount as number | null,
            },
            readingWithoutChecks: hrv.hrvReading(intervals, golden.newestMs).rmssdMs as number | null,
            summary: {
              bpm: result.bpm as number | null,
              rmssdMs: result.rmssdMs as number | null,
              sdnnMs: result.sdnnMs as number | null,
              count: result.count as number,
              acceptedPercent: result.acceptedPercent as number | null,
              sdnnMinutes: Array.from(result.sdnnMinutes as ArrayLike<number>),
              bpmLow: result.bpmLow as number | null,
              bpmHigh: result.bpmHigh as number | null,
              basis: result.basis as string,
            },
            minuteSdnns: Object.fromEntries([...sdnns.entries()].map(([minute, value]) => [String(minute), value])),
            acceptedPercent: summary.acceptedPercent(intervals, golden.earlier) as number | null,
            noReading:
              decision === null
                ? null
                : { code: decision.code as string, why: decision.why as string | null, clearPercent: decision.clearPercent as number | null },
          };
        });
      },
      { modules: HRV_MODULES, inputs: cases },
    );

    summaries.forEach((golden, index) => {
      const result = found[index];
      const what = `the ${golden.name} summary`;
      expectClose(golden.reading.rmssdMs, result.reading.rmssdMs, HRV_TOLERANCES.hrvMs, `${what} RMSSD`);
      expectClose(golden.reading.sdnnMs, result.reading.sdnnMs, HRV_TOLERANCES.hrvMs, `${what} SDNN`);
      expectClose(golden.reading.windowMs, result.reading.windowMs, HRV_TOLERANCES.beatMs, `${what} reading window`);
      expect(result.reading.acceptedCount, `${what} accepted count`).toBe(golden.reading.acceptedCount);
      expectClose(golden.readingWithoutChecks, result.readingWithoutChecks, HRV_TOLERANCES.hrvMs, `${what} RMSSD without window checks`);
      expectClose(golden.summary.bpm, result.summary.bpm, HRV_TOLERANCES.minuteBpm, `${what} minute BPM`);
      expectClose(golden.summary.rmssdMs, result.summary.rmssdMs, HRV_TOLERANCES.hrvMs, `${what} counted RMSSD`);
      expectClose(golden.summary.sdnnMs, result.summary.sdnnMs, HRV_TOLERANCES.hrvMs, `${what} minute SDNN`);
      expectClose(golden.summary.bpmLow, result.summary.bpmLow, HRV_TOLERANCES.minuteBpm, `${what} range low`);
      expectClose(golden.summary.bpmHigh, result.summary.bpmHigh, HRV_TOLERANCES.minuteBpm, `${what} range high`);
      expect(
        { count: result.summary.count, acceptedPercent: result.summary.acceptedPercent, sdnnMinutes: result.summary.sdnnMinutes, basis: result.summary.basis },
        `${what} counts and basis`,
      ).toEqual({
        count: golden.summary.count,
        acceptedPercent: golden.summary.acceptedPercent,
        sdnnMinutes: golden.summary.sdnnMinutes,
        basis: golden.summary.basis,
      });
      expectClose(golden.minuteSdnns, result.minuteSdnns, HRV_TOLERANCES.hrvMs, `${what} per minute SDNN`);
      expect(result.acceptedPercent, `${what} accepted share`).toBe(golden.acceptedPercent);
      expect(result.noReading, `${what} no reading decision`).toEqual(golden.noReading);
    });
  });

  test('labels intervals around gaps, motion, low quality, the stable edge, the plausible range and the local median like the backend', async () => {
    const { labels } = hrvStage('labels');
    const flags = (indices: number[]) => {
      const marked = new Set(indices);
      return labels.sampleTimesMs.map((_, index) => marked.has(index));
    };

    const found = await page.evaluate(
      async ({ path, golden, moving, lowQuality }) => {
        const beats = await import(path);
        const intervals: Array<{ startMs: number; endMs: number; flag: string }> = beats.labelIntervals(golden.beatsMs, {
          sampleTimesMs: golden.sampleTimesMs,
          moving,
          lowQuality,
          stableUntilMs: golden.stableUntilMs,
        });
        return intervals.map((interval): [number, number, string] => [interval.startMs, interval.endMs, interval.flag]);
      },
      { path: HRV_MODULES.beats, golden: labels, moving: flags(labels.moving), lowQuality: flags(labels.lowQuality) },
    );

    expectNoMismatches(intervalMismatches(labels.intervals, found as IntervalRow[], HRV_TOLERANCES.beatMs, 'labelled intervals'), 'labelled intervals');
  });

  test('measures the beat to beat alternation and gates the reading on it like the backend', async () => {
    const { alternation, alternationGate } = hrvStage('labels');

    const found = await page.evaluate(
      async ({ path, cases, gates }) => {
        const hrv = await import(path);
        return {
          cases: cases.map((golden) => {
            const values = Array.from(hrv.alternationValues(golden.starts, golden.ibisMs) as ArrayLike<number>);
            return {
              values,
              error: values.length > 1 ? (hrv.alternationError(values) as number) : null,
              limit: values.length > 1 ? (hrv.significanceLimit(values.length) as number) : null,
              swings: hrv.swingsBackAndForth(golden.starts, golden.ibisMs) as boolean,
            };
          }),
          gates: gates.map((golden) => {
            const intervals = golden.intervals.map(([startMs, endMs, flag]) => ({ startMs, endMs, flag }));
            return { alternates: hrv.alternates(intervals) as boolean, reading: hrv.hrvReading(intervals).rmssdMs as number | null };
          }),
        };
      },
      { path: HRV_MODULES.hrv, cases: alternation, gates: alternationGate },
    );

    alternation.forEach((golden, index) => {
      const what = `alternation over ${golden.starts.length} runs`;
      expectClose(golden.values, found.cases[index].values, HRV_TOLERANCES.beatMs, `${what} values`);
      expectClose(golden.error, found.cases[index].error, HRV_TOLERANCES.beatMs, `${what} error`);
      expect(found.cases[index].limit, `${what} limit`).toBe(golden.limit);
      expect(found.cases[index].swings, `${what} swings back and forth`).toBe(golden.swings);
    });
    alternationGate.forEach((golden, index) => {
      expect(found.gates[index].alternates, `${golden.name} alternation`).toBe(golden.alternates);
      expectClose(golden.reading, found.gates[index].reading, HRV_TOLERANCES.hrvMs, `${golden.name} RMSSD after the gate`);
    });
  });
});
