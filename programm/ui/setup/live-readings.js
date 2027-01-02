// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Meters and mute buttons of the live connection.

import { $ } from '../shared/dom.js';
import { clamp } from '../shared/format.js';
import { editor, redraw, shownPreset } from './editor.js';
import { formatNumber } from './numbers.js';
import { build, CHANNEL_COLORS, showMessage } from './ui.js';

const ERROR_COLOR = '#ff8a87';
/** Perhaps "no load connected", see cvr/readings.py. Shown, but not as a fault. */
const UNKNOWN_STATE = 'Zustand 3';
const LIMITER_COLOR = 'var(--ge)';
/** Older readings are marked. */
const MAX_AGE_S = 2;
const LIMITING_DB = 0.5;
const VOLTS_AT_0_DBU = 0.775;
/** The input readings of the CVR refer to this gain, measured. */
const INPUT_REFERENCE_GAIN = 43;
/** Range of the input meter in dBu: -50 to +20. */
const METER_BOTTOM_DBU = -50;
const METER_RANGE_DB = 70;
const NO_SIGNAL_DBU = -60;

function describeState({ fehler: error, alter: age, mess: readings }) {
  if (error) {
    return error;
  }
  if (age > MAX_AGE_S) {
    return `Messwerte sind ${Math.round(age)} s alt`;
  }
  return readings ? `Netzteil ${formatNumber(readings.netzteil_c, 0)} °C` : '';
}

function toggleMute(index) {
  if (editor.showOriginal) {
    showMessage('Erst „Neu zeigen“');
    return;
  }
  // No undo step: the button itself takes it back, and undo leaves the mutes alone
  const channel = editor.preset.kanaele[index];
  channel.offen = !channel.offen;
  redraw();
}

const bar = () => build('div', { class: 'bar' }, build('i'));
const line = () => build('div', { class: 'small' });

const channelBox = (_, index) =>
  build(
    'div',
    { class: 'live-channel', style: '--c:' + CHANNEL_COLORS[index] },
    build('b'),
    line(),
    bar(),
    line(),
    bar(),
    line(),
    build('button', { onclick: () => toggleMute(index) }),
  );

function setBar(node, percent, color = '') {
  node.firstChild.style.width = clamp(percent, 0, 100) + '%';
  node.firstChild.style.background = color;
}

function showInput([text, meter], index, channel, readings) {
  const volts = readings.eingang_v[index] * 10 ** ((INPUT_REFERENCE_GAIN - channel.gain) / 20);
  const dbu = 20 * Math.log10(Math.max(volts, 1e-6) / VOLTS_AT_0_DBU);
  const level = dbu < NO_SIGNAL_DBU ? 'kein Signal' : formatNumber(dbu, 0) + ' dBu';
  text.textContent = `Eingang ${index + 1}: ${level}`;
  setBar(meter, ((dbu - METER_BOTTOM_DBU) / METER_RANGE_DB) * 100);
}

function showOutput([text, meter, status], index, channel, readings) {
  const volts = readings.ausgang_v[index];
  const amperes = readings.ausgang_a[index];
  const reduction = Math.abs(readings.begrenzung_db[index]);
  const state = readings.zustand[index];
  const isLimiting = reduction > LIMITING_DB;
  const isNormal = ['normal', '-'].includes(state);
  text.textContent = `Ausgang: ${formatNumber(volts, 1)} V, ${formatNumber(amperes, 1)} A`;
  setBar(meter, (volts / channel.schutz.rms_v) * 100, isLimiting ? LIMITER_COLOR : '');
  const parts = [formatNumber(readings.temperatur_c[index], 0) + ' °C'];
  let color = '';
  if (!isNormal) {
    parts.push(state);
    color = state === UNKNOWN_STATE ? '' : ERROR_COLOR;
  }
  if (isLimiting) {
    parts.unshift(`Limiter ${formatNumber(reduction, 1)} dB`);
    color = LIMITER_COLOR;
  }
  status.textContent = parts.join(', ');
  status.style.color = color;
}

function showChannel(node, index, readings) {
  const [title, inputText, inputBar, outputText, outputBar, status, muteButton] = node.children;
  const channel = shownPreset().kanaele[index];
  const isOpen = editor.preset.kanaele[index].offen;
  title.textContent = `${index + 1} ${channel.name || ''}`;
  showInput([inputText, inputBar], index, channel, readings);
  showOutput([outputText, outputBar, status], index, channel, readings);
  muteButton.textContent = isOpen ? 'Stumm schalten' : 'STUMM, öffnen';
  muteButton.classList.toggle('muted', !isOpen);
}

/** @param state answer of /live */
export function showLiveReadings(state) {
  const { mess: readings } = state;
  $('#live-status').textContent = describeState(state);
  $('#live-status').style.color = state.fehler || state.alter > MAX_AGE_S ? ERROR_COLOR : '';
  if (!readings) {
    return;
  }
  const boxes = $('#live-channels');
  if (!boxes.children.length) {
    boxes.replaceChildren(...editor.preset.kanaele.map(channelBox));
  }
  [...boxes.children].forEach((node, i) => showChannel(node, i, readings));
}
