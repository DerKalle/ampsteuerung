// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Frequency response of a preset. Same formulas as measured on the amplifiers.

import { add, divide, multiply, ONE, polynomial, scale } from './complex.js';

const SAMPLE_RATES = { CVR: 48000, IPD: 96000 };
/** Gain of the IPD output stage in dB, measured. */
const IPD_FIXED_GAIN = 32.6;
const DRAWABLE_TYPES = ['Glocke', 'Notch', 'Allpass', 'Allpass 1', 'Low Shelf', 'High Shelf'];

/** Frequencies of the chart: 20 Hz to 20 kHz, 24 per octave. */
export const FREQUENCIES = Array.from({ length: 241 }, (_, i) => 20 * 2 ** (i / 24.2)).filter(
  (f) => f <= 20000,
);

// ---------- Crossovers ----------

/** Butterworth polynomials as products of sections, by order. */
const BUTTERWORTH = {
  1: [[1, 1]],
  2: [[1, Math.SQRT2, 1]],
  3: [
    [1, 1],
    [1, 1, 1],
  ],
  4: [
    [1, 0.76536686, 1],
    [1, 1.84775907, 1],
  ],
  6: [
    [1, 0.51763809, 1],
    [1, 1.41421356, 1],
    [1, 1.93185165, 1],
  ],
  8: [
    [1, 0.39018064, 1],
    [1, 1.11114047, 1],
    [1, 1.66293922, 1],
    [1, 1.96157056, 1],
  ],
};

function besselSections(order, amp) {
  if (order === 1) {
    return [[1, 1]];
  }
  // The CVR builds higher orders from identical second-order sections
  if (amp === 'CVR' || order === 2) {
    return Array(order / 2).fill([1, Math.sqrt(3), 1]);
  }
  return [order === 3 ? [1, 2.4329, 2.4662, 1] : [1, 3.1239, 4.3916, 3.2011, 1]];
}

function crossoverSections(type, amp) {
  const [, family, slope] = /([A-Za-z]+)(\d+)/.exec(type);
  const order = slope / 6;
  if (family === 'BW') {
    return BUTTERWORTH[order];
  }
  if (family === 'LR') {
    return [...BUTTERWORTH[order / 2], ...BUTTERWORTH[order / 2]];
  }
  return besselSections(order, amp);
}

function crossoverResponse(crossover, isHighPass, f, amp) {
  if (!crossover.an) {
    return ONE;
  }
  const ratio = f / crossover.hz;
  const s = isHighPass ? [0, -1 / ratio] : [0, ratio];
  return crossoverSections(crossover.typ, amp).reduce(
    (response, section) => divide(response, polynomial(section, s)),
    ONE,
  );
}

// ---------- EQ bands ----------

/** Response of a digital second-order filter with numerator b and denominator a. */
function biquad(b, a, f, sampleRate) {
  const w = (2 * Math.PI * f) / sampleRate;
  const evaluate = (c) => [
    c[0] + c[1] * Math.cos(w) + c[2] * Math.cos(2 * w),
    -c[1] * Math.sin(w) - c[2] * Math.sin(2 * w),
  ];
  return divide(evaluate(b), evaluate(a));
}

function peakingCoefficients({ cos, sin, amplitude, band }) {
  const alpha = sin / 2 / Math.max(0.05, band.q);
  return [
    [1 + alpha * amplitude, -2 * cos, 1 - alpha * amplitude],
    [1 + alpha / amplitude, -2 * cos, 1 - alpha / amplitude],
  ];
}

/** The IPD stores the slope of a shelf in dB per octave, the CVR as S. */
function shelfSlope(band, amp) {
  if (amp !== 'IPD') {
    return Math.max(0.05, band.q);
  }
  const decibelsPerOctave = Math.min(25, Math.max(3, band.q));
  return Math.max(0.25, ((decibelsPerOctave - 6) * 5) / 48);
}

function shelfCoefficients({ cos, sin, amplitude: A, band, amp }) {
  const slope = shelfSlope(band, amp);
  const root = Math.sqrt(A) * sin * Math.sqrt(Math.max(0, (A + 1 / A) * (1 / slope - 1) + 2));
  const side = band.typ === 'Low Shelf' ? 1 : -1;
  return [
    [
      A * (A + 1 - side * (A - 1) * cos + root),
      side * 2 * A * (A - 1 - side * (A + 1) * cos),
      A * (A + 1 - side * (A - 1) * cos - root),
    ],
    [
      A + 1 + side * (A - 1) * cos + root,
      -side * 2 * (A - 1 + side * (A + 1) * cos),
      A + 1 + side * (A - 1) * cos - root,
    ],
  ];
}

function allPassCoefficients({ cos, sin, band, amp }) {
  const alpha = sin / 2 / Math.max(0.05, amp === 'IPD' ? band.q / 2 : band.q);
  return [
    [1 - alpha, -2 * cos, 1 + alpha],
    [1 + alpha, -2 * cos, 1 - alpha],
  ];
}

function notchCoefficients({ cos, sin, band }) {
  const alpha = sin / 2 / Math.max(0.05, band.q);
  return [
    [1, -2 * cos, 1],
    [1 + alpha, -2 * cos, 1 - alpha],
  ];
}

const COEFFICIENTS = {
  Glocke: peakingCoefficients,
  'Low Shelf': shelfCoefficients,
  'High Shelf': shelfCoefficients,
  Allpass: allPassCoefficients,
  Notch: notchCoefficients,
};

function bandResponse(band, f, amp) {
  if (!band.an) {
    return ONE;
  }
  if (band.typ === 'Allpass 1') {
    const ratio = f / band.hz;
    return divide([1, -ratio], [1, ratio]);
  }
  const coefficients = COEFFICIENTS[band.typ];
  if (!coefficients) {
    return ONE;
  }
  const sampleRate = SAMPLE_RATES[amp];
  const w = (2 * Math.PI * band.hz) / sampleRate;
  const amplitude = 10 ** (band.db / 40);
  const [b, a] = coefficients({ cos: Math.cos(w), sin: Math.sin(w), amplitude, band, amp });
  return biquad(b, a, f, sampleRate);
}

/** Active bands the chart cannot show. */
export const bandsNotDrawn = (part) =>
  part.eq.filter((band) => band.an && !DRAWABLE_TYPES.includes(band.typ));

/** Crossovers and EQ of a channel or of its input (`channel.ein`). */
export function filterResponse(part, f, amp) {
  let response = multiply(
    crossoverResponse(part.hp, true, f, amp),
    crossoverResponse(part.lp, false, f, amp),
  );
  if (!part.aus) {
    for (const band of part.eq) {
      response = multiply(response, bandResponse(band, f, amp));
    }
  }
  return response;
}

// ---------- Level and routing ----------

export const channelGain = (channel, amp) =>
  amp === 'CVR'
    ? channel.gain + channel.trim + channel.volume
    : IPD_FIXED_GAIN +
      channel.gain +
      channel.schutz.komp_gain +
      channel.ein.gain +
      (channel.ein.schutz?.komp_gain ?? 0);

const mixerFactor = (source) => (source?.an ? 10 ** (source.db / 20) : 0);

/**
 * Inputs feeding an output, as { input, factor }. `input` is the index of the channel holding
 * the input EQ. CVR: the input EQ sits before the matrix. IPD: analog and AES carry the same
 * signal, and the EQ belongs to the channel.
 */
export function feedingInputs(preset, index) {
  const mixer = preset.kanaele[index].mix;
  if (preset.amp === 'CVR') {
    return mixer
      .map((source, input) => ({ input, factor: mixerFactor(source) }))
      .filter((feed) => mixer[feed.input].an);
  }
  return [0, 1]
    .map((q) => Math.max(mixerFactor(mixer[q]), mixerFactor(mixer[q + 2])))
    .filter(Boolean)
    .map((factor) => ({ input: index, factor }));
}

const sumOfFactors = (feeds) => feeds.reduce((sum, feed) => sum + feed.factor, 0);

/** Gain of the matrix in dB if all its inputs carry the same signal. */
export function matrixGain(preset, index) {
  const sum = sumOfFactors(feedingInputs(preset, index));
  return sum ? 20 * Math.log10(sum) : 0;
}

export const totalGain = (preset, index) =>
  channelGain(preset.kanaele[index], preset.amp) + matrixGain(preset, index);

/** Effect of the input EQ on an output, weighted by the share of each input. */
export function inputResponse(preset, index, f) {
  const feeds = feedingInputs(preset, index);
  const total = sumOfFactors(feeds);
  if (!total) {
    return ONE;
  }
  return feeds.reduce(
    (sum, { input, factor }) =>
      add(sum, scale(filterResponse(preset.kanaele[input].ein, f, preset.amp), factor / total)),
    [0, 0],
  );
}
