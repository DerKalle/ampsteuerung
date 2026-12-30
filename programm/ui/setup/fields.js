// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Input fields bound to a value of the selected channel.

import { clamp } from '../shared/format.js';
import {
  changeValue,
  editor,
  getPath,
  isPathChanged,
  onRefresh,
  redraw,
  refresh,
  shownChannel,
} from './editor.js';
import { formatNumber, parseNumber, showsMetres, SPEED_OF_SOUND } from './numbers.js';
import { build, labelled, showMessage } from './ui.js';

/** Conversion to metres may exceed the maximum by a rounding error. */
const ROUNDING_TOLERANCE = 0.02;
const FAST_STEP = 10;

let refreshers = [];

onRefresh(() => {
  for (const update of refreshers) {
    update();
  }
});

/** Call before the fields are built again. */
export function forgetFields() {
  refreshers = [];
}

const valueAt = (path) => getPath(shownChannel(), path);

/** Reads what was typed. Returns null and tells the range if it is not allowed. */
function readInput(text, { label, min, max, factor }) {
  let value = parseNumber(text);
  if (factor !== 1) {
    value = Number((value / factor).toFixed(3));
    if (value > max && value < max + ROUNDING_TOLERANCE) {
      value = max;
    }
  }
  if (value >= min && value <= max) {
    return value;
  }
  showMessage(`${label}: ${formatNumber(min * factor)} bis ${formatNumber(max * factor)}`);
  return null;
}

function stepWithArrowKeys(event, { path, min, max, step }) {
  const direction = { ArrowUp: 1, ArrowDown: -1 }[event.key];
  if (!direction) {
    return;
  }
  event.preventDefault();
  const change = direction * step * (event.shiftKey ? FAST_STEP : 1);
  changeValue(path, clamp(Number((valueAt(path) + change).toFixed(3)), min, max), true);
  refresh();
}

/**
 * Number with range check and arrow keys.
 * @param options label, path, min, max; optional step, digits, and `factor` from the stored to
 *   the shown value
 */
export function numberInput(options) {
  const settings = { step: 1, digits: 2, factor: 1, ...options };
  const { label, path, digits, factor } = settings;
  const shownText = () => formatNumber(valueAt(path) * factor, digits);
  const input = build('input', {
    id: 'field-' + path.replaceAll('.', '-'),
    inputMode: 'decimal',
    value: shownText(),
    disabled: editor.showOriginal,
    'aria-label': label,
    onfocus: () => input.select(),
    onkeydown: (event) => stepWithArrowKeys(event, settings),
    onchange() {
      if (input.value === shownText()) {
        return;
      }
      const value = readInput(input.value, settings);
      if (value === null) {
        input.value = shownText();
        return;
      }
      changeValue(path, value);
      redraw();
    },
  });
  refreshers.push(() => {
    // Do not overwrite what is being typed
    const isTyping = document.activeElement === input && editor.lastPath !== path;
    if (!isTyping || editor.drag) {
      input.value = shownText();
    }
  });
  return input;
}

export function numberField(options) {
  const field = labelled(options.label, numberInput(options));
  field.classList.toggle('changed', isPathChanged(options.path));
  return field;
}

/** Delay in metres or milliseconds, as chosen by the user. Stored in milliseconds. */
export function delayField(path, limits) {
  const range = { path, ...limits };
  return showsMetres()
    ? numberField({
        ...range,
        label: 'Delay m',
        step: 0.01 / SPEED_OF_SOUND,
        factor: SPEED_OF_SOUND,
      })
    : numberField({ ...range, label: 'Delay ms', step: 0.01, digits: 3 });
}

/** Select. Shows the current value even if it is not among the choices. */
export function choiceInput(label, path, choices) {
  const current = valueAt(path);
  const texts = choices.includes(current) ? choices : [...choices, current];
  return build(
    'select',
    {
      disabled: editor.showOriginal,
      'aria-label': label,
      onchange() {
        changeValue(path, this.value);
        redraw();
      },
    },
    ...texts.map((text) => build('option', { value: text, selected: text === current }, text)),
  );
}

export function checkbox(path, { inverted = false, ...attributes } = {}) {
  return build('input', {
    type: 'checkbox',
    checked: valueAt(path) !== inverted,
    disabled: editor.showOriginal,
    onchange() {
      changeValue(path, this.checked !== inverted);
      redraw();
    },
    ...attributes,
  });
}

/** @param inverted ticked means that the stored value is false */
export const labelledCheckbox = (text, path, inverted = false) =>
  build('label', { class: 'row small' }, checkbox(path, { inverted }), text);
