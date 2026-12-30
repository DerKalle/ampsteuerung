// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Converts whole presets between CVR and IPD.

import { channelLabel } from './differences.js';
import { editor, isCvr, markUnsaved, openPreset } from './editor.js';
import { convertMix, writeMix } from './mixer.js';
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

async function convertChannel(source, from, target, to) {
  const answer = await post('/wandeln', { kanal: source, von: from, nach: to });
  Object.assign(target, answer.kanal);
  target.offen = source.offen && source.ein?.offen !== false;
  const mix = convertMix(source, from, to);
  writeMix(target, to, mix);
  const notes = mix.note ? [...answer.hinweise, mix.note] : answer.hinweise;
  return notes.map((text) => `${source.name || 'Kanal'}: ${text}`);
}

/** @param indices for each new channel the channel of `source` that goes there */
export async function convertPreset(source, amp, indices) {
  const preset = await createPreset(amp);
  preset.name = source.name;
  const notes = [];
  for (const [i, index] of indices.entries()) {
    const channel = source.kanaele[index];
    notes.push(...(await convertChannel(channel, source.amp, preset.kanaele[i], amp)));
  }
  return { preset, notes: [...new Set(notes)] };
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
        'Die Eingangswahl kommt mit, Eingangs-EQ und Eingangs-Limiter nicht.',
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
        'Die Eingangswahl kommt mit, Eingangs-EQ und Eingangs-Limiter nicht.',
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
