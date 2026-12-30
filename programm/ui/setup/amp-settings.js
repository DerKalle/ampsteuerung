// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Dialog with name, power and front panel lock of an amplifier.

import { ampAddress, amps, ampTitle } from './amps.js';
import { runJob } from './server.js';
import {
  build,
  closeDialog,
  guarded,
  progressBar,
  showDialog,
  showMessage,
  withLockedDialog,
} from './ui.js';

const MAX_NAME_LENGTH = { CVR: 32, IPD: 16 };
const POWER_HELP =
  'Beim Ausschalten werden alle Ausgänge stumm. Nach dem Einschalten gilt wieder der Stand ' +
  'von vorher.';
const IPD_POWER_HELP =
  ' Die IPD braucht dafür bis zu 15 Sekunden und knackt beim Einschalten zweimal hörbar.';

const section = (title, ...content) =>
  build(
    'div',
    { style: 'margin-top:16px' },
    build('h2', { style: 'margin-bottom:6px' }, title),
    ...content,
  );

/** Row with a text and one button. */
const switchRow = (text, label, onclick) =>
  build(
    'div',
    { class: 'row' },
    build('span', { style: 'flex:1' }, text),
    build('button', { onclick: guarded(onclick) }, label),
  );

const helpText = (text, style) => build('p', { class: 'small', style }, text);

function nameSection(amp, settings, change) {
  const input = build('input', {
    value: settings.name,
    maxLength: MAX_NAME_LENGTH[amp.amp],
    'aria-label': 'Gerätename',
    style: 'flex:1;min-width:140px',
  });
  const save = guarded(async () => {
    await change('/amp/geraet', { name: input.value });
    showMessage('Name gespeichert', true);
  });
  const button = build('button', { onclick: save }, 'Speichern');
  return section('Name', build('div', { class: 'row' }, input, button));
}

function powerSection(amp, { an: isOn }, change) {
  const text = isOn ? 'Eingeschaltet' : 'Im Standby, das Netzwerk bleibt an';
  const label = isOn ? 'In den Standby' : 'Einschalten';
  const help = POWER_HELP + (amp.amp === 'IPD' ? IPD_POWER_HELP : '');
  return section(
    'Ein / Standby',
    switchRow(text, label, () => change('/amp/strom', { an: !isOn })),
    helpText(help, 'margin:6px 0 0'),
  );
}

function lockSection({ sperre: isLocked }, change) {
  const title = 'Bedienung am Gerät';
  if (isLocked === null) {
    return section(title, helpText('Die IPD bitte vorerst am Gerät selbst sperren.', 'margin:0'));
  }
  const text = isLocked ? 'Gesperrt' : 'Frei';
  const label = isLocked ? 'Freigeben' : 'Sperren';
  const toggle = () => change('/amp/geraet', { sperre: !isLocked });
  return section(title, switchRow(text, label, toggle));
}

export async function openSettingsDialog(amp) {
  const progress = progressBar();
  const title = 'Einstellungen ' + ampTitle(amp);
  const read = () => runJob('/amp/geraet', ampAddress(amp), progress.update);

  async function change(path, values) {
    try {
      const settings = await withLockedDialog(async () => {
        await runJob(path, { ...ampAddress(amp), ...values }, progress.update);
        return read();
      });
      show(settings);
    } finally {
      progress.hide();
    }
  }

  function show(settings) {
    progress.hide();
    amp.name = settings.name;
    amps.onChange();
    showDialog(
      title,
      nameSection(amp, settings, change),
      powerSection(amp, settings, change),
      lockSection(settings, change),
      progress.node,
    );
  }

  showDialog(title, progress.node);
  try {
    show(await read());
  } catch (error) {
    closeDialog();
    throw error;
  }
}
