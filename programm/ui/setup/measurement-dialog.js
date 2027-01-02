// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Dialog to import and remove measurements of loudspeakers.

import { $ } from '../shared/dom.js';
import { editor, redraw } from './editor.js';
import { fetchMeasurements, measured } from './measurements.js';
import { parseNumber } from './numbers.js';
import { post } from './server.js';
import {
  build,
  closeDialog,
  confirmedByButton,
  fieldGrid,
  guarded,
  labelled,
  note,
  options,
  showDialog,
  showMessage,
} from './ui.js';

const AMP_CHOICES = [
  ['', 'nur Audio-Interface oder andere Endstufe'],
  ['CVR', 'CVR'],
  ['IPD', 'IPD'],
];
const HELP =
  'Eine Messung je Box, ohne Preset (EQ und Weichen neutral). Heißt sie „B18“, gilt sie für ' +
  'B18_80, B18_100 und so weiter. In REW: File, Export, Export measurement as text, mit Phase ' +
  'und ohne Glättung.';
const NEAR_FIELD_HELP =
  'Nahfeld bei Bassreflex: Membran und Öffnung getrennt messen und beide Dateien wählen. Der ' +
  'Durchmesser gewichtet die Teile (bei eckigen Öffnungen der Kreis mit gleicher Fläche).';
const TIME_REFERENCE_HELP =
  'Mit Zeitreferenz gemessen (Loopback oder akustische Referenz). Ohne sie setzt REW den ' +
  'Nullpunkt selbst, dann ist kein Delay berechenbar.';
const NO_MEASUREMENTS =
  'Noch keine Box gemessen. Mit Messungen zeigt die Kurve den echten Verlauf und das Programm ' +
  'schlägt Delay und Polarität vor.';

export const updateMeasurements = guarded(async () => {
  await fetchMeasurements();
  const names = Object.keys(measured.boxes);
  $('#measurement-summary').textContent = names.length
    ? `${names.length} Boxen gemessen: ${names.join(', ')}`
    : NO_MEASUREMENTS;
});

// ---------- Existing measurements ----------

function describe({ zeit: time, teile: parts, zeitreferenz: hasReference, notiz: remark }) {
  return [
    time,
    parts > 1 && `${parts} Teile`,
    hasReference === false && 'ohne Zeitreferenz',
    remark,
  ]
    .filter(Boolean)
    .join(', ');
}

function measurementRow([box, measurement]) {
  const remove = guarded(async (event) => {
    const button = event.currentTarget;
    if (!button.dataset.confirmed) {
      button.dataset.confirmed = 'yes';
      button.textContent = 'Wirklich?';
      return;
    }
    await post('/messung/loeschen', { box });
    await updateMeasurements();
    redraw();
    openMeasurementDialog();
  });
  return build(
    'div',
    { class: 'row', style: 'margin-top:5px' },
    build('b', {}, box),
    build('span', { class: 'small', style: 'flex:1' }, describe(measurement)),
    build('button', { onclick: remove }, 'Entfernen'),
  );
}

// ---------- Files of a new measurement ----------

/** Input for a number of a part, stored under its name in the wire format. */
function partInput(part, field, label, width) {
  const input = build('input', {
    style: `width:${width}px`,
    inputMode: 'decimal',
    value: part[field] || '',
    onchange() {
      part[field] = parseNumber(this.value);
    },
  });
  return build('label', { class: 'small' }, label, input);
}

/** File selection. `parts` collects { name, text, anzahl, durchmesser }. */
function createPartList(parts) {
  const list = build('div');
  function render() {
    list.replaceChildren(...parts.map(partRow));
  }
  function partRow(part, index) {
    const weights =
      parts.length > 1
        ? [partInput(part, 'durchmesser', 'Ø cm ', 74), partInput(part, 'anzahl', 'Anzahl ', 60)]
        : [];
    const remove = () => {
      parts.splice(index, 1);
      render();
    };
    return build(
      'div',
      { class: 'row', style: 'margin-top:6px' },
      build('span', { style: 'flex:1;min-width:140px' }, part.name),
      ...weights,
      build('button', { onclick: remove }, 'Weg'),
    );
  }
  const files = build('input', { type: 'file', accept: '.txt,.frd', multiple: true });
  files.onchange = async () => {
    for (const file of files.files) {
      parts.push({ name: file.name, text: await file.text(), anzahl: 1 });
    }
    files.value = '';
    render();
  };
  return build('div', { style: 'margin-top:10px' }, files, note(NEAR_FIELD_HELP), list);
}

// ---------- Dialog ----------

function validate({ box, teile: parts }) {
  if (!box.trim()) {
    throw Error('Bitte die Box eintragen');
  }
  if (!parts.length) {
    throw Error('Bitte eine REW-Datei wählen');
  }
  const isWeighted = (part) => part.durchmesser > 0 && part.anzahl > 0;
  if (parts.length > 1 && !parts.every(isWeighted)) {
    throw Error('Bitte bei jedem Teil den Durchmesser eintragen');
  }
}

async function saveMeasurement(request) {
  validate(request);
  let answer = await post('/messung/speichern', request);
  if (answer.vorhanden) {
    if (!confirmedByButton(`Messung „${request.box.trim()}“ ersetzen`)) {
      return;
    }
    answer = await post('/messung/speichern', { ...request, ersetzen: true });
  }
  await updateMeasurements();
  editor.showAcoustic = true;
  redraw();
  closeDialog();
  showMessage(`Messung ${answer.gespeichert} gespeichert`, true);
}

function openMeasurementDialog() {
  const parts = [];
  const box = build('input', { placeholder: 'z. B. B18', maxLength: 40 });
  const amp = build('select', {}, ...options(AMP_CHOICES, ''));
  const distance = build('input', { inputMode: 'decimal', value: '0' });
  const remark = build('input', { maxLength: 200, placeholder: 'z. B. Nahfeld, Lager' });
  const hasReference = build('input', { type: 'checkbox' });
  const request = () => ({
    box: box.value,
    teile: parts,
    amp: amp.value,
    abstand_cm: parseNumber(distance.value) || 0,
    notiz: remark.value,
    zeitreferenz: hasReference.checked,
  });
  showDialog(
    'Messungen',
    note(HELP),
    ...Object.entries(measured.boxes).map(measurementRow),
    build('h2', { style: 'margin:14px 0 8px' }, 'Neue Messung'),
    fieldGrid(
      labelled('Box', box),
      labelled('Gemessen über', amp),
      labelled('Mikro vor der Boxenfront, cm', distance),
      labelled('Notiz', remark),
    ),
    createPartList(parts),
    build('label', { class: 'choice' }, hasReference, build('span', {}, TIME_REFERENCE_HELP)),
    ['Speichern', () => saveMeasurement(request())],
  );
}

$('#manage-measurements').onclick = openMeasurementDialog;
