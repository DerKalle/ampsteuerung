// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Pointer and wheel on the chart: moves EQ bands and shows the value under the pointer.

import { $ } from '../shared/dom.js';
import { clamp } from '../shared/format.js';
import { frequencyAt, levelAt, VIEW_HEIGHT, VIEW_WIDTH } from './chart-svg.js';
import { decibelsOf } from './complex.js';
import {
  affectedChannels,
  beginDrag,
  changeValue,
  currentChannel,
  editor,
  endDrag,
  filterPrefix,
  getPath,
  isCvr,
  redraw,
  refresh,
  shownChannel,
  shownPreset,
} from './editor.js';
import { filterResponse, totalGain } from './filters.js';
import { LIMITS } from './limits.js';
import { formatNumber } from './numbers.js';

const WHEEL_FACTOR = 1.1;

const bandPath = (band) => `${filterPrefix()}eq.${band}`;

/** Index of the EQ band under the pointer, or null. */
function bandUnder(event) {
  const { band } = event.target.dataset;
  return band === undefined || editor.showOriginal ? null : Number(band);
}

function positionOf(event) {
  const box = $('#chart').getBoundingClientRect();
  return {
    x: ((event.clientX - box.left) / box.width) * VIEW_WIDTH,
    y: ((event.clientY - box.top) / box.height) * VIEW_HEIGHT,
  };
}

const baseLevel = (preset) => (editor.side === 'input' ? 0 : totalGain(preset, editor.channel));

function showValueAt(f) {
  if (f < 20 || f > 20000) {
    return;
  }
  const part = editor.side === 'input' ? shownChannel().ein : shownChannel();
  const response = filterResponse(part, f, editor.preset.amp);
  const level = baseLevel(shownPreset()) + decibelsOf(response);
  const frequency = f < 1000 ? Math.round(f) + ' Hz' : formatNumber(f / 1000, 2) + ' kHz';
  $('#chart-readout').textContent = `${frequency}  ${formatNumber(level, 1)} dB`;
}

/** The CVR takes tenths of a hertz below 100 Hz. */
function roundFrequency(f) {
  return isCvr() && f < 100 ? Math.round(f * 10) / 10 : Math.round(f);
}

const levelUnder = (y) => levelAt(y) - baseLevel(editor.preset);

/** Fingers never hit the centre of the handle, so the band must not jump there. */
function rememberGrip({ x, y }) {
  const { hz, db = 0 } = getPath(currentChannel(), bandPath(editor.drag.band));
  Object.assign(editor.drag, {
    ratio: hz / frequencyAt(x),
    offset: db - levelUnder(y),
    // A preset can have more than the usual range
    limit: Math.max(LIMITS[editor.preset.amp].eqLevel.max, Math.abs(db)),
  });
}

function moveBand({ x, y }) {
  const { band: index, ratio, offset, limit } = editor.drag;
  const { min, max } = LIMITS[editor.preset.amp].frequency;
  const path = bandPath(index);
  const level = clamp(levelUnder(y) + offset, -limit, limit);
  for (const channel of affectedChannels(path)) {
    const band = getPath(channel, path);
    band.hz = roundFrequency(clamp(frequencyAt(x) * ratio, min, max));
    if (!band.typ.includes('pass') && band.typ !== 'Notch') {
      band.db = Math.round(level * 10) / 10;
    }
  }
  editor.lastPath = path;
  editor.drag.moved = true;
  refresh();
}

$('#chart').onpointerdown = (event) => {
  const band = bandUnder(event);
  if (band !== null) {
    $('#chart').setPointerCapture(event.pointerId);
    beginDrag(band);
    rememberGrip(positionOf(event));
    redraw();
  }
};

$('#chart').onpointermove = (event) => {
  const position = positionOf(event);
  if (editor.drag) {
    moveBand(position);
  } else if (editor.preset) {
    showValueAt(frequencyAt(position.x));
  }
};

$('#chart').onpointerup = $('#chart').onpointercancel = () => {
  if (editor.drag) {
    endDrag();
    redraw();
  }
};

function changeQuality(event) {
  const band = bandUnder(event);
  if (band === null) {
    return;
  }
  event.preventDefault();
  const path = bandPath(band) + '.q';
  const factor = event.deltaY < 0 ? WHEEL_FACTOR : 1 / WHEEL_FACTOR;
  const q = clamp(
    getPath(currentChannel(), path) * factor,
    0.1,
    LIMITS[editor.preset.amp].quality.max,
  );
  changeValue(path, Number(q.toFixed(2)), true);
  refresh();
}

// Not passive, so that the page does not scroll
$('#chart').addEventListener('wheel', changeQuality, { passive: false });
