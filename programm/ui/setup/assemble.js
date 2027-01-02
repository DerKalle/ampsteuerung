// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Dialog "Zusammenstellen": builds a preset from single boxes of the library.

import { $ } from '../shared/dom.js';
import { convertPreset, createPreset, openConverted } from './conversion.js';
import { channelLabel } from './differences.js';
import { editor, markUnsaved, openPreset } from './editor.js';
import { openContent } from './files.js';
import { library } from './library-data.js';
import { writeMix } from './mixer.js';
import { PARTS, pickFields } from './parts.js';
import { post } from './server.js';
import {
  build,
  closeDialog,
  guarded,
  labelled,
  note,
  options,
  showDialog,
  showResult,
  warning,
} from './ui.js';

const BOX_FOLDER = 'Boxen/';
const COMBINATION_FOLDER = 'Kombis/';
const MAX_NAME_LENGTH = 28;
/** Below this crossover a sub gets the sum of both inputs. */
const MONO_BELOW_HZ = 100;

const AMP_CHOICES = [
  ['CVR', 'CVR, 4 Kanäle'],
  ['IPD', 'IPD, 2 Kanäle'],
];
const INPUT_CHOICES = {
  CVR: [
    ['1', '1'],
    ['2', '2'],
    ['3', '3'],
    ['4', '4'],
    ['12', '1+2 summiert'],
    ['34', '3+4 summiert'],
  ],
  IPD: [
    ['1', '1'],
    ['2', '2'],
    ['12', '1+2 summiert'],
  ],
};
const SAME_INPUTS_TEXT = { CVR: '3 und 4 wie 1 und 2', IPD: 'B wie A' };
const OPEN_POINTS =
  'Pegelverhältnis Top zu Sub kommt aus den Einzelpresets, bitte anhören. Delay und Polarität ' +
  'sind danach noch offen: „Top und Sub abstimmen“ oder vor Ort messen';

// ---------- Box names: "B18_80" is the box B18 with a crossover at 80 Hz ----------

const isSub = (name) => /^(B\d|LDsub|L4sub|TH|BX)/i.test(name);
const crossoverOf = (name) => Number(/_(\d+)/.exec(name)?.[1] || 0);
const boxWithoutCrossover = (name) => name.split('_')[0];

const boxNames = () =>
  library.files
    .filter((file) => file.pfad.startsWith(BOX_FOLDER))
    .map((file) => file.pfad.slice(BOX_FOLDER.length).replace(/\.json$/, ''));

/** Tops first; only the last box keeps its crossover in the name. */
function presetName(boxes) {
  const sorted = [...new Set(boxes)].sort((a, b) => isSub(a) - isSub(b));
  const last = sorted.pop();
  return [...sorted.map(boxWithoutCrossover), last].join('_').slice(0, MAX_NAME_LENGTH);
}

// ---------- Building ----------

async function loadBox(channel, box, amp) {
  const path = `${BOX_FOLDER}${box}.json`;
  const answer = await post('/bib/laden', { pfad: path, fuer: amp });
  channel.offen = true;
  if (answer.amp === amp) {
    Object.assign(channel, pickFields(answer.daten, PARTS.kanal));
    return [];
  }
  const request = { kanal: answer.daten, von: answer.amp, nach: amp };
  const converted = await post('/wandeln', request);
  Object.assign(channel, pickFields(converted.kanal, PARTS.kanal));
  // Muted if the box gets much louder by the conversion
  channel.offen = converted.kanal.offen !== false;
  return [`${box} umgerechnet`, ...converted.hinweise];
}

/** @param selection per channel { box, inputs }; box is '' for an unused channel */
async function assemble(amp, selection) {
  const boxes = selection.map(({ box }) => box).filter(Boolean);
  if (!boxes.length) {
    throw Error('Bitte mindestens eine Box wählen');
  }
  const preset = await createPreset(amp);
  const notes = [];
  for (const [i, { box, inputs }] of selection.entries()) {
    const channel = preset.kanaele[i];
    if (box) {
      notes.push(...(await loadBox(channel, box, amp)));
    } else {
      channel.name = '';
      channel.offen = false;
    }
    writeMix(channel, amp, { inputs: box ? inputs : '', db: 0, source: 'a' });
  }
  preset.name = presetName(boxes);
  openPreset(preset);
  markUnsaved();
  closeDialog();
  showResult(preset.name + ' zusammengestellt', notes);
}

// ---------- Hints ----------

async function openCombination(path, amp, boxes) {
  closeDialog();
  const answer = await post('/bib/laden', { pfad: path });
  if (amp === 'CVR') {
    await openContent(answer, path);
    return;
  }
  const names = answer.preset.kanaele.map((channel) => channel.name);
  const indices = boxes.map((box) => names.indexOf(box));
  if (indices.includes(-1)) {
    throw Error(`Diese Boxen finde ich in ${path} nicht`);
  }
  openConverted(await convertPreset(answer.preset, amp, indices));
}

function combinationHint(path, amp, boxes) {
  const label = path.slice(COMBINATION_FOLDER.length);
  const action = amp === 'CVR' ? ' öffnen' : ' für IPD umrechnen';
  const open = guarded(() => openCombination(path, amp, boxes));
  return build(
    'span',
    {},
    'Es gibt schon eine fertige Kombination mit Delay und Pegelverhältnis: ',
    build('button', { onclick: open }, label + action),
  );
}

/** Only for the usual case of one kind of top with one kind of sub. */
function findHints(amp, boxes) {
  const kinds = [...new Set(boxes.filter(Boolean))];
  const subs = kinds.filter(isSub);
  const tops = kinds.filter((name) => !isSub(name));
  if (subs.length !== 1 || tops.length !== 1) {
    return [];
  }
  const [sub] = subs;
  const [top] = tops;
  const hints = [];
  const subFrequency = crossoverOf(sub);
  const topFrequency = crossoverOf(top);
  if (subFrequency && topFrequency && subFrequency !== topFrequency) {
    hints.push(`Trennung passt nicht: Sub ${subFrequency} Hz, Top ${topFrequency} Hz`);
  }
  const fileName = `${boxWithoutCrossover(top)}_${sub}.`;
  const combination = library.files.find(
    ({ pfad: path }) => path.startsWith(COMBINATION_FOLDER) && path.includes(fileName),
  );
  hints.push(combination ? combinationHint(combination.pfad, amp, boxes) : OPEN_POINTS);
  return hints;
}

// ---------- Dialog ----------

/** Suggests inputs: left and right alternate for each kind of box, deep subs get the sum. */
function suggestInputs(rows) {
  const counts = {};
  for (const row of rows) {
    const box = row.box.value;
    if (!box) {
      continue;
    }
    const position = counts[box] || 0;
    counts[box] = position + 1;
    if (!row.isInputChosen) {
      const isMono = isSub(box) && crossoverOf(box) < MONO_BELOW_HZ;
      row.inputs.value = isMono ? '12' : String((position % 2) + 1);
    }
  }
}

function createRow(index, amp, onBoxChange) {
  const boxChoices = [['', '(leer, stumm)'], ...boxNames().map((name) => [name, name])];
  const label = `Kanal ${channelLabel(index, amp)}`;
  const row = {
    box: build(
      'select',
      { 'aria-label': `Box ${label}`, onchange: onBoxChange },
      ...options(boxChoices, ''),
    ),
    inputs: build(
      'select',
      { 'aria-label': `Eingang ${label}`, onchange: () => (row.isInputChosen = true) },
      ...options(INPUT_CHOICES[amp], (index % 2) + 1),
    ),
    isInputChosen: false,
  };
  row.node = build(
    'div',
    { class: 'row', style: 'margin-top:7px' },
    build('b', { style: 'width:70px' }, label),
    build('span', { style: 'flex:2' }, row.box),
    build('span', { class: 'small' }, 'Eingang'),
    row.inputs,
  );
  return row;
}

$('#assemble').onclick = () => {
  let rows = [];
  const amp = build('select', {}, ...options(AMP_CHOICES, editor.preset?.amp || 'CVR'));
  const rowBox = build('div');
  const hintBox = build('div');

  function update() {
    suggestInputs(rows);
    const boxes = rows.map((row) => row.box.value);
    hintBox.replaceChildren(...findHints(amp.value, boxes).map((hint) => warning(hint)));
  }

  function repeatFirstHalf() {
    const half = rows.length / 2;
    for (let i = 0; i < half; i++) {
      rows[i + half].box.value = rows[i].box.value;
    }
    update();
  }

  function createRows() {
    const count = amp.value === 'CVR' ? 4 : 2;
    rows = Array.from({ length: count }, (_, i) => createRow(i, amp.value, update));
    const repeat = build(
      'button',
      { style: 'margin-top:8px', onclick: repeatFirstHalf },
      SAME_INPUTS_TEXT[amp.value],
    );
    rowBox.replaceChildren(...rows.map((row) => row.node), repeat);
    update();
  }

  amp.onchange = createRows;
  createRows();
  const selection = () => rows.map(({ box, inputs }) => ({ box: box.value, inputs: inputs.value }));
  showDialog(
    'Preset aus Boxen zusammenstellen',
    labelled('Endstufe', amp),
    rowBox,
    hintBox,
    note(
      'Subs unter 100 Hz bekommen die Summe beider Eingänge, ab 100 Hz bleiben sie getrennt. ' +
        'Alles lässt sich danach ändern.',
    ),
    ['Zusammenstellen', () => assemble(amp.value, selection())],
  );
};
