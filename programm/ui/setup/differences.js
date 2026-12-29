// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Lists the differences between two presets in words.

import { formatDelay, formatNumber } from './numbers.js';

const FIELD_NAMES = {
  hz: 'Hz',
  db: 'dB',
  an: 'an',
  q: 'Güte',
  eq: 'EQ',
  hp: 'Hochpass',
  lp: 'Tiefpass',
  schutz: 'Limiter',
  ein: 'Eingang',
  mix: 'Mixer',
  offen: 'offen',
  typ: 'Typ',
  aus: 'umgangen',
  name: 'Name',
  gain: 'Gain',
  trim: 'Trim',
  volume: 'Volume',
  delay: 'Delay',
  invert: 'gedreht',
  gate: 'Noise Gate',
};
const TOLERANCE = 0.011;
/** The IPD stores the Q in steps of 0.1. */
const IPD_Q_TOLERANCE = 0.051;

/** Nested values as { 'eq 1 hz': 80, ... }. Array positions count from 1. */
function flatten(value, path = '', result = {}) {
  if (value && typeof value === 'object') {
    for (const key in value) {
      const name = Array.isArray(value) ? Number(key) + 1 : key;
      flatten(value[key], path ? `${path} ${name}` : String(name), result);
    }
  } else {
    result[path] = value;
  }
  return result;
}

function describe(value) {
  if (typeof value === 'boolean') {
    return value ? 'ja' : 'nein';
  }
  return typeof value === 'number' ? formatNumber(value) : value || 'leer';
}

function isEqual(before, after, path, amp) {
  if (typeof before !== 'number') {
    return before === after;
  }
  const tolerance = amp === 'IPD' && path.endsWith(' q') ? IPD_Q_TOLERANCE : TOLERANCE;
  return Math.abs(before - after) < tolerance;
}

const describePath = (path) =>
  path
    .split(' ')
    .map((part) => FIELD_NAMES[part] || part.replace('_', ' '))
    .join(' ');

export const channelLabel = (index, amp) => (amp === 'CVR' ? String(index + 1) : 'AB'[index]);

function channelDifferences(before, after, index, amp) {
  const old = flatten(before);
  const current = flatten(after);
  return Object.keys(current)
    .filter((path) => !isEqual(old[path], current[path], path, amp))
    .map((path) => {
      const format = path.endsWith('delay') ? formatDelay : describe;
      const change = `${format(old[path])} → ${format(current[path])}`;
      return `Kanal ${channelLabel(index, amp)} ${describePath(path)}: ${change}`;
    });
}

function couplingDifferences(before, after) {
  return ['Eingänge', 'Ausgänge']
    .map((name, i) => [name, before.kopplung[i], after.kopplung[i]])
    .filter(([, old, current]) => old !== current)
    .map(([name, old, current]) => `${name} gekoppelt: ${describe(old)} → ${describe(current)}`)
    .reverse();
}

export function findDifferences(before, after) {
  const inChannels = before.kanaele.flatMap((channel, i) =>
    channelDifferences(channel, after.kanaele[i], i, after.amp),
  );
  const coupling = after.amp === 'IPD' ? couplingDifferences(before, after) : [];
  return [...coupling, ...inChannels];
}
