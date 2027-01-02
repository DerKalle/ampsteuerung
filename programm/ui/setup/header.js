// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Header buttons, channel tabs, linked channels and keyboard shortcuts.

import { $ } from '../shared/dom.js';
import { openConversionDialog } from './conversion.js';
import { channelLabel, findDifferences } from './differences.js';
import {
  canRedo,
  canUndo,
  editor,
  hasUnsavedChanges,
  isCvr,
  isSame,
  onRedraw,
  recordUndoStep,
  redo,
  redraw,
  restoreParkedPreset,
  selectChannel,
  shownPreset,
  undo,
} from './editor.js';
import { build, bulletList, CHANNEL_COLORS, note, showDialog } from './ui.js';
import { showText, updateChildren } from './update.js';

const MAX_LISTED_DIFFERENCES = 300;

export const differenceList = (differences) =>
  bulletList(differences.slice(0, MAX_LISTED_DIFFERENCES));

// ---------- Buttons ----------

function setPressed(selector, isPressed) {
  $(selector).classList.toggle('active', isPressed);
  $(selector).setAttribute('aria-pressed', isPressed);
}

function describeChanges(count) {
  if (editor.showOriginal) {
    return 'Stand beim Laden, nur Ansicht';
  }
  return count === 1 ? '1 Änderung' : count + ' Änderungen';
}

function describeParked(parked) {
  const others = parked.length > 1 ? `, dahinter ${parked.length - 1} weitere` : '';
  return `Zurück zu „${parked.at(-1)?.name}“ (nicht gespeichert${others})`;
}

onRedraw(() => {
  const count = findDifferences(editor.original, editor.preset).length;
  $('#changes').classList.toggle('unused', !count && !editor.showOriginal);
  $('#changes').textContent = describeChanges(count);
  $('#parked').hidden = !editor.parked.length;
  $('#parked').textContent = describeParked(editor.parked);
  $('#send').disabled = Boolean(editor.live);
  $('#undo').disabled = !canUndo();
  $('#redo').disabled = !canRedo();
  $('#compare').textContent = editor.showOriginal ? 'Neu zeigen' : 'Alt zeigen';
  setPressed('#compare', editor.showOriginal);
  setPressed('#show-phase', editor.showPhase);
  setPressed('#show-acoustic', editor.showAcoustic);
  setPressed('#show-input', editor.side === 'input');
});

$('#changes').onclick = () => {
  const since = editor.live
    ? 'Seit dem Start von Live. Sie sind schon in der Endstufe, aber auf keinem Presetplatz gespeichert.'
    : 'Seit dem Laden';
  showDialog(
    `Änderungen an „${editor.preset.name}“`,
    note(since),
    differenceList(findDifferences(editor.original, editor.preset)),
  );
};

$('#parked').onclick = restoreParkedPreset;
$('#undo').onclick = undo;
$('#redo').onclick = redo;

$('#compare').onclick = () => {
  editor.showOriginal = !editor.showOriginal;
  redraw();
};
$('#show-phase').onclick = () => {
  editor.showPhase = !editor.showPhase;
  redraw();
};
$('#show-acoustic').onclick = () => {
  editor.showAcoustic = !editor.showAcoustic;
  editor.side = 'output';
  redraw();
};
$('#show-input').onclick = () => {
  editor.side = editor.side === 'input' ? 'output' : 'input';
  editor.selectedBand = -1;
  redraw();
};
$('#preset-name').onchange = (event) => {
  recordUndoStep();
  editor.preset.name = event.target.value.trim() || 'Preset';
  redraw();
};

// ---------- Tabs and linked channels ----------

function channelTab(channel, index) {
  const { preset, original } = editor;
  const isChanged = !isSame(preset.kanaele[index], original.kanaele[index]);
  const state = (isChanged ? '  geändert' : '') + (channel.offen ? '' : '  stumm');
  const isSelected = index === editor.channel;
  return build(
    'button',
    {
      class: isSelected ? 'tab selected' : 'tab',
      role: 'tab',
      'aria-selected': isSelected,
      style: '--c:' + CHANNEL_COLORS[index],
      onclick() {
        selectChannel(index);
        redraw();
      },
    },
    `${channelLabel(index, preset.amp)}  ${channel.name || 'ohne Name'}`,
    build('span', { class: 'small' }, state),
  );
}

function linkChoice(channel, index) {
  if (index === editor.channel) {
    return null;
  }
  const input = build('input', {
    type: 'checkbox',
    checked: editor.linked.has(index),
    onchange() {
      if (this.checked) {
        editor.linked.add(index);
      } else {
        editor.linked.delete(index);
      }
      redraw();
    },
  });
  const label = channelLabel(index, editor.preset.amp);
  return build('label', { class: 'row' }, input, `Kanal ${label} ${channel.name}`);
}

onRedraw(() => {
  const { preset } = editor;
  $('#amp-type').textContent = preset.amp;
  showText($('#preset-name'), preset.name);
  $('#tabs').className = isCvr() ? '' : 'two';
  updateChildren($('#tabs'), ...shownPreset().kanaele.map(channelTab));
  updateChildren(
    $('#linked'),
    build('span', { class: 'small' }, 'Änderungen auch in:'),
    ...preset.kanaele.map(linkChoice).filter(Boolean),
    build(
      'button',
      { class: 'push-right', onclick: openConversionDialog },
      `Für ${isCvr() ? 'IPD' : 'CVR'} umrechnen …`,
    ),
  );
});

// ---------- Keyboard ----------

document.addEventListener('keydown', (event) => {
  const isShortcut = event.ctrlKey || event.metaKey;
  // Inside a field the browser undoes the typing
  if (!isShortcut || $('#dialog').open || event.target.tagName === 'INPUT') {
    return;
  }
  const isUndoKey = event.key.toLowerCase() === 'z';
  if (!isUndoKey && event.key !== 'y') {
    return;
  }
  event.preventDefault();
  if (isUndoKey && !event.shiftKey) {
    undo();
  } else {
    redo();
  }
});

window.onbeforeunload = (event) => {
  if (hasUnsavedChanges() || editor.parked.length) {
    event.preventDefault();
  }
};
