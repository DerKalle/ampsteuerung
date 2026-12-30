// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The preset being edited, with undo, and what the page currently shows of it.

import { findDifferences } from './differences.js';

const MAX_UNDO_STEPS = 200;
/** Steps with arrow keys or wheel within this time count as one change. */
const CONTINUOUS_CHANGE_MS = 900;

export const editor = {
  preset: null,
  /** The preset as loaded, to compare with. */
  original: null,
  showOriginal: false,
  /** Index of the selected channel. */
  channel: 0,
  /** Channels that are changed together with the selected one. */
  linked: new Set(),
  /** 'output', or 'input' for the EQ in front of the matrix. */
  side: 'output',
  selectedBand: -1,
  showPhase: false,
  showAcoustic: false,
  /** Channels whose mixer is shown in detail although a simple choice would describe it. */
  customMixers: new Set(),
  /** EQ band being dragged in the chart: { band, before, moved }. */
  drag: null,
  /** Path of the last changed value. */
  lastPath: '',
  /** Set by live.js while connected to an amplifier. */
  live: null,
  /** Unsaved preset that was replaced by another one. */
  parked: null,
};

let undoStack = [];
let redoStack = [];
let savedState = null;
let lastChangeTime = 0;

export const copy = (value) => JSON.parse(JSON.stringify(value));
export const isSame = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---------- Redrawing ----------

const views = [];
const quickViews = [];

export const onRedraw = (view) => views.push(view);
/** `view` must be fast and must not replace elements that the user is operating. */
export const onRefresh = (view) => quickViews.push(view);

/** Updates curve, values, buttons and the live connection, for example while dragging. */
export function refresh() {
  for (const view of quickViews) {
    view();
  }
  // A dragged band goes to the amplifier when it is released
  if (!editor.drag) {
    editor.live?.push();
  }
}

/** Rebuilds the page and keeps the focus. */
export function redraw() {
  const focused = document.activeElement?.id;
  for (const view of views) {
    view();
  }
  refresh();
  if (focused) {
    document.getElementById(focused)?.focus({ preventScroll: true });
  }
}

// ---------- Access by path, for example 'eq.0.hz' ----------

export const getPath = (object, path) =>
  path.split('.').reduce((value, key) => value?.[key], object);

function setPath(object, path, value) {
  const keys = path.split('.');
  const last = keys.pop();
  const parent = keys.length ? getPath(object, keys.join('.')) : object;
  parent[last] = value;
}

export const shownPreset = () => (editor.showOriginal ? editor.original : editor.preset);
export const shownChannel = () => shownPreset().kanaele[editor.channel];
export const currentChannel = () => editor.preset.kanaele[editor.channel];
export const isCvr = () => editor.preset.amp === 'CVR';
/** Prefix for paths of filters: those of the channel or of its input. */
export const filterPrefix = () => (editor.side === 'input' ? 'ein.' : '');

export const isPathChanged = (path) =>
  !isSame(getPath(currentChannel(), path), getPath(editor.original.kanaele[editor.channel], path));

// ---------- Changes ----------

export function recordUndoStep() {
  undoStack.push(JSON.stringify(editor.preset));
  if (undoStack.length > MAX_UNDO_STEPS) {
    undoStack.shift();
  }
  redoStack = [];
}

/** Channels that a change belongs to. The input selection is never changed together. */
export function affectedChannels(path) {
  const indices = new Set([editor.channel, ...(path.startsWith('mix') ? [] : editor.linked)]);
  return [...indices].map((i) => editor.preset.kanaele[i]);
}

/** Linked channels can differ here, so a new value goes only to those that had the same. */
const LEVEL_FIELDS = ['gain', 'trim', 'volume', 'offen'];

function changedChannels(path) {
  const channels = affectedChannels(path);
  if (!LEVEL_FIELDS.includes(path)) {
    return channels;
  }
  const before = getPath(currentChannel(), path);
  return channels.filter((channel) => isSame(getPath(channel, path), before));
}

export function changeValue(path, value, isContinuous = false) {
  const now = Date.now();
  const isSameStep =
    isContinuous && editor.lastPath === path && now - lastChangeTime < CONTINUOUS_CHANGE_MS;
  if (!isSameStep) {
    recordUndoStep();
  }
  editor.lastPath = path;
  lastChangeTime = now;
  for (const channel of changedChannels(path)) {
    setPath(channel, path, copy(value));
  }
}

export function beginDrag(band) {
  editor.selectedBand = band;
  editor.drag = { band, before: JSON.stringify(editor.preset), moved: false };
}

export function endDrag() {
  const { before, moved } = editor.drag;
  editor.drag = null;
  if (moved) {
    undoStack.push(before);
    redoStack = [];
  }
}

export const canUndo = () => undoStack.length > 0;
export const canRedo = () => redoStack.length > 0;

function step(from, to) {
  if (from.length && !editor.showOriginal) {
    to.push(JSON.stringify(editor.preset));
    const { kanaele: before } = editor.preset;
    editor.preset = JSON.parse(from.pop());
    if (editor.live) {
      // Somebody can have muted an output meanwhile, and undo must not open it
      editor.preset.kanaele.forEach((channel, i) => (channel.offen = before[i].offen));
    }
    redraw();
  }
}

export const undo = () => step(undoStack, redoStack);
export const redo = () => step(redoStack, undoStack);

// ---------- Selection ----------

const COMPARED_FIELDS = ['name', 'hp', 'lp', 'eq', 'aus', 'schutz'];

const isSameBox = (a, b) => a.name && COMPARED_FIELDS.every((field) => isSame(a[field], b[field]));

/**
 * Channels with the same settings are edited together, visible as ticked boxes. The link of the
 * IPD is not used: it does not couple anything during operation.
 */
export function selectChannel(index) {
  const { kanaele: channels } = editor.preset;
  editor.channel = index;
  editor.selectedBand = -1;
  editor.linked = new Set(
    [...channels.keys()].filter((i) => i !== index && isSameBox(channels[i], channels[index])),
  );
}

// ---------- Documents ----------

export const hasUnsavedChanges = () =>
  editor.preset !== null && JSON.stringify(editor.preset) !== savedState;

export function markSaved(preset = editor.preset) {
  savedState = JSON.stringify(preset);
}

/** For presets that exist only here, like converted ones. */
export function markUnsaved() {
  savedState = '';
  refresh();
}

/** Never asks: unsaved changes are kept aside and come back with one button. */
export function parkUnsavedPreset() {
  if (editor.live || !hasUnsavedChanges()) {
    return;
  }
  if (savedState && !findDifferences(JSON.parse(savedState), editor.preset).length) {
    return;
  }
  editor.parked = copy(editor.preset);
}

export function showPreset(preset, { channel = 0, original = preset } = {}) {
  if (preset.amp === 'IPD') {
    preset.kopplung = [false, false];
  }
  undoStack = [];
  redoStack = [];
  Object.assign(editor, {
    preset,
    original: copy(original),
    showOriginal: false,
    side: 'output',
    customMixers: new Set(),
  });
  selectChannel(Math.min(channel, preset.kanaele.length - 1));
  markSaved(original);
}

export function openPreset(preset) {
  parkUnsavedPreset();
  // Ending the live connection changes nothing in the amplifier
  editor.live?.end();
  showPreset(preset);
  redraw();
}

export function restoreParkedPreset() {
  const { parked } = editor;
  editor.parked = null;
  openPreset(parked);
  markUnsaved();
}
