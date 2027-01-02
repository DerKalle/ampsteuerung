// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// German lines about the differences between two states, like control/wording.py of the program.
// A state is { groups, values: [values of an amplifier], bypassed: [inputs of an amplifier] }.

import { oneDecimal } from '../../programm/ui/shared/format.js';

const NOTICEABLE_RAISE_DB = 6;
/** Order of the lines: the dangerous ones first. */
const [OPENS, LOUDER, OTHER] = [0, 1, 2];

const decimal = (value) => oneDecimal(value).replace(/,0$/, '');

export const signedDecibels = (value) => (value > 0 ? '+' : '') + decimal(value) + ' dB';

export const describeMute = (mute) => (mute ? 'stumm' : 'offen');

export function describeValue(key, before, after) {
  return key.startsWith('mute')
    ? `${describeMute(before)} → ${describeMute(after)}`
    : `Pegel ${decimal(before)} → ${decimal(after)} dB`;
}

function compareValue(key, before, after) {
  const order = key.startsWith('mute') ? OPENS : LOUDER;
  const isQuieter = key.startsWith('mute') ? after : after < before;
  const isOpening = order === OPENS && !isQuieter;
  return {
    order: isQuieter ? OTHER : order,
    isRisky: isOpening || (order === LOUDER && after - before > NOTICEABLE_RAISE_DB),
    place: 'Kanal',
    number: Number(key.split('/')[1]) + 1,
    text: describeValue(key, before, after),
  };
}

const compareBypass = (after, input) => ({
  order: OTHER,
  place: 'Eingang',
  number: input + 1,
  text: after ? 'Eingangs-EQ ein → aus' : 'Eingangs-EQ aus → ein',
});

function compareAmp(before, after, i) {
  const values = Object.keys(after.values[i])
    .filter((key) => before.values[i][key] !== after.values[i][key])
    .map((key) => compareValue(key, before.values[i][key], after.values[i][key]));
  const inputs = after.bypassed[i].flatMap((isBypassed, input) =>
    isBypassed === before.bypassed[i][input] ? [] : [compareBypass(isBypassed, input)],
  );
  return [...values, ...inputs];
}

/** Channels with the same change share a line. */
function joinChannels(name, changes) {
  const lines = new Map();
  for (const { order, place, number, text } of changes) {
    const key = place + text;
    const line = lines.get(key) || { order, place, text, numbers: [] };
    line.numbers.push(number);
    lines.set(key, line);
  }
  return [...lines.values()].map(({ order, place, text, numbers }) => ({
    order,
    line: `${name} ${place} ${numbers.join(', ')}: ${text}`,
  }));
}

const inOrder = (lines) => lines.sort((a, b) => a.order - b.order).map(({ line }) => line);

const equalizerOf = ({ seite, ein, ...sides } = {}) => JSON.stringify(ein && sides[seite]);

function compareGroups(before, after) {
  return Object.keys(after.groups)
    .filter((name) => equalizerOf(before.groups[name]) !== equalizerOf(after.groups[name]))
    .map((name) => ({ order: OTHER, line: `Gruppe ${name}: anderer EQ` }));
}

export const describeChanges = (amps, before, after) =>
  inOrder([
    ...amps.flatMap((amp, i) => joinChannels(amp.name, compareAmp(before, after, i))),
    ...compareGroups(before, after),
  ]);

/** Only what opens an output or makes it much louder. */
export const describeRisks = (amps, before, after) =>
  inOrder(
    amps.flatMap((amp, i) =>
      joinChannels(
        amp.name,
        compareAmp(before, after, i).filter((change) => change.isRisky),
      ),
    ),
  );
