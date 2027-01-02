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
import { replaceLimiter } from './limiter-rule.js';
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

/**
 * Converts a part for the amplifier type of the open preset.
 * `values.offen` is false if the channel must be muted, because the part gets much louder.
 */
export async function convertPart(part, values, from) {
  const to = editor.preset.amp;
  if (from === to) {
    return { values, notes: [] };
  }
  if (part === 'eingang') {
    throw Error('Der Eingang lässt sich nicht zwischen CVR und IPD umrechnen');
  }
  const answer = await post('/wandeln', { kanal: values, von: from, nach: to });
  return { values: answer.kanal, notes: answer.hinweise };
}

/** Writes a part into the selected channel and the channels edited with it. */
export function insertPart(part, values) {
  recordUndoStep();
  for (const channel of affectedChannels(part)) {
    if (part === 'limiter') {
      replaceLimiter(channel, values.schutz);
    } else {
      Object.assign(channel, pickFields(values, PARTS[part]));
    }
    if (values.offen === false) {
      channel.offen = false;
    }
  }
  redraw();
}

export const readCurrentPart = (part) => readPart(currentChannel(), part);
