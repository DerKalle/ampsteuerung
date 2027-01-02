// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Notices when the program does not answer. Then everything on the page is old and must look old.

import { app } from './app.js';
import { $, element, setText } from '../shared/dom.js';
import { showOnTop } from '../shared/on-top.js';

const SILENCE_BEFORE_WARNING_MS = 3000;
const CHECK_INTERVAL_MS = 250;
/** A page in the background hardly polls. Coming back must not flash the warning. */
const TIME_TO_CATCH_UP_MS = 1000;

let lastAnswer = Date.now();
let visibleSince = Date.now();
let isLost = false;
/** Open dialog when the warning was raised. One that opens later would cover it. */
let dialogBelow = null;

export function noteAnswer() {
  lastAnswer = Date.now();
  if (isLost) {
    isLost = false;
    document.body.classList.remove('disconnected');
    $('#connection-lost').hidden = true;
  }
}

function showStatus() {
  const node = $('#status');
  const text = 'Das Programm antwortet nicht';
  node.replaceChildren(element('span', 'dot error'), element('span', '', text));
  node.dataset.signature = ''; // The next answer draws it again
  node.classList.add('danger');
}

function warningText() {
  const safety = 'Die Endstufen spielen weiter.';
  if (!app.state) {
    return safety;
  }
  const time = new Date(lastAnswer).toLocaleTimeString('de-DE');
  return `Die Anzeige ist alt (Stand ${time}). ${safety}`;
}

function checkConnection() {
  const now = Date.now();
  const isCatchingUp = document.hidden || now - visibleSince < TIME_TO_CATCH_UP_MS;
  if (app.terminated || isCatchingUp || now - lastAnswer < SILENCE_BEFORE_WARNING_MS) {
    return;
  }
  const dialog = $('dialog[open]');
  if (isLost && dialog === dialogBelow) {
    return;
  }
  isLost = true;
  dialogBelow = dialog;
  document.body.classList.add('disconnected');
  showStatus();
  setText($('#connection-lost-text'), warningText());
  showOnTop($('#connection-lost'));
}

document.addEventListener('visibilitychange', () => (visibleSince = Date.now()));
setInterval(checkConnection, CHECK_INTERVAL_MS);
