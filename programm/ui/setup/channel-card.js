// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Cards for level, delay and name of a channel and of its input.

import { channelLabel } from './differences.js';
import {
  changeValue,
  currentChannel,
  editor,
  isCvr,
  redraw,
  shownChannel,
  shownPreset,
} from './editor.js';
import { delayField, labelledCheckbox, numberField } from './fields.js';
import { feedingInputs, totalGain } from './filters.js';
import { fetchLibrary } from './library-data.js';
import { formatNumber, showsMetres, toggleDelayUnit } from './numbers.js';
import { card, nameInput, partCard, requireName } from './part-card.js';
import { post } from './server.js';
import {
  build,
  closeDialog,
  confirmedByButton,
  fieldGrid,
  labelled,
  note,
  showDialog,
  showMessage,
} from './ui.js';

const MAX_DELAY_MS = { CVR: 20, IPD: 2000 };
const MAX_NAME_LENGTH = { CVR: 15, IPD: 16 };

// ---------- Save as a box ----------

async function saveBox(name) {
  const { amp } = editor.preset;
  const data = { name, amp, daten: { ...currentChannel(), delay: 0, invert: false } };
  let answer = await post('/bib/box', data);
  if (answer.vorhanden) {
    const label = answer.fassungen.includes(amp)
      ? `„${name}“ ersetzen`
      : `${amp}-Fassung zu „${name}“ ergänzen`;
    if (!confirmedByButton(label)) {
      return;
    }
    answer = await post('/bib/box', { ...data, ersetzen: true });
  }
  await fetchLibrary();
  closeDialog();
  showMessage(
    'Gespeichert: ' + answer.gespeichert + (answer.hinweis ? '. ' + answer.hinweis : ''),
    true,
  );
}

function openBoxDialog() {
  const channel = currentChannel();
  const name = nameInput(channel.name);
  const remark =
    'Delay und Polarität gehören zur Kombination und werden bei der Box nicht mitgespeichert.';
  showDialog(
    'Box ablegen',
    labelled('Name (Box_Trennung)', name),
    channel.delay || channel.invert ? note(remark) : null,
    ['Ablegen', () => saveBox(requireName(name))],
  );
}

// ---------- Cards ----------

function nameField() {
  const input = build('input', {
    value: shownChannel().name,
    maxLength: MAX_NAME_LENGTH[editor.preset.amp],
    disabled: editor.showOriginal,
    onchange() {
      changeValue('name', this.value.trim());
      redraw();
    },
  });
  return labelled('Name', input);
}

function levelFields() {
  if (!isCvr()) {
    return [numberField({ label: 'Gain dB', path: 'gain', min: -48, max: 12, step: 0.5 })];
  }
  const range = { min: -80, max: 18, step: 0.5 };
  return [
    numberField({ label: 'Gain (Endstufe) dB', path: 'gain', min: 31, max: 49, digits: 1 }),
    numberField({ label: 'Trim dB', path: 'trim', ...range }),
    numberField({ label: 'Volume dB (Knopf vorn)', path: 'volume', ...range }),
  ];
}

function delayUnitButton() {
  return build(
    'button',
    {
      title: 'Schallgeschwindigkeit 343 m/s bei 20 °C',
      onclick() {
        toggleDelayUnit();
        redraw();
      },
    },
    showsMetres() ? 'Delay in ms' : 'Delay in m',
  );
}

function describeGain() {
  const preset = shownPreset();
  const gain = formatNumber(totalGain(preset, editor.channel), 1);
  const isSum = feedingInputs(preset, editor.channel).length > 1;
  const condition = isSum ? ', wenn auf beiden Eingängen dasselbe Signal liegt' : '';
  return `Gesamtverstärkung ${gain} dB${condition}`;
}

export function channelCard() {
  const { amp } = editor.preset;
  return partCard(
    'Kanal ' + channelLabel(editor.channel, amp),
    'kanal',
    fieldGrid(nameField(), ...levelFields(), delayField('delay', MAX_DELAY_MS[amp])),
    build(
      'div',
      { class: 'row', style: 'margin-top:10px' },
      labelledCheckbox('Polarität gedreht', 'invert'),
      delayUnitButton(),
      build(
        'button',
        { disabled: editor.showOriginal, onclick: openBoxDialog },
        'Als Box ablegen …',
      ),
      labelledCheckbox('Im Preset stumm', 'offen', true),
      isCvr() ? labelledCheckbox('Noise Gate', 'gate') : null,
    ),
    build('div', { class: 'small', style: 'margin-top:8px' }, describeGain()),
  );
}

export function inputLevelCard() {
  const delay = delayField('ein.delay', MAX_DELAY_MS[editor.preset.amp]);
  if (isCvr()) {
    return card('Eingangs-Delay', delay);
  }
  const gain = numberField({ label: 'Gain dB', path: 'ein.gain', min: -48, max: 12, step: 0.5 });
  return card('Eingang', fieldGrid(gain, delay), labelledCheckbox('Eingang offen', 'ein.offen'));
}
