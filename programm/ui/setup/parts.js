// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Parts of a channel that can be copied, saved and loaded on their own.

import {
  affectedChannels,
  copy,
  currentChannel,
  editor,
  recordUndoStep,
  redraw,
} from './editor.js';
import { post } from './server.js';

/** Fields of each part. The names are stored in library files. */
export const PARTS = {
  kanal: ['name', 'delay', 'invert', 'aus', 'hp', 'lp', 'eq', 'schutz', 'trim', 'gain'],
  eq: ['eq'],
  weichen: ['hp', 'lp'],
  limiter: ['schutz'],
  eq8: ['eq', 'hp', 'lp', 'aus'],
  eingang: ['ein'],
};
const EQ8_CONVERTED_FIELDS = ['eq', 'hp', 'lp'];

const NEUTRAL_CHANNEL = {
  name: '',
  delay: 0,
  invert: false,
  aus: false,
  hp: { an: false, typ: 'LR24', hz: 20 },
  lp: { an: false, typ: 'LR24', hz: 19900 },
  eq: [],
  schutz: null,
};

/** Only needed because the conversion expects a complete channel. Never written anywhere. */
const PLACEHOLDER_LIMITER = {
  CVR: {
    peak_v: 100,
    peak_hold: 20,
    peak_decay: 320,
    rms_v: 28,
    rms_attack: 1500,
    rms_release: 3,
  },
  IPD: {
    limit_dbv: 36,
    limit_release: 50,
    komp_dbv: 28,
    komp_ratio: 25,
    komp_attack: 1000,
    komp_hold: 500,
    komp_release: 2500,
    komp_gain: 0,
  },
};

export function pickFields(source, fields) {
  const result = {};
  for (const field of fields) {
    if (field in source) {
      result[field] = copy(source[field]);
    }
  }
  return result;
}

export const readPart = (channel, part) => pickFields(channel, PARTS[part]);

async function convertChannelPart(fields, values, from, to) {
  if (fields.includes('ein')) {
    throw Error('Der Eingang lässt sich nicht zwischen CVR und IPD umrechnen');
  }
  const channel = { ...NEUTRAL_CHANNEL, ...values };
  channel.schutz ||= PLACEHOLDER_LIMITER[from];
  const answer = await post('/wandeln', { kanal: channel, von: from, nach: to });
  const concernsLimiter = fields.includes('schutz');
  return {
    values: pickFields(answer.kanal, fields),
    notes: answer.hinweise.filter((text) => concernsLimiter || !text.includes('Peak')),
  };
}

/** Converts a part for the amplifier type of the open preset. */
export async function convertPart(part, values, from) {
  const to = editor.preset.amp;
  if (from === to) {
    return { values, notes: [] };
  }
  if (part === 'kanal') {
    const answer = await post('/wandeln', { kanal: values, von: from, nach: to });
    return { values: answer.kanal, notes: answer.hinweise };
  }
  const fields = part === 'eq8' ? EQ8_CONVERTED_FIELDS : PARTS[part];
  return convertChannelPart(fields, values, from, to);
}

/** Writes a part into the selected channel and the channels edited with it. */
export function insertPart(part, values) {
  recordUndoStep();
  for (const channel of affectedChannels(part)) {
    Object.assign(channel, pickFields(values, PARTS[part]));
  }
  redraw();
}

export const readCurrentPart = (part) => readPart(currentChannel(), part);
