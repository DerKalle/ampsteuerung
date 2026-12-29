// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Drawing area of the frequency response: scales, grid and lines.

import { $ } from '../shared/dom.js';
import { FREQUENCIES } from './filters.js';

const SVG_NAMESPACE = 'http://www.w3.org/2000/svg';
export const VIEW_WIDTH = 1000;
export const VIEW_HEIGHT = 380;
const LEFT = 40;
const RIGHT = 990;
const TOP = 14;
const BOTTOM = 360;
const LOWEST_FREQUENCY = 20;
const FREQUENCY_RATIO = 1000;
const RANGE_DB = 60;
const MIDDLE_Y = 187;
const PHASE_HEIGHT = 160;
/** A larger step in degrees is a wrap around ±180°. */
const PHASE_WRAP = 200;

const GRID_FREQUENCIES = [
  20, 30, 40, 50, 60, 80, 100, 200, 300, 400, 500, 1000, 2000, 3000, 5000, 10000, 20000,
];
const LABELLED_FREQUENCIES = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];

/** Level at the top edge in dB. */
export const scale = { top: 48 };

export const xOf = (f) =>
  LEFT + (Math.log(f / LOWEST_FREQUENCY) / Math.log(FREQUENCY_RATIO)) * (RIGHT - LEFT);
export const frequencyAt = (x) =>
  LOWEST_FREQUENCY * Math.exp(((x - LEFT) / (RIGHT - LEFT)) * Math.log(FREQUENCY_RATIO));
export const yOf = (db) => TOP + ((scale.top - db) / RANGE_DB) * (BOTTOM - TOP);
export const levelAt = (y) => scale.top - ((y - TOP) * RANGE_DB) / (BOTTOM - TOP);

/** Chooses the top edge so that `db` fits, in steps of the grid. */
export function fitScale(db) {
  scale.top = Math.ceil(db / 6) * 6;
}

export function svgNode(tag, attributes, text) {
  const node = document.createElementNS(SVG_NAMESPACE, tag);
  for (const name in attributes) {
    node.setAttribute(name, attributes[name]);
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

export const append = (...nodes) => $('#chart').append(...nodes);

/** Text at the right edge. */
export const appendNote = (text, y) =>
  append(svgNode('text', { x: 985, y, 'text-anchor': 'end' }, text));

const gridLine = (x1, x2, y1, y2, stroke) => svgNode('line', { x1, x2, y1, y2, stroke });

export function drawGrid() {
  for (let db = scale.top - RANGE_DB; db <= scale.top; db += 6) {
    append(gridLine(LEFT, RIGHT, yOf(db), yOf(db), db === 0 ? '#566370' : '#262e36'));
    if (db % 12 === 0) {
      append(svgNode('text', { x: 34, y: yOf(db) + 4, 'text-anchor': 'end' }, db));
    }
  }
  for (const f of GRID_FREQUENCIES) {
    append(gridLine(xOf(f), xOf(f), TOP, BOTTOM, '#262e36'));
    if (LABELLED_FREQUENCIES.includes(f)) {
      const label = f < 1000 ? f : f / 1000 + 'k';
      append(svgNode('text', { x: xOf(f), y: 375, 'text-anchor': 'middle' }, label));
    }
  }
}

/** Path through one y value per frequency; null interrupts the line. */
function linePath(values, breaksBetween = () => false) {
  let path = '';
  let previous = null;
  values.forEach((y, i) => {
    if (y !== null) {
      const command = previous === null || breaksBetween(previous, y) ? 'M' : 'L';
      path += `${command}${xOf(FREQUENCIES[i]).toFixed(1)} ${y.toFixed(1)}`;
    }
    previous = y;
  });
  return path;
}

/** Line of levels in dB, one per entry of FREQUENCIES. */
export function levelLine(levels, attributes) {
  const inside = (db) => Math.min(BOTTOM + 2, Math.max(TOP - 4, yOf(db)));
  const path = linePath(levels.map((db) => (db === null ? null : inside(db))));
  return svgNode('path', { d: path, fill: 'none', ...attributes });
}

/** Dashed line of angles in degrees over the full height. */
export function phaseLine(angles, attributes) {
  const position = (angle) => MIDDLE_Y - (angle / 180) * PHASE_HEIGHT;
  const wrapDistance = (PHASE_WRAP / 180) * PHASE_HEIGHT;
  const path = linePath(
    angles.map((angle) => (angle === null ? null : position(angle))),
    (a, b) => Math.abs(a - b) > wrapDistance,
  );
  return svgNode('path', { d: path, fill: 'none', 'stroke-dasharray': '5 4', ...attributes });
}

export const degrees = (radians) => (radians * 180) / Math.PI;
