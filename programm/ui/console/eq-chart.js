// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Frequency response chart of the group EQ, with one draggable handle per band.

import { isTouchDevice } from './app.js';
import { clamp } from '../shared/format.js';

const LOWEST_HERTZ = 20;
const DECADES = 3; // 20 Hz to 20 kHz
const FREQUENCY_RATIO = 10 ** DECADES;
const SAMPLE_RATES = { CVR: 48000, IPD: 96000 };
const WIDTH = 1000;
const HEIGHT = 300;
const PIXELS_PER_DB = 10;
const CURVE_STEPS = 200;
const HANDLE_RADIUS = isTouchDevice ? 46 : 30;
export const MAX_GAIN_DB = 12;

export const xOfFrequency = (hertz) => (WIDTH * Math.log10(hertz / LOWEST_HERTZ)) / DECADES;
export const frequencyAt = (position) =>
  Math.round(LOWEST_HERTZ * FREQUENCY_RATIO ** clamp(position, 0, 1));
const yOfGain = (gain) => HEIGHT / 2 - gain * PIXELS_PER_DB;

/** Gain in dB of a peaking filter at frequency f (RBJ cookbook, as in both amplifiers). */
function peakingGain(band, f, sampleRate) {
  const amplitude = 10 ** (band.db / 40);
  const centre = (2 * Math.PI * band.hz) / sampleRate;
  const alpha = Math.sin(centre) / 2 / band.q;
  const b1 = -2 * Math.cos(centre);
  const w = (2 * Math.PI * f) / sampleRate;
  const magnitude = (c0, c1, c2) =>
    Math.hypot(
      c0 + c1 * Math.cos(w) + c2 * Math.cos(2 * w),
      c1 * Math.sin(w) + c2 * Math.sin(2 * w),
    );
  const numerator = magnitude(1 + alpha * amplitude, b1, 1 - alpha * amplitude);
  const denominator = magnitude(1 + alpha / amplitude, b1, 1 - alpha / amplitude);
  return 20 * Math.log10(numerator / denominator);
}

function responsePath(bands, sampleRate) {
  let path = '';
  for (let i = 0; i <= CURVE_STEPS; i++) {
    const f = LOWEST_HERTZ * FREQUENCY_RATIO ** (i / CURVE_STEPS);
    const gain = bands.reduce(
      (sum, band) => sum + (band.db ? peakingGain(band, f, sampleRate) : 0),
      0,
    );
    const x = (i * WIDTH) / CURVE_STEPS;
    path += `${i ? 'L' : 'M'}${x} ${yOfGain(clamp(gain, -14, 14)).toFixed(1)}`;
  }
  return path;
}

function grid() {
  let svg = '';
  for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
    const x = xOfFrequency(f);
    const label = f < 1000 ? f : f / 1000 + 'k';
    svg +=
      `<path d="M${x} 0V${HEIGHT}" stroke="#25282a"/>` +
      `<text x="${x + 4}" y="${HEIGHT - 6}" style="font-size:15px">${label}</text>`;
  }
  for (const gain of [-12, -6, 0, 6, 12]) {
    const y = yOfGain(gain);
    svg +=
      `<path d="M0 ${y}H${WIDTH}" stroke="${gain ? '#25282a' : '#4b5054'}"/>` +
      `<text x="4" y="${y - 4}" style="font-size:15px">${gain > 0 ? '+' : ''}${gain}</text>`;
  }
  return svg;
}

function handle(band, index, selected) {
  const x = xOfFrequency(band.hz);
  const y = yOfGain(band.db);
  // Only the selected handle blocks scrolling, so a swipe over the chart still scrolls the page
  const touch = selected ? 'style="touch-action:none"' : '';
  const activeColor = band.db ? '#eee' : '#777';
  const color = selected ? 'var(--ac)' : activeColor;
  return (
    `<g style="cursor:grab"><circle data-band="${index}" cx="${x}" cy="${y}" ` +
    `r="${HANDLE_RADIUS}" fill="transparent" ${touch}/>` +
    `<circle data-band="${index}" ${touch} cx="${x}" cy="${y}" r="15" fill="${color}"/>` +
    `<text x="${x}" y="${y + 6}" text-anchor="middle" style="fill:#111;font-size:17px;` +
    `font-weight:700;pointer-events:none">${index + 1}</text></g>`
  );
}

/** @param {object} data active: bands in use, other: bands of the other version, enabled, selected */
export function eqChartSvg({ active, other, enabled, selected, hasCvr }) {
  const sampleRate = SAMPLE_RATES[hasCvr ? 'CVR' : 'IPD'];
  const handles = active.map((band, i) => handle(band, i, i === selected)).join('');
  return (
    `<svg viewBox="0 0 ${WIDTH} ${HEIGHT}" role="img" aria-label="Eingangs-EQ der Gruppe">` +
    grid() +
    `<path d="${responsePath(other, sampleRate)}" fill="none" stroke="#a2a7aa" stroke-dasharray="5 5"/>` +
    `<path d="${responsePath(enabled ? active : [], sampleRate)}" fill="none" stroke="var(--ac)" ` +
    `stroke-width="3"/>${handles}</svg>`
  );
}

/** Frequency and gain under the pointer. */
export function pointInChart(container, event) {
  const box = container.getBoundingClientRect();
  const top = HEIGHT / 2 / PIXELS_PER_DB;
  const gain = top - ((event.clientY - box.top) / box.height) * 2 * top;
  return {
    hz: frequencyAt((event.clientX - box.left) / box.width),
    db: Math.round(clamp(gain, -MAX_GAIN_DB, MAX_GAIN_DB) * 2) / 2,
  };
}
