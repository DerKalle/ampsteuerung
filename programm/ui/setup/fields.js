// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Input fields bound to a value of the selected channel.

import { clamp } from '../shared/format.js';
import { changeValue, getPath, isLocked, isPathChanged, redraw, shownChannel } from './editor.js';
import { formatNumber, parseNumber, showsMetres, SPEED_OF_SOUND } from './numbers.js';
import { build, showMessage } from './ui.js';
import { showText } from './update.js';

/** Conversion to metres may exceed the maximum by a rounding error. */
const ROUNDING_TOLERANCE = 0.02;
const FAST_STEP = 10;
const ARROW_DIRECTIONS = { ArrowUp: 1, ArrowDown: -1 };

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

function changeByStep(direction, isFast, { path, min, max, step }) {
  const change = direction * step * (isFast ? FAST_STEP : 1);
  changeValue(path, clamp(Number((valueAt(path) + change).toFixed(3)), min, max), true);
  redraw();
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
  return build('input', {
    id: 'field-' + path.replaceAll('.', '-'),
    inputMode: 'decimal',
    value: shownText(),
    disabled: isLocked(path),
    'aria-label': label,
    onfocus() {
      this.select();
    },
    onkeydown(event) {
      const direction = ARROW_DIRECTIONS[event.key];
      if (direction) {
        event.preventDefault();
        this.value = shownText(); // The step starts at the value, not at a half-typed number
        changeByStep(direction, event.shiftKey, settings);
      }
    },
    // The browser reports no change if the typed text equals the one before the typing
    onblur() {
      showText(this, shownText());
    },
    onchange() {
      const value = this.value === shownText() ? null : readInput(this.value, settings);
      if (value === null) {
        this.value = shownText();
        return;
      }
      changeValue(path, value);
      redraw();
    },
  });
}

export function numberField(options) {
  const className = isPathChanged(options.path) ? 'field changed' : 'field';
  return build('label', { class: className }, options.label, numberInput(options));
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

/**
 * Select. Shows the current value even if it is not among the choices.
 * @param onChoose called with the new value if more has to change than this value
 */
export function choiceInput(label, path, choices, onChoose = null) {
  const current = valueAt(path);
  const texts = choices.includes(current) ? choices : [...choices, current];
  return build(
    'select',
    {
      disabled: isLocked(path),
      'aria-label': label,
      onchange() {
        if (onChoose) {
          onChoose(this.value);
          return;
        }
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
    disabled: isLocked(path),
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
