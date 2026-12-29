// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Entering and showing numbers, and the unit of delays.

import { recall, remember } from '../shared/dom.js';

/** Metres per millisecond, at 20 °C. */
export const SPEED_OF_SOUND = 0.343;

export function parseNumber(text) {
  const cleaned = String(text).trim().replace(',', '.');
  return cleaned === '' || !isFinite(cleaned) ? NaN : Number(cleaned);
}

/** At most `digits` decimals, without trailing zeros. */
export const formatNumber = (value, digits = 3) =>
  String(Number(Number(value).toFixed(digits))).replace('.', ',');

let delayInMetres = recall('delay') !== 'ms';

export const showsMetres = () => delayInMetres;

export function toggleDelayUnit() {
  delayInMetres = !delayInMetres;
  remember('delay', delayInMetres ? 'm' : 'ms');
}

export function formatDelay(milliseconds) {
  const inMilliseconds = formatNumber(milliseconds, 2) + ' ms';
  return delayInMetres
    ? `${formatNumber(milliseconds * SPEED_OF_SOUND, 2)} m (${inMilliseconds})`
    : inMilliseconds;
}
