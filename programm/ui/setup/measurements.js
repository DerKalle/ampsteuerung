// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Measurements of loudspeakers, and what a preset does with a measured box.
// The name of a measurement is the beginning of the box name: B18 is used for B18_80, B18_100 ...

import { magnitude, multiply, rotation, scale } from './complex.js';
import { channelGain, filterResponse } from './filters.js';

/** Measurements by name, as answered by /messungen. */
export const measured = { boxes: {} };

export async function fetchMeasurements() {
  measured.boxes = await (await fetch('/messungen')).json();
}

/** Name of the best matching measurement for a channel, or undefined. */
export function measurementName(channel) {
  const box = (channel.name || '').toLowerCase();
  const matches = (name) => {
    const prefix = name.toLowerCase();
    return box === prefix || box.startsWith(prefix + '_') || box.startsWith(prefix + ' ');
  };
  return Object.keys(measured.boxes)
    .filter(matches)
    .sort((a, b) => b.length - a.length)[0];
}

function findInterval(points, f) {
  let low = 0;
  let high = points.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (points[middle][0] <= f) {
      low = middle;
    } else {
      high = middle;
    }
  }
  return [points[low], points[high]];
}

/** Interpolated value of a measurement; null outside its range. Points: [Hz, dB, degrees]. */
function measuredValue({ punkte: points }, f) {
  if (f < points[0][0] || f > points[points.length - 1][0]) {
    return null;
  }
  const [a, b] = findInterval(points, f);
  const share = (f - a[0]) / (b[0] - a[0] || 1);
  const phaseStep = ((b[2] - a[2] + 540) % 360) - 180;
  const angle = ((a[2] + share * phaseStep) * Math.PI) / 180;
  const level = 10 ** ((a[1] + share * (b[1] - a[1])) / 20);
  return scale(rotation(angle), level);
}

export function applyDelay(value, f, milliseconds, inverted) {
  const angle = (-2 * Math.PI * f * milliseconds) / 1000;
  return multiply(value, scale(rotation(angle), inverted ? -1 : 1));
}

/** Preset times measurement of the box; null without a measurement at this frequency. */
export function acousticResponse(channel, amp, f, withDelay = false) {
  const name = measurementName(channel);
  const value = name && measuredValue(measured.boxes[name], f);
  if (!value) {
    return null;
  }
  const gain = 10 ** (channelGain(channel, amp) / 20);
  const response = multiply(filterResponse(channel, f, amp), scale(value, gain));
  return withDelay ? applyDelay(response, f, channel.delay, channel.invert) : response;
}

export const levelOf = (value) => 20 * Math.log10(magnitude(value) + 1e-12);
