// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Card "Eingangswahl": which input feeds which output.

import { channelLabel } from './differences.js';
import { editor, isCvr, recordUndoStep, redraw, shownPreset } from './editor.js';
import { CUSTOM, INPUT_CHOICES, readMix, SOURCE_CHOICES, writeMix } from './mixer.js';
import { formatNumber, parseNumber } from './numbers.js';
import { card } from './part-card.js';
import { build, CHANNEL_COLORS, options, showMessage } from './ui.js';

const LEVEL_RANGES = { CVR: [-79, 18], IPD: [-47, 12] };
/** In the detailed mixer the lowest value means "off". */
const DETAIL_RANGES = { CVR: [-80, 18], IPD: [-48, 12] };
const MIXER_INPUTS = { CVR: ['1', '2', '3', '4'], IPD: ['1', '2', 'AES 1', 'AES 2'] };

const isSimple = (mix) => mix.inputs && mix.inputs !== CUSTOM;

function changeMix(index, selection) {
  recordUndoStep();
  writeMix(editor.preset.kanaele[index], editor.preset.amp, selection);
  redraw();
}

function levelInput({ value, range: [min, max], onLevel, ...attributes }) {
  return build('input', {
    inputMode: 'decimal',
    value: formatNumber(value, 1),
    ...attributes,
    onfocus() {
      this.select();
    },
    onchange() {
      const level = parseNumber(this.value);
      if (level >= min && level <= max) {
        onLevel(level);
        return;
      }
      showMessage(`Pegel: ${min} bis ${max} dB`);
      this.value = formatNumber(value, 1);
    },
  });
}

function changeMixerInput(channel, input, values) {
  recordUndoStep();
  Object.assign(editor.preset.kanaele[channel].mix[input], values);
  editor.customMixers.add(channel);
  redraw();
}

function detailedMixer(channel, index) {
  const { amp } = editor.preset;
  const inputs = channel.mix.map((source, input) =>
    build(
      'label',
      { class: 'row small', style: 'gap:4px' },
      build('input', {
        type: 'checkbox',
        checked: source.an,
        disabled: editor.showOriginal,
        onchange() {
          changeMixerInput(index, input, { an: this.checked });
        },
      }),
      MIXER_INPUTS[amp][input],
      levelInput({
        value: source.db,
        range: DETAIL_RANGES[amp],
        style: 'width:62px',
        'aria-label': 'Pegel',
        disabled: editor.showOriginal || !source.an,
        onLevel: (db) => changeMixerInput(index, input, { db }),
      }),
    ),
  );
  return build('div', { class: 'row', style: 'margin:6px 0 0 92px' }, ...inputs);
}

function chooseInputs(index, inputs, mix, defaultSource) {
  if (inputs === CUSTOM) {
    editor.customMixers.add(index);
    redraw();
    return;
  }
  editor.customMixers.delete(index);
  changeMix(index, {
    inputs,
    db: mix.inputs === CUSTOM ? 0 : mix.db,
    source: isSimple(mix) ? mix.source : defaultSource,
  });
}

function channelName(channel, index) {
  const style =
    'width:92px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding-left:7px;' +
    `border-left:4px solid ${CHANNEL_COLORS[index]}`;
  const label = channelLabel(index, editor.preset.amp);
  return build('span', { style, title: channel.name }, `${label} ${channel.name || ''}`);
}

function outputRow(channel, index, defaultSource) {
  const { amp } = editor.preset;
  const label = channelLabel(index, amp);
  const mix = readMix(channel, amp);
  const isDetailed = mix.inputs === CUSTOM || editor.customMixers.has(index);
  const choices = [['', 'keiner'], ...INPUT_CHOICES[amp], [CUSTOM, 'eigene Mischung']];
  const select = build(
    'select',
    {
      disabled: editor.showOriginal,
      'aria-label': 'Eingang für Kanal ' + label,
      style: 'flex:1;min-width:128px',
      onchange() {
        chooseInputs(index, this.value, mix, defaultSource);
      },
    },
    ...options(choices, isDetailed ? CUSTOM : mix.inputs),
  );
  const level = levelInput({
    value: mix.db,
    range: LEVEL_RANGES[amp],
    style: 'width:66px',
    'aria-label': 'Pegel für Kanal ' + label,
    disabled: editor.showOriginal || !mix.inputs || isDetailed,
    onLevel: (db) => changeMix(index, { ...mix, db }),
  });
  const unit = build('span', { class: 'small' }, 'dB');
  return build(
    'div',
    { style: 'margin-top:7px' },
    build('div', { class: 'row' }, channelName(channel, index), select, level, unit),
    isDetailed ? detailedMixer(channel, index) : null,
  );
}

/** Only the IPD has analog and AES connectors. They are chosen for both channels. */
function connectorChoice(source) {
  function choose(newSource) {
    recordUndoStep();
    for (const channel of editor.preset.kanaele) {
      const mix = readMix(channel, 'IPD');
      if (isSimple(mix)) {
        writeMix(channel, 'IPD', { ...mix, source: newSource });
      }
    }
    redraw();
  }
  return build(
    'label',
    { class: 'row small', style: 'margin-top:10px' },
    'Buchsen',
    build(
      'select',
      {
        disabled: editor.showOriginal,
        'aria-label': 'Buchsen',
        onchange() {
          choose(this.value);
        },
      },
      ...options(SOURCE_CHOICES, source),
    ),
  );
}

export function inputCard() {
  const { kanaele: channels, amp } = shownPreset();
  const mixes = channels.map((channel) => readMix(channel, amp));
  const source = mixes.find(isSimple)?.source || 'a';
  return card(
    'Eingangswahl',
    build('div', { class: 'small' }, 'Welcher Eingang auf welchen Ausgang geht'),
    ...channels.map((channel, i) => outputRow(channel, i, source)),
    isCvr() ? null : connectorChoice(source),
  );
}
