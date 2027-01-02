// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Reads what an amplifier plays, or makes it load one of its presets.

import { $ } from '../shared/dom.js';
import { ampAddress, ampTitle, selectAmp } from './amps.js';
import { channelLabel } from './differences.js';
import { openPreset } from './editor.js';
import { get, runJob } from './server.js';
import {
  build,
  closeDialog,
  fieldGrid,
  progressBar,
  showDialog,
  showMessage,
  warning,
  withLockedDialog,
} from './ui.js';

const LOAD_WARNING =
  'Die Endstufe schaltet auf das gewählte Preset um. Dabei kann sie einige Sekunden offen sein: ' +
  'bitte Lautsprecher abziehen oder das Signal wegnehmen. Danach ist sie stumm, außer das Preset ist ' +
  'gesperrt. Was in der Endstufe verändert und nicht gespeichert ist, geht verloren.';

/**
 * Text about the outputs after a job. `open` are the numbers of the open channels as read back from
 * the amplifier, null if it did not answer.
 */
export function describeOutputs(amp, open) {
  if (!open) {
    return 'ACHTUNG: Ausgänge können offen sein!';
  }
  const channels = open.map((number) => channelLabel(number - 1, amp.amp)).join(', ');
  return channels ? `ACHTUNG, noch offen: Kanal ${channels}!` : 'Die Endstufe ist stumm.';
}

export const isMuted = (open) => open?.length === 0;

export async function readAmp(amp) {
  const progress = progressBar();
  showDialog(`Lese ${amp.amp} ${amp.ip}`, progress.node);
  let answer;
  try {
    answer = await runJob('/amp/lesen', ampAddress(amp), progress.update);
  } finally {
    closeDialog();
  }
  openPreset(answer.preset);
  selectAmp(amp.ip);
  showMessage(`Das läuft gerade in ${amp.name || amp.ip}: „${answer.preset.name}“`, true);
}

/** Name of the loaded preset as reported by the amplifier, '' if unknown. */
async function readLoadedName(amp) {
  const state = await get('/stand');
  const match = state.amps.find((other) => other.typ === amp.amp && other.ip === amp.ip);
  return match?.preset || '';
}

async function loadSlot(amp, slot, name, progress) {
  const request = { ...ampAddress(amp), platz: slot };
  const { preset, offen: open } = await withLockedDialog(() =>
    runJob('/amp/platz', request, progress.update),
  );
  closeDialog();
  preset.name = name;
  openPreset(preset);
  selectAmp(amp.ip);
  showMessage(`„${name}“ geladen. ${describeOutputs(amp, open)}`, isMuted(open));
}

function slotButtons(names, loadedName, onChoose) {
  const buttons = names.map((name, i) => {
    if (!name) {
      return null;
    }
    const button = build(
      'button',
      {
        class: name === loadedName ? 'active' : '',
        style: 'text-align:left;overflow-wrap:anywhere;min-width:0',
        onclick() {
          for (const other of button.parentNode.children) {
            other.classList.toggle('primary', other === button);
          }
          onChoose(i + 1, name);
        },
      },
      `${i + 1}  ${name}`,
    );
    return button;
  });
  return fieldGrid(...buttons);
}

function describeLoaded(reported, name) {
  if (!reported) {
    return null;
  }
  const isModified = reported.startsWith('(M)');
  return build(
    'p',
    {},
    'Jetzt geladen: ',
    build('b', {}, name),
    isModified ? ' (seitdem verändert)' : '',
  );
}

function showSlots(amp, names, reported) {
  const progress = progressBar();
  // The CVR reports "(M)#07.Name": modified, slot, name
  const loadedName = reported.replace(/^\(M\)/, '').replace(/^#\d\d\./, '');
  let chosen = null;
  function choose(slot, name) {
    chosen = { slot, name };
    $('#load-slot').disabled = false;
    $('#load-slot').textContent = `„${name}“ laden`;
  }
  const hasPresets = names.some(Boolean);
  showDialog(
    'Preset laden: ' + ampTitle(amp),
    describeLoaded(reported, loadedName),
    warning(LOAD_WARNING),
    progress.node,
    hasPresets
      ? slotButtons(names, loadedName, choose)
      : build('p', {}, 'In dieser Endstufe ist kein Preset gespeichert.'),
    hasPresets && [
      'Preset auswählen',
      () => loadSlot(amp, chosen.slot, chosen.name, progress),
      { id: 'load-slot', disabled: true },
    ],
  );
}

export async function openSlotDialog(amp) {
  const title = 'Preset laden: ' + ampTitle(amp);
  const progress = progressBar();
  showDialog(title, progress.node);
  try {
    const { namen: names } = await runJob('/amp/namen', ampAddress(amp), progress.update);
    showSlots(amp, names, await readLoadedName(amp));
  } catch (error) {
    showDialog(title, warning('Die Presets ließen sich nicht lesen: ' + error.message), [
      'Noch einmal',
      () => openSlotDialog(amp),
    ]);
  }
}
