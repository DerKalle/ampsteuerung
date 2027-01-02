// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Building blocks of the setup page: elements, messages and dialogs.

import { $ } from '../shared/dom.js';
import { setAttributes } from './update.js';

const SUCCESS_MESSAGE_MS = 4500;
const ERROR_MESSAGE_MS = 12000;

export const CHANNEL_COLORS = ['#4aa3ff', '#ff9f45', '#5fd38d', '#d58bff'];

/** Creates an element with attributes, properties and handlers. Skips children that are null. */
export function build(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  setAttributes(node, attributes);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

export const note = (...content) => build('p', { class: 'small' }, ...content);
export const warning = (...content) => build('div', { class: 'warning' }, ...content);
export const labelled = (text, ...content) => build('label', { class: 'field' }, text, ...content);
export const fieldGrid = (...fields) => build('div', { class: 'fields' }, ...fields);

export const bulletList = (lines) =>
  build('ul', { class: 'change-list' }, ...lines.map((line) => build('li', {}, line)));

/** Options of a select. `choices`: [value, text] pairs. */
export const options = (choices, selected) =>
  choices.map(([value, text]) =>
    build('option', { value, selected: String(value) === String(selected) }, text),
  );

// ---------- Messages ----------

let messageTimer;

/** An open dialog covers everything except what was put on top after it. */
function raiseAboveDialog(box) {
  if (!box.showPopover) {
    return; // Older browsers show it below the dialog
  }
  if (box.matches(':popover-open')) {
    box.hidePopover();
  }
  if (!box.hidden) {
    box.showPopover();
  }
}

export function showMessage(text, success = false) {
  clearTimeout(messageTimer);
  const box = $('#message');
  box.textContent = text;
  box.hidden = !text;
  raiseAboveDialog(box);
  box.classList.toggle('failed', !success);
  if (text) {
    const duration = success ? SUCCESS_MESSAGE_MS : ERROR_MESSAGE_MS;
    messageTimer = setTimeout(() => (box.hidden = true), duration);
  }
}

/** Reports what was done. Messages with remarks stay longer, like errors. */
export function showResult(text, remarks) {
  showMessage([text, ...new Set(remarks)].join('. '), !remarks.length);
}

/** Wraps an event handler: errors are shown to the user. */
export const guarded =
  (action) =>
  async (...args) => {
    try {
      return await action(...args);
    } catch (error) {
      showMessage(error.message);
      return undefined;
    }
  };

// ---------- Dialogs ----------

export const closeDialog = () => $('#dialog').close();

/**
 * Opens the dialog or replaces its content.
 * Arrays in `content` are buttons: [label, action, attributes]. The last one is the main button.
 */
export function showDialog(title, ...content) {
  const dialog = $('#dialog');
  const actions = content.filter(Array.isArray);
  const buttons = actions.map(([label, action, attributes], i) => {
    const className = i === actions.length - 1 ? 'primary' : '';
    return build('button', { class: className, onclick: guarded(action), ...attributes }, label);
  });
  dialog.replaceChildren(
    build('h2', { style: 'font-size:18px;margin-bottom:10px' }, title),
    ...content.filter((item) => item && !Array.isArray(item)),
    build(
      'div',
      { class: 'row', style: 'margin-top:14px;justify-content:flex-end' },
      build('button', { onclick: closeDialog }, 'Schließen'),
      ...buttons,
    ),
  );
  if (!dialog.open) {
    dialog.showModal();
  }
}

export const mainDialogButton = () => [...$('#dialog').querySelectorAll('button.primary')].pop();

/**
 * Asks for a second press on the main button instead of opening a second dialog.
 * Returns true once the button was pressed while showing `label`.
 */
export function confirmedByButton(label) {
  const button = mainDialogButton();
  if (!button || button.dataset.confirmed === label) {
    return true;
  }
  button.dataset.confirmed = label;
  button.textContent = label;
  return false;
}

function ignoreEscape(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
  }
}

/** Keeps the dialog open and all its controls disabled while `task` runs. */
export async function withLockedDialog(task) {
  // The attribute is for the back button of phones, older browsers only know the key
  $('#dialog').setAttribute('closedby', 'none');
  document.addEventListener('keydown', ignoreEscape);
  const controls = [...$('#dialog').querySelectorAll('button, select, input')];
  const enabled = controls.filter((control) => !control.disabled);
  for (const control of enabled) {
    control.disabled = true;
  }
  try {
    return await task();
  } finally {
    $('#dialog').removeAttribute('closedby');
    document.removeEventListener('keydown', ignoreEscape);
    for (const control of enabled) {
      control.disabled = false;
    }
  }
}

/** Progress of a job. Pass `update` to runJob. */
export function progressBar() {
  const bar = build('progress', { max: 1, value: 0 });
  const text = build('div', { class: 'small' });
  const node = build('div', { hidden: true, style: 'margin-top:12px' }, text, bar);
  return {
    node,
    hide: () => (node.hidden = true),
    update(job) {
      node.hidden = false;
      bar.value = job.anteil || 0;
      text.textContent = job.text || '';
    },
  };
}
