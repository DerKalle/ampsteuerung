// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Backup of all presets of an amplifier, and writing them back.

import { ampAddress, ampChoices, amps } from './amps.js';
import { copy, openPreset } from './editor.js';
import { fetchLibrary, library } from './library-data.js';
import { describeOutputs, isMuted } from './read-amp.js';
import { runJob } from './server.js';
import {
  build,
  closeDialog,
  labelled,
  note,
  options,
  progressBar,
  showDialog,
  showMessage,
  warning,
  withLockedDialog,
} from './ui.js';

const DURATION = {
  IPD: 'Rund 13 Sekunden je Platz (gemessen: 42 Plätze in 9 Minuten).',
  CVR: 'Rund 2 Sekunden je Platz.',
};

const outputsNote = (text, result) => (isMuted(result.offen) ? note(text) : warning(text));

const countSlots = (count) => (count === 1 ? '1 Platz' : `${count} Plätze`);

// ---------- Backup ----------

async function backUp(amp, progress) {
  const result = await withLockedDialog(() =>
    runJob('/amp/sichern', ampAddress(amp), progress.update),
  );
  await fetchLibrary();
  const outputs = describeOutputs(amp, result.offen);
  if (!result.fehler.length) {
    closeDialog();
    showMessage(
      `${countSlots(result.anzahl)} gesichert, steht links in der Bibliothek. ${outputs}`,
      isMuted(result.offen),
    );
    return;
  }
  showDialog(
    'Presets gesichert',
    build('p', {}, `${countSlots(result.anzahl)} in Ampsicherungen/${result.datei}`),
    warning('Nicht gesichert: ' + result.fehler.join('; ')),
    note(
      'Die Datei steht links in der Bibliothek. Einzelne Presets lassen sich daraus öffnen ' +
        'oder zurückspielen.',
    ),
    outputsNote(outputs, result),
  );
}

export function openBackupDialog(amp) {
  const progress = progressBar();
  showDialog(
    `${amp.amp} ${amp.ip}: alle Presets sichern`,
    warning(
      'Die Endstufe lädt dafür jeden belegten Platz und kann dabei einige Sekunden offen sein. ' +
        'Bitte Lautsprecher abziehen oder Signal wegnehmen. Danach ist sie stumm, außer das geladene ' +
        'Preset ist gesperrt.',
    ),
    note(DURATION[amp.amp]),
    progress.node,
    ['Sichern', () => backUp(amp, progress)],
  );
}

// ---------- Restore ----------

async function restore(request, progress) {
  if (!request.plaetze.length) {
    throw Error('Bitte Plätze ankreuzen');
  }
  const result = await withLockedDialog(() => runJob('/amp/zurueck', request, progress.update));
  fetchLibrary();
  const summary = `${countSlots(result.gut.length)} geschrieben und geprüft.`;
  const outputs = describeOutputs(request, result.offen);
  if (!result.fehler.length) {
    closeDialog();
    showMessage(`${summary} ${outputs}`, isMuted(result.offen));
    return;
  }
  showDialog(
    'Zurückgespielt',
    build('p', {}, summary),
    warning(result.fehler.join('; ')),
    outputsNote(outputs, result),
  );
}

function slotRow(slot, preset, selected) {
  const choice = build('input', {
    type: 'checkbox',
    'aria-label': `Platz ${slot} wählen`,
    onchange() {
      if (this.checked) {
        selected.add(Number(slot));
      } else {
        selected.delete(Number(slot));
      }
    },
  });
  const open = build(
    'button',
    {
      style: 'text-align:left;flex:1',
      onclick() {
        openPreset(copy(preset));
        closeDialog();
        showMessage(`„${preset.name}“ geöffnet`, true);
      },
    },
    `${slot}  ${preset.name}`,
  );
  return build('div', { class: 'row', style: 'margin-top:4px' }, choice, open);
}

/** Shows the content of a backup file. `path` is its place in the library. */
export function openBackupFile(backup, path) {
  const slots = Object.entries(backup.plaetze);
  const selected = new Set();
  const targets = amps.list.filter((amp) => amp.amp === backup.amp);
  const target = build('select', {}, ...options(ampChoices(targets), backup.ip));
  const progress = progressBar();
  // The program restores from its library, not from a file that was only opened
  const canRestore = targets.length > 0 && library.files.some((file) => file.pfad === path);
  const writeSelected = () =>
    restore({ amp: backup.amp, ip: target.value, pfad: path, plaetze: [...selected] }, progress);
  showDialog(
    `Ampsicherung ${backup.amp} ${backup.ip}`,
    note(
      `Vom ${backup.zeit}, ${slots.length === 1 ? '1 Preset' : slots.length + ' Presets'}. ` +
        'Auf den Namen klicken öffnet das Preset im Editor.',
    ),
    build(
      'div',
      { class: 'scroll', style: 'max-height:44vh;overflow:auto' },
      ...slots.map(([slot, preset]) => slotRow(slot, preset, selected)),
    ),
    targets.length
      ? labelled('Zurückspielen auf', target)
      : note('Zum Zurückspielen erst links nach Amps suchen.'),
    canRestore &&
      warning(
        'Überschreibt die angekreuzten Plätze. Ihr jetziger Inhalt wird vorher gesichert. ' +
          'Bitte Lautsprecher abziehen.',
      ),
    progress.node,
    canRestore && ['Gewählte Plätze überschreiben', writeSelected],
  );
}
