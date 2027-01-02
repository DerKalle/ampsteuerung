// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Converts whole presets between CVR and IPD.

import { channelLabel } from './differences.js';
import { editor, isCvr, markUnsaved, openPreset } from './editor.js';
import { post } from './server.js';
import {
  bulletList,
  closeDialog,
  build,
  fieldGrid,
  labelled,
  note,
  options,
  showDialog,
  showMessage,
} from './ui.js';

export const createPreset = async (amp) => (await post('/neu', { amp })).preset;

/**
 * Channels that would get much louder are muted in the result, and the notes say so.
 * @param indices for each new channel the channel of `source` that goes there
 */
export async function convertPreset(source, amp, indices) {
  const answer = await post('/wandeln/preset', { preset: source, nach: amp, kanaele: indices });
  return { preset: answer.preset, notes: answer.hinweise };
}

export function openConverted({ preset, notes }) {
  openPreset(preset);
  markUnsaved();
  if (notes.length) {
    showDialog('Umgerechnet', bulletList(notes));
    return;
  }
  closeDialog();
  showMessage('Umgerechnet, alles ließ sich übernehmen', true);
}

function openToIpdDialog(source) {
  const choices = source.kanaele.map((channel, i) => [i, `${i + 1} ${channel.name}`]);
  const selects = [0, 1].map((i) => build('select', {}, ...options(choices, i)));
  showDialog(
    'Für IPD umrechnen',
    note(
      'Die IPD hat zwei Kanäle. Welche CVR-Kanäle sollen hinein? ' +
        'Die Eingangswahl kommt mit, Filter und Limiter am Eingang nicht.',
    ),
    fieldGrid(...selects.map((select, i) => labelled('Kanal ' + channelLabel(i, 'IPD'), select))),
    [
      'Umrechnen',
      async () => {
        const indices = selects.map((select) => Number(select.value));
        openConverted(await convertPreset(source, 'IPD', indices));
      },
    ],
  );
}

function openToCvrDialog(source) {
  showDialog(
    'Für CVR umrechnen',
    note(
      'Aus zwei IPD-Kanälen werden vier: A, B, A, B. ' +
        'Die Eingangswahl kommt mit, Filter und Limiter am Eingang nicht.',
    ),
    ['Umrechnen', async () => openConverted(await convertPreset(source, 'CVR', [0, 1, 0, 1]))],
  );
}

export function openConversionDialog() {
  if (isCvr()) {
    openToIpdDialog(editor.preset);
  } else {
    openToCvrDialog(editor.preset);
  }
}
