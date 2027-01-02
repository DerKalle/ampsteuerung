// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Cards of the channel settings, with buttons to copy, paste and save a part.

import { copy, currentChannel, editor, isLocked, redraw, shownChannel } from './editor.js';
import { saveToLibrary } from './library-data.js';
import { convertPart, insertPart, PARTS, readCurrentPart, readPart } from './parts.js';
import {
  build,
  closeDialog,
  guarded,
  labelled,
  showDialog,
  showMessage,
  showResult,
} from './ui.js';

const MAX_NAME_LENGTH = 60;

/** Last copied part: { part, amp, values }. */
let clipboard = null;

export function nameInput(value) {
  return build('input', { value, maxLength: MAX_NAME_LENGTH, style: 'width:100%' });
}

export function requireName(input) {
  const name = input.value.trim();
  if (!name) {
    throw Error('Bitte einen Namen eintragen');
  }
  return name;
}

function copyPart(title, part) {
  clipboard = { part, amp: editor.preset.amp, values: readPart(shownChannel(), part) };
  showMessage(title + ' kopiert', true);
  redraw();
}

async function pastePart(title) {
  const { part, amp, values: copied } = clipboard;
  const { values, notes } = await convertPart(part, copy(copied), amp);
  insertPart(part, values);
  showResult(title + ' eingefügt', notes);
}

function openSaveDialog(part) {
  const name = nameInput(`${currentChannel().name || editor.preset.name}_${part}`);
  showDialog('Diesen Teil speichern', labelled('Name', name), [
    'Speichern',
    async () => {
      const saved = await saveToLibrary({
        teil: part,
        amp: editor.preset.amp,
        name: requireName(name),
        daten: readCurrentPart(part),
      });
      if (saved) {
        closeDialog();
      }
    },
  ]);
}

function partButtons(title, part) {
  const canPaste = clipboard?.part === part && !PARTS[part].some(isLocked);
  return [
    build('button', { class: 'push-right', onclick: () => copyPart(title, part) }, 'Kopieren'),
    build('button', { disabled: !canPaste, onclick: guarded(() => pastePart(title)) }, 'Einfügen'),
    build(
      'button',
      {
        title: 'Nur diesen Teil als Datei in der Bibliothek ablegen',
        onclick: () => openSaveDialog(part),
      },
      'Ablegen',
    ),
  ];
}

export const card = (title, ...content) =>
  build(
    'section',
    { class: 'card' },
    build('div', { class: 'card-head' }, build('h2', {}, title)),
    ...content,
  );

/** Card for one of the PARTS. */
export function partCard(title, part, ...content) {
  const node = card(title, ...content);
  node.querySelector('.card-head').append(...partButtons(title, part));
  return node;
}
