// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Cards for EQ bands and crossovers, of a channel or of its input.

import {
  editor,
  filterPrefix,
  getPath,
  isCvr,
  isPathChanged,
  redraw,
  refresh,
  shownChannel,
  changeValue,
} from './editor.js';
import { checkbox, choiceInput, labelledCheckbox, numberInput } from './fields.js';
import { card, partCard } from './part-card.js';
import { build } from './ui.js';

const CROSSOVER_TYPES = {
  CVR: ['BW12', 'Bes12', 'LR12', 'BW18', 'BW24', 'Bes24', 'LR24', 'BW36', 'BW48', 'Bes48', 'LR48'],
  IPD: ['BW6', 'Bes6', 'BW12', 'Bes12', 'LR12', 'BW18', 'Bes18', 'BW24', 'Bes24', 'LR24'],
};
const EQ_TYPES = {
  CVR: ['Glocke', 'Low Shelf', 'High Shelf', 'Allpass 1', 'Allpass'],
  IPD: [
    'Glocke',
    'Notch',
    'Allpass',
    'Low Shelf',
    'High Shelf',
    'Bandpass',
    'Hochpass',
    'Tiefpass',
  ],
};
/** Ranges accepted by the amplifiers. */
const BAND_RANGES = {
  CVR: { db: { min: -40, max: 18 }, q: { min: 0, max: 29 } },
  IPD: { db: { min: -12, max: 12 }, q: { min: 0.1, max: 25 } },
};
/** 20001 Hz means "off" on the IPD. */
const MAX_CROSSOVER_HZ = { CVR: 20000, IPD: 20001 };

// ---------- EQ ----------

function switchBand(path, index, isOn) {
  changeValue(path + '.an', isOn);
  editor.selectedBand = isOn ? index : -1;
  redraw();
}

function bandRow(band, index) {
  const { amp } = editor.preset;
  const path = `${filterPrefix()}eq.${index}`;
  const label = `Band ${index + 1}`;
  const ranges = BAND_RANGES[amp];
  const cells = [
    checkbox(path + '.an', {
      'aria-label': label + ' an',
      onchange() {
        switchBand(path, index, this.checked);
      },
    }),
    choiceInput(label + ' Typ', path + '.typ', EQ_TYPES[amp]),
    numberInput({ label: label + ' Frequenz', path: path + '.hz', min: 20, max: 20000, digits: 1 }),
    numberInput({
      label: label + ' Pegel',
      path: path + '.db',
      ...ranges.db,
      step: 0.1,
      digits: 1,
    }),
    numberInput({ label: label + ' Güte', path: path + '.q', ...ranges.q, step: 0.1 }),
  ];
  const row = build(
    'tr',
    {
      onclick() {
        if (editor.selectedBand !== index && band.an) {
          editor.selectedBand = index;
          refresh();
        }
      },
    },
    build('td', { class: isPathChanged(path) ? 'changed' : '' }, String(index + 1)),
    ...cells.map((cell) => build('td', {}, cell)),
  );
  row.classList.toggle('off', !band.an);
  row.classList.toggle('selected', index === editor.selectedBand);
  return row;
}

function bandTable() {
  const bands = getPath(shownChannel(), filterPrefix() + 'eq');
  const titles = ['', 'an', 'Typ', 'Hz', 'dB', isCvr() ? 'Q / S' : 'Q / dB/Okt'];
  const head = build('tr', {}, ...titles.map((title) => build('th', {}, title)));
  return build(
    'div',
    { class: 'scroll' },
    build('table', {}, build('thead', {}, head), build('tbody', {}, ...bands.map(bandRow))),
  );
}

export function eqCard() {
  const bypass = isCvr()
    ? labelledCheckbox('EQ eingeschaltet', filterPrefix() + 'aus', true)
    : null;
  return editor.side === 'input'
    ? partCard('EQ am Eingang', 'eingang', bypass, bandTable())
    : partCard('EQ', 'eq', bypass, bandTable());
}

// ---------- Crossovers ----------

function crossoverRow(key, title) {
  const { amp } = editor.preset;
  const path = filterPrefix() + key;
  const frequency = numberInput({
    label: title + ' Hz',
    path: path + '.hz',
    min: 19,
    max: MAX_CROSSOVER_HZ[amp],
    digits: 1,
  });
  frequency.style.width = '100%';
  const type = choiceInput(title + ' Typ', path + '.typ', CROSSOVER_TYPES[amp]);
  return build(
    'div',
    { class: 'row', style: 'margin-top:7px' },
    build('label', { class: 'row', style: 'width:104px' }, checkbox(path + '.an'), title),
    build('span', { style: 'width:92px' }, type),
    build('span', { style: 'width:92px' }, frequency),
    'Hz',
  );
}

export function crossoverCard() {
  const rows = [crossoverRow('hp', 'Hochpass'), crossoverRow('lp', 'Tiefpass')];
  return editor.side === 'input'
    ? card('Weichen am Eingang', ...rows)
    : partCard('Weichen', 'weichen', ...rows);
}
