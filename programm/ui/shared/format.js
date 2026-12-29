// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Numbers and units as shown to the user (German notation).

export const oneDecimal = (value) => value.toFixed(1).replace('.', ',').replace('-', '−');

export const decibels = (value) => (value > 0 ? '+' : '') + oneDecimal(value) + ' dB';

export const toDecibels = (ratio) => (ratio > 0 ? 20 * Math.log10(ratio) : -99);

export function watts(power) {
  if (power < 1) {
    return 'unter 1 W';
  }
  const rounded = power < 100 ? Math.round(power) : Math.round(power / 10) * 10;
  return rounded + ' W';
}

export function frequency(hertz) {
  if (hertz < 1000) {
    return hertz + ' Hz';
  }
  const digits = hertz >= 10000 ? 1 : 2;
  return (hertz / 1000).toFixed(digits).replace('.', ',') + ' kHz';
}

export const parseDecimal = (text) => parseFloat(text.replace(',', '.'));

export const formatDecimal = (value) => String(value).replace('.', ',');

export const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
