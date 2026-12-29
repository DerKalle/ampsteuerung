// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Input selection: hides the mixer of both amplifiers behind one simple choice.
// `inputs` lists the inputs ('1', '12' = 1+2). `source` is a: analog, d: AES, b: both (IPD only).

export const INPUT_CHOICES = {
  CVR: [
    ['1', 'Eingang 1'],
    ['2', 'Eingang 2'],
    ['3', 'Eingang 3'],
    ['4', 'Eingang 4'],
    ['12', '1 + 2 (Mono)'],
    ['34', '3 + 4 (Mono)'],
  ],
  IPD: [
    ['1', 'Eingang 1'],
    ['2', 'Eingang 2'],
    ['12', '1 + 2 (Mono)'],
  ],
};

export const SOURCE_CHOICES = [
  ['a', 'Analog'],
  ['d', 'AES'],
  ['b', 'Analog + AES'],
];

/** `inputs` of a mixer setting that none of the simple choices describes. */
export const CUSTOM = 'x';

/** Below this the amplifiers mean "off". */
const SILENT_DB = { CVR: -79.9, IPD: -47.9 };

const label = (indices) => indices.map((i) => i + 1).join('');

function readIpdMix(active) {
  const analog = active.filter((i) => i < 2);
  const digital = active.filter((i) => i > 1).map((i) => i - 2);
  if (analog.length && digital.length) {
    return { inputs: label(analog) === label(digital) ? label(analog) : CUSTOM, source: 'b' };
  }
  return digital.length
    ? { inputs: label(digital), source: 'd' }
    : { inputs: label(analog), source: 'a' };
}

export function readMix(channel, amp) {
  const { mix } = channel;
  const active = mix
    .map((source, i) => (source.an && source.db > SILENT_DB[amp] ? i : -1))
    .filter((i) => i >= 0);
  if (!active.length) {
    return { inputs: '', db: 0, source: 'a' };
  }
  const { db } = mix[active[0]];
  const sameLevel = active.every((i) => Math.abs(mix[i].db - db) < 0.01);
  let result = readIpdMix(active);
  if (amp === 'CVR') {
    const known = INPUT_CHOICES.CVR.some(([inputs]) => inputs === label(active));
    result = { inputs: known ? label(active) : CUSTOM, source: 'a' };
  }
  return { ...result, db, inputs: sameLevel ? result.inputs : CUSTOM };
}

function isSelected(index, amp, { inputs, source }) {
  if (amp === 'CVR') {
    return inputs.includes(String(index + 1));
  }
  const usesConnector = index < 2 ? source !== 'd' : source !== 'a';
  return inputs.includes(String((index % 2) + 1)) && usesConnector;
}

export function writeMix(channel, amp, selection) {
  channel.mix.forEach((source, i) => {
    source.an = isSelected(i, amp, selection);
    source.db = source.an ? selection.db : 0;
  });
}

/** Input selection for the other amplifier type. `note` tells what could not be kept. */
export function convertMix(channel, from, to) {
  const mix = readMix(channel, from);
  if (mix.inputs === CUSTOM) {
    return {
      inputs: '1',
      db: 0,
      source: 'a',
      note: 'eigene Eingangsmischung nicht übernommen, bitte Eingang wählen',
    };
  }
  let { inputs } = mix;
  let note = '';
  if (to === 'IPD' && /[34]/.test(inputs)) {
    inputs = inputs.replace('3', '1').replace('4', '2');
    const before = mix.inputs.split('').join(' + ');
    note = `Eingang ${before} ist jetzt ${inputs.split('').join(' + ')}`;
  }
  if (to === 'CVR' && mix.source !== 'a') {
    note = 'AES gibt es an der CVR nicht, jetzt analog';
  }
  return {
    inputs,
    db: Math.min(12, Math.max(-47, mix.db)),
    source: to === 'IPD' ? mix.source : 'a',
    note,
  };
}
