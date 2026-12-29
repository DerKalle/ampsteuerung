// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Chart "with box": preset times measurement of each box, and the sum.

import { add, phase, scale as scaleValue } from './complex.js';
import {
  append,
  appendNote,
  degrees,
  drawGrid,
  fitScale,
  levelLine,
  phaseLine,
  scale,
} from './chart-svg.js';
import { editor } from './editor.js';
import { FREQUENCIES, matrixGain } from './filters.js';
import { acousticResponse, levelOf, measurementName } from './measurements.js';
import { CHANNEL_COLORS } from './ui.js';

const DEFAULT_TOP_DB = 48;
/** Phase further below the top edge is noise. */
const PHASE_RANGE_DB = 45;

/** One entry per measured box: channels with the same box are drawn once. */
function measuredChannels(preset) {
  const names = preset.kanaele.map((channel) => channel.name);
  return preset.kanaele
    .map((channel, index) => ({ channel, index }))
    .filter(({ channel, index }) => {
      const isFirst = names.indexOf(channel.name) === index;
      return isFirst && measurementName(channel);
    });
}

function responseOf(preset, { channel, index }) {
  const routing = 10 ** (matrixGain(preset, index) / 20);
  return FREQUENCIES.map((f) => {
    const response = acousticResponse(channel, preset.amp, f, true);
    return response && scaleValue(response, routing);
  });
}

function sumOf(responses) {
  return FREQUENCIES.map((_, i) => {
    const values = responses.map((response) => response[i]).filter(Boolean);
    return values.length ? values.reduce(add) : null;
  });
}

const levelsOf = (response) => response.map((value) => value && levelOf(value));

function phasesOf(response) {
  const lowest = scale.top - PHASE_RANGE_DB;
  return response.map((value) =>
    value && levelOf(value) >= lowest ? degrees(phase(value)) : null,
  );
}

function describe(preset, channels) {
  if (!channels.length) {
    return 'Für diese Boxen gibt es noch keine Messung';
  }
  const names = channels.map(({ channel }) => channel.name);
  const missing = preset.kanaele
    .filter((channel) => channel.name && !measurementName(channel))
    .map((channel) => channel.name);
  const shown = names.length > 1 ? 'Weiß: Summe aus ' + names.join(' und ') : names[0];
  return shown + (missing.length ? '. Ohne Messung: ' + [...new Set(missing)].join(', ') : '');
}

export function drawAcousticChart(preset) {
  const channels = measuredChannels(preset);
  const responses = channels.map((channel) => responseOf(preset, channel));
  const sum = sumOf(responses);
  const levels = [sum, ...responses].flatMap(levelsOf).filter((db) => db !== null);
  fitScale(levels.length ? Math.max(...levels) + 4 : DEFAULT_TOP_DB);
  drawGrid();
  responses.forEach((response, i) => {
    const stroke = CHANNEL_COLORS[channels[i].index];
    append(levelLine(levelsOf(response), { stroke, 'stroke-width': 2 }));
    if (editor.showPhase) {
      append(phaseLine(phasesOf(response), { stroke, 'stroke-width': 1.3 }));
    }
  });
  if (responses.length > 1) {
    append(levelLine(levelsOf(sum), { stroke: '#fff', 'stroke-width': 2.6, class: 'sum' }));
  }
  appendNote(describe(preset, channels), 26);
}
