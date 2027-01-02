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
  shownChannel,
  shownPreset,
} from './editor.js';
import { filterResponse, totalGain } from './filters.js';
import { LIMITS } from './limits.js';
import { formatNumber } from './numbers.js';

const WHEEL_FACTOR = 1.1;
/** How far beside a handle a finger may touch, in pixels of the screen. */
const TOUCH_RADIUS = 24;

const bandPath = (band) => `${filterPrefix()}eq.${band}`;

function distanceTo(handle, event) {
  const box = handle.getBoundingClientRect();
  return Math.hypot(
    event.clientX - (box.left + box.right) / 2,
    event.clientY - (box.top + box.bottom) / 2,
  );
}

function handleNear(event) {
  const near = [...document.querySelectorAll('#chart .handle')]
    .map((handle) => ({ handle, distance: distanceTo(handle, event) }))
    .filter(({ distance }) => distance <= TOUCH_RADIUS)
    .sort((a, b) => a.distance - b.distance);
  return near[0]?.handle;
}

const isTouch = (event) => event.pointerType === 'touch';

/** Index of the EQ band under the pointer, or null. */
function bandUnder(event) {
  const handle = isTouch(event) ? handleNear(event) : event.target;
  const band = handle?.dataset.band;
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
  redraw();
}

/** By touch the first tap only selects, so that scrolling the page cannot move a band. */
let touchedBand = null;

$('#chart').onpointerdown = (event) => {
  const band = bandUnder(event);
  touchedBand = isTouch(event) ? band : null;
  if (band !== null && (!isTouch(event) || band === editor.selectedBand)) {
    $('#chart').setPointerCapture(event.pointerId);
    beginDrag(band);
    rememberGrip(positionOf(event));
    if (!isTouch(event)) {
      redraw(); // By touch this would replace the handle before keepPageStill gets its event
    }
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

$('#chart').onpointerup = (event) => {
  if (editor.drag) {
    endDrag();
    redraw();
  } else if (editor.preset && isTouch(event) && bandUnder(event) === touchedBand) {
    editor.selectedBand = touchedBand ?? -1;
    redraw();
  }
};

// Also when a touch turns out to be scrolling
$('#chart').onpointercancel = () => {
  if (editor.drag) {
    endDrag();
    redraw();
  }
};

/** Otherwise the browser would scroll the page instead of moving the band up or down. */
function keepPageStill(event) {
  if (editor.drag) {
    event.preventDefault();
  }
}

$('#chart').addEventListener('touchstart', keepPageStill, { passive: false });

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
  redraw();
}

// Not passive, so that the page does not scroll
$('#chart').addEventListener('wheel', changeQuality, { passive: false });

if (matchMedia('(pointer: coarse)').matches) {
  $('#chart-readout').textContent = 'Punkt antippen, dann ziehen: Frequenz und Pegel.';
}
