// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Controls used on several pages: dialog, slider, level meter, mute button.

import { $, button, element, setText } from '../shared/dom.js';
import { clamp } from '../shared/format.js';

const SEND_INTERVAL_MS = 50;
/** After touching a control, readings from the amplifier do not move it for this long. */
const HOLD_AFTER_TOUCH_MS = 900;
const PEAK_HOLD_MS = 1500;

const lastTouched = {};

export const touch = (key) => (lastTouched[key] = performance.now());
/** The control shows something else now, for example another band. */
export const forgetTouch = (key) => delete lastTouched[key];
export const recentlyTouched = (key) =>
  performance.now() - (lastTouched[key] ?? -Infinity) < HOLD_AFTER_TOUCH_MS;

/** Limits calls to one per interval. The last arguments always get through. */
export function throttle(callback) {
  let timer = 0;
  let latestArguments;
  let lastCall = 0;
  return (...args) => {
    latestArguments = args;
    if (timer) {
      return;
    }
    const wait = Math.max(0, SEND_INTERVAL_MS - (performance.now() - lastCall));
    timer = setTimeout(() => {
      timer = 0;
      lastCall = performance.now();
      callback(...latestArguments);
    }, wait);
  };
}

/**
 * Opens the dialog. Arrays in `content` become buttons: [label, action, className].
 * The dialog closes after the action unless it returns false.
 */
export function openDialog(title, ...content) {
  const dialog = $('#dialog');
  const actions = content.filter(Array.isArray);
  const body = content.filter((item) => !Array.isArray(item));
  const footer = element('div', 'row');
  const confirmWithEnter = (event) => {
    if (event.key === 'Enter' && event.target.matches('input')) {
      footer.lastChild.click();
    }
  };
  footer.style.justifyContent = 'flex-end';
  footer.append(button('Abbrechen', () => dialog.close()));
  for (const [label, action, className] of actions) {
    const run = async () => {
      if ((await action()) !== false) {
        dialog.close();
      }
    };
    footer.append(button(label, run, className));
  }
  dialog.onkeydown = confirmWithEnter;
  dialog.replaceChildren(element('h2', '', title), ...body, footer);
  if (!dialog.open) {
    dialog.showModal();
  }
}

const HANDLE_WIDTH = 22;
const GRAB_RADIUS_TOUCH = 26;
const GRAB_RADIUS_MOUSE = 14;
const SCROLL_THRESHOLD = 10;
const DRAG_THRESHOLD = 12;
const TOUCH_SPEED = 0.5;
/** 0: no effect */
const KEY_DIRECTIONS = {
  ArrowUp: 1,
  ArrowRight: 1,
  PageUp: 1,
  ArrowDown: -1,
  ArrowLeft: -1,
  PageDown: -1,
  Home: 0,
  End: 0,
};

function startDrag(event, input) {
  const box = input.getBoundingClientRect();
  const low = Number(input.min);
  const high = Number(input.max);
  const value = Number(input.value);
  const track = box.width - HANDLE_WIDTH;
  const handle = box.left + HANDLE_WIDTH / 2 + ((value - low) / (high - low)) * track;
  const byTouch = event.pointerType !== 'mouse';
  const radius = byTouch ? GRAB_RADIUS_TOUCH : GRAB_RADIUS_MOUSE;
  if (Math.abs(event.clientX - handle) > radius) {
    return null;
  }
  return {
    startX: event.clientX,
    startY: event.clientY,
    startValue: value,
    valuePerPixel: ((high - low) / track) * (byTouch ? TOUCH_SPEED : 1),
    active: !byTouch,
  };
}

/** Decides whether a touch is a drag or the beginning of scrolling. Returns null for scrolling. */
function classifyTouch(drag, event) {
  const distanceX = Math.abs(event.clientX - drag.startX);
  const distanceY = Math.abs(event.clientY - drag.startY);
  if (distanceY > SCROLL_THRESHOLD && distanceY > distanceX) {
    return null;
  }
  if (distanceX >= DRAG_THRESHOLD) {
    drag.active = true;
    drag.startX = event.clientX;
  }
  return drag;
}

/**
 * Makes a range input movable by its handle only. Tapping or swiping over the track does nothing,
 * so scrolling on a phone cannot change a level by accident.
 */
function handleOnly(input, onChange) {
  const track = element('div', 'slider-track');
  track.append(input);
  let drag = null;
  track.onpointerdown = (event) => {
    if (!input.disabled && !event.button) {
      drag = startDrag(event, input);
    }
  };
  track.onpointermove = (event) => {
    if (drag && !drag.active) {
      drag = classifyTouch(drag, event);
    }
    if (!drag?.active) {
      return;
    }
    if (!track.hasPointerCapture(event.pointerId)) {
      track.setPointerCapture(event.pointerId);
    }
    const step = Number(input.step);
    const raw = drag.startValue + (event.clientX - drag.startX) * drag.valuePerPixel;
    const value = clamp(Math.round(raw / step) * step, Number(input.min), Number(input.max));
    if (value !== Number(input.value)) {
      onChange(value);
    }
  };
  track.onpointerup = track.onpointercancel = () => (drag = null);
  return track;
}

/**
 * Slider with minus and plus buttons.
 * @param {object} options key, label, min, max, step
 * @param {function(number)} send receives the new value, throttled
 * @returns {HTMLElement} with `input`, `show(value)`, `setValue(value)`, `setDisabled(flag)`.
 *   Assign `show` to display the value next to the slider.
 */
export function slider({ key, label, min, max, step }, send) {
  const root = element('div', 'stepper');
  const input = element('input');
  Object.assign(input, { type: 'range', min, max, step });
  input.setAttribute('aria-label', label);
  const sendThrottled = throttle(send);
  const change = (value) => {
    input.value = value;
    touch(key);
    root.show?.(Number(input.value));
    sendThrottled(Number(input.value));
  };
  input.oninput = () => change(input.value);
  input.onkeydown = (event) => handleKey(event, input, change, step);
  const track = handleOnly(input, change);
  const minus = button('−', () => change(Number(input.value) - step));
  const plus = button('+', () => change(Number(input.value) + step));
  minus.setAttribute('aria-label', label + ' niedriger');
  plus.setAttribute('aria-label', label + ' höher');
  root.append(minus, track, plus);

  root.input = input;
  root.setValue = (value) => {
    if (!recentlyTouched(key)) {
      input.value = value;
      root.show?.(value);
    }
  };
  root.setDisabled = (disabled) => {
    for (const control of [minus, input, plus]) {
      control.disabled = disabled;
    }
    track.classList.toggle('disabled', disabled);
  };
  return root;
}

/**
 * One key press is one step. Without this, "End" would jump to the loudest level at once. Both
 * directions, because a lower balance or EQ value can also make something louder.
 */
function handleKey(event, input, change, step) {
  const direction = KEY_DIRECTIONS[event.key];
  if (direction === undefined || event.altKey || event.ctrlKey || event.metaKey) {
    return;
  }
  event.preventDefault();
  if (direction) {
    change(Number(input.value) + direction * step);
  }
}

function placeMark(mark, position, halfWidth) {
  mark.style.left = `calc(${Math.min(1, position) * 100}% - ${halfWidth}px)`;
}

/** Level bar. `update(level, limiterMark, averageMark)` takes values from 0 to 1. */
export function meter(className) {
  const root = element('div', 'meter ' + (className || ''));
  const bar = element('i');
  const peak = element('b');
  const limiter = element('u');
  const average = element('s');
  limiter.hidden = average.hidden = true;
  root.append(bar, peak, limiter, average);
  let peakLevel = 0;
  let peakTime = 0;
  root.update = (rawLevel, limiterMark = null, averageMark = 0) => {
    const level = clamp(rawLevel || 0, 0, 1);
    bar.style.clipPath = `inset(0 ${100 - level * 100}% 0 0)`;
    const now = performance.now();
    if (level >= peakLevel || now - peakTime > PEAK_HOLD_MS) {
      peakLevel = level;
      peakTime = now;
    }
    placeMark(peak, peakLevel, 2);
    peak.style.opacity = peakLevel > 0.005 ? 1 : 0;
    limiter.hidden = limiterMark === null;
    if (limiterMark !== null) {
      placeMark(limiter, limiterMark, 2);
    }
    average.hidden = !(averageMark > 0);
    if (averageMark > 0) {
      placeMark(average, averageMark, 4);
    }
  };
  return root;
}

/** @param {string} target what it mutes, for screen readers */
export function updateMuteButton(node, { target, muted, pending = false, label = 'Mute' }) {
  if (node.getAttribute('aria-label') !== 'Mute ' + target) {
    node.setAttribute('aria-label', 'Mute ' + target);
  }
  node.classList.toggle('active', muted);
  let text = muted ? 'Stumm' : label;
  if (pending) {
    text = '…';
  }
  setText(node, text);
  node.setAttribute('aria-pressed', muted);
}
