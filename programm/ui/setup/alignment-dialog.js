// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Dialog "Top und Sub abstimmen": suggests delay and polarity from the measurements.

import { $ } from '../shared/dom.js';
import { alignTopAndSub } from './alignment.js';
import { channelLabel } from './differences.js';
import { editor, recordUndoStep, redraw } from './editor.js';
import { measured, measurementName } from './measurements.js';
import { formatDelay, formatNumber, parseNumber } from './numbers.js';
import {
  build,
  closeDialog,
  fieldGrid,
  labelled,
  note,
  options,
  showDialog,
  showMessage,
  warning,
} from './ui.js';

/** Solutions closer than this in quality cannot be told apart. */
const SIMILAR_QUALITY = 0.02;
const LARGE_PHASE_ERROR = 35;
const NO_LOW_PASS_HZ = 30000;

/** Indices of measured channels, each kind of box once, the one with the lowest range first. */
function measuredWays() {
  const { kanaele: channels } = editor.preset;
  const names = channels.map((channel) => channel.name);
  const upperLimit = (i) => (channels[i].lp.an ? channels[i].lp.hz : NO_LOW_PASS_HZ);
  return [...channels.keys()]
    .filter((i) => measurementName(channels[i]) && names.indexOf(names[i]) === i)
    .sort((a, b) => upperLimit(a) - upperLimit(b));
}

function applySolution({ delay, inverted }, top, sub) {
  recordUndoStep();
  for (const channel of editor.preset.kanaele) {
    if (channel.name === top.name) {
      channel.delay = Math.max(0, delay);
      channel.invert = sub.invert !== inverted;
    } else if (channel.name === sub.name) {
      channel.delay = Math.max(0, -delay);
    }
  }
  editor.showAcoustic = true;
  closeDialog();
  redraw();
  showMessage('Delay und Polarität gesetzt', true);
}

function solutionRow(solution, top, sub) {
  const { delay, inverted, phaseError, loss } = solution;
  const apply = () => applySolution(solution, top, sub);
  const cells = [
    (delay >= 0 ? 'Top ' : 'Sub ') + formatDelay(Math.abs(delay)),
    inverted ? 'gedreht' : 'gleich',
    formatNumber(phaseError, 0) + '°',
    formatNumber(loss, 1) + ' dB',
    build('button', { onclick: apply }, 'Übernehmen'),
  ];
  return build('tr', {}, ...cells.map((cell) => build('td', {}, cell)));
}

function solutionTable(solutions, top, sub) {
  const titles = ['Delay', 'Polarität Top zu Sub', 'Phasenfehler', 'Verlust', ''];
  const head = build('tr', {}, ...titles.map((title) => build('th', {}, title)));
  const rows = solutions.map((solution) => solutionRow(solution, top, sub));
  return build('table', {}, build('thead', {}, head), build('tbody', {}, ...rows));
}

function findWarnings([best, second]) {
  const warnings = [];
  if (second && best.quality - second.quality < SIMILAR_QUALITY) {
    warnings.push(
      'Die ersten beiden Lösungen sind fast gleich gut. Bitte mit einer Messung prüfen.',
    );
  }
  if (best?.phaseError > LARGE_PHASE_ERROR) {
    warnings.push(
      'Die Phasen laufen auseinander. Mit Delay allein lässt sich das nicht gut lösen.',
    );
  }
  return warnings;
}

function checkSelection(top, sub) {
  if (top === sub) {
    throw Error('Top und Sub müssen verschieden sein');
  }
  const unusable = [top, sub]
    .map(measurementName)
    .filter((name) => measured.boxes[name].zeitreferenz === false);
  if (unusable.length) {
    const names = unusable.join(', ');
    throw Error('Ohne Zeitreferenz gemessen, daher kein Delay berechenbar: ' + names);
  }
}

function calculate({ top, sub, topCloserCm, matchLevel }) {
  checkSelection(top, sub);
  const { amp } = editor.preset;
  const result = alignTopAndSub({ top, sub, amp, topCloserCm, matchLevel });
  const matched = matchLevel
    ? `, Sub für die Rechnung um ${formatNumber(result.correction, 1)} dB angeglichen`
    : '';
  return [
    note(
      `Übergang bei etwa ${formatNumber(result.center, 0)} Hz${matched}. ` +
        'Verlust = was gegenüber perfekter Addition fehlt.',
    ),
    solutionTable(result.solutions, top, sub),
    ...findWarnings(result.solutions).map((text) => warning(text)),
  ];
}

function openAlignmentDialog(ways) {
  const { kanaele: channels, amp } = editor.preset;
  const choices = [...ways]
    .sort((a, b) => a - b)
    .map((i) => [i, `${channelLabel(i, amp)} ${channels[i].name}`]);
  const sub = build('select', {}, ...options(choices, ways[0]));
  const top = build('select', {}, ...options(choices, ways[1]));
  const distance = build('input', { inputMode: 'decimal', value: '0' });
  const matchLevel = build('input', { type: 'checkbox', checked: true });
  const result = build('div');
  function update() {
    try {
      const nodes = calculate({
        top: channels[top.value],
        sub: channels[sub.value],
        topCloserCm: parseNumber(distance.value) || 0,
        matchLevel: matchLevel.checked,
      });
      result.replaceChildren(...nodes);
    } catch (error) {
      result.replaceChildren(warning(error.message));
    }
  }
  for (const input of [sub, top, distance, matchLevel]) {
    input.onchange = update;
  }
  const matchText =
    'Pegel am Übergang angleichen (nötig bei Nahfeldmessungen, nur für die Rechnung)';
  showDialog(
    'Top und Sub abstimmen',
    fieldGrid(
      labelled('Top', top),
      labelled('Sub', sub),
      labelled('Top steht näher am Publikum, cm', distance),
    ),
    build('label', { class: 'choice' }, matchLevel, build('span', {}, matchText)),
    result,
    note(
      'Gilt auch für alle Kanäle mit demselben Namen. ' +
        'Die Rechnung ersetzt nicht die Kontrolle vor Ort.',
    ),
  );
  update();
}

$('#align').onclick = () => {
  const ways = measuredWays();
  if (ways.length < 2) {
    showMessage(
      'Dafür braucht das Preset Top und Sub, und beide Boxen müssen gemessen sein ' +
        '(Messungen, Verwalten).',
    );
    return;
  }
  openAlignmentDialog(ways);
};
