// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Opens presets, parts and backups, from the library or from a file, and saves presets.

import { $ } from '../shared/dom.js';
import { openBackupFile } from './backup.js';
import { createPreset } from './conversion.js';
import { channelLabel } from './differences.js';
import { currentChannel, editor, isCvr, markSaved, openPreset, refresh } from './editor.js';
import { saveToLibrary } from './library-data.js';
import { nameInput } from './part-card.js';
import { convertPart, insertPart } from './parts.js';
import { post } from './server.js';
import {
  build,
  closeDialog,
  guarded,
  labelled,
  note,
  options,
  showDialog,
  showMessage,
  showResult,
} from './ui.js';

/** Arguments of String.fromCharCode are limited, so files are converted in blocks. */
const BLOCK_SIZE = 8192;
const DOWNLOAD_CLEANUP_MS = 5000;
/** Formats that contain the whole preset. */
const COMPLETE_FORMATS = ['sd', 'icpreset', 'json'];

// ---------- Open ----------

async function openPart(answer, name) {
  if (!editor.preset) {
    openPreset(await createPreset(answer.amp));
  }
  const { values, notes } = await convertPart(answer.teil, answer.daten, answer.amp);
  insertPart(answer.teil, values);
  if (answer.teil === 'kanal' && answer.weitere?.length) {
    notes.push('Die Datei hat weitere Wege, geladen ist nur der erste');
  }
  const channel = channelLabel(editor.channel, editor.preset.amp);
  showResult(`${answer.name || name} in Kanal ${channel} eingesetzt`, notes);
}

/** Opens what the program read from a file, whatever it contains. */
export async function openContent(answer, name) {
  if (answer.art === 'amp') {
    openBackupFile(answer.inhalt, name);
  } else if (answer.art === 'messung') {
    throw Error('Das ist eine Messung. Bitte über „Messungen verwalten“ ansehen.');
  } else if (answer.preset) {
    openPreset(answer.preset);
    showMessage(`„${answer.preset.name}“ geladen`, true);
  } else {
    await openPart(answer, name);
  }
}

async function toBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += BLOCK_SIZE) {
    binary += String.fromCharCode(...bytes.subarray(i, i + BLOCK_SIZE));
  }
  return btoa(binary);
}

const openFile = guarded(async (file) => {
  if (file) {
    const answer = await post('/laden', { name: file.name, daten: await toBase64(file) });
    await openContent(answer, file.name);
  }
});

$('#open-file').onclick = () => $('#file-input').click();
$('#file-input').onchange = (event) => {
  openFile(event.target.files[0]);
  event.target.value = ''; // So that the same file can be chosen again
};
document.ondragover = (event) => event.preventDefault();
document.ondrop = (event) => {
  event.preventDefault();
  openFile(event.dataTransfer.files[0]);
};

// ---------- New ----------

async function openEmptyPreset(amp) {
  openPreset(await createPreset(amp));
  closeDialog();
}

$('#new-preset').onclick = () =>
  showDialog(
    'Neues Preset',
    note(
      'Alles neutral, Eingang 1 bis 4 bzw. A und B gerade durch. ' +
        'Die Limiter bitte vor dem Einsatz setzen.',
    ),
    ['IPD, 2 Kanäle', () => openEmptyPreset('IPD')],
    ['CVR, 4 Kanäle', () => openEmptyPreset('CVR')],
  );

// ---------- Save ----------

function formatChoices() {
  const channel = editor.channel + 1;
  const ownFormats = isCvr()
    ? [
        ['sd', '4-Kanal-Preset für die CVR-Software (.sd)'],
        ['sl', `Nur Kanal ${channel} als Einzelbox (.sl)`],
        ['eq8', `Nur EQ und Weichen von Kanal ${channel} (.eq8)`],
      ]
    : [['icpreset', 'IPD-Preset für IntelliDrive (.icpreset)']];
  return [...ownFormats, ['json', 'Eigenes Format des Editors (.json)']];
}

async function download(request) {
  const answer = await post('/speichern', request);
  const bytes = Uint8Array.from(atob(answer.daten), (character) => character.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes]));
  build('a', { href: url, download: answer.name }).click();
  setTimeout(() => URL.revokeObjectURL(url), DOWNLOAD_CLEANUP_MS);
}

$('#save').onclick = () => {
  const { preset } = editor;
  const name = nameInput(preset.name);
  const format = build('select', { style: 'width:100%' }, ...options(formatChoices()));
  const isComplete = () => COMPLETE_FORMATS.includes(format.value);
  format.onchange = () => {
    name.value = isComplete() ? preset.name : currentChannel().name || preset.name;
  };
  const request = () => ({
    preset,
    art: format.value,
    kanal: editor.channel,
    name: name.value,
  });
  const formatField = labelled('Format', format);
  formatField.style.marginTop = '10px';
  function finish() {
    if (isComplete()) {
      markSaved();
      refresh();
    }
    closeDialog();
  }
  showDialog(
    'Speichern',
    labelled('Name', name),
    formatField,
    [
      'Herunterladen',
      async () => {
        await download(request());
        finish();
      },
    ],
    [
      'In die Bibliothek',
      async () => {
        if (await saveToLibrary(request())) {
          finish();
        }
      },
    ],
  );
};
