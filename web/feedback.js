// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Feedback form of the public demo page. web/build.py adds it to the bundle of the console.

import { SITE } from '../programm/ui/console/app.js';
import { $, element, recall, remember } from '../programm/ui/console/dom.js';
import { currentPage } from '../programm/ui/console/main.js';

const STORAGE_KEY = 'amp-feedback-1';
const PAGE_NAMES = {
  uebersicht: 'Übersicht',
  amp: 'Einzelner Amp',
  gruppen: 'Gruppen',
  setup: 'Setup',
  programm: 'Programm',
};

// The short field names (n: name, d: draft, l: list, a: kind, w: priority, t: text, v: page,
// e: version) are stored in browsers and expected by feedback.php.
const stored = loadStored();

function loadStored() {
  try {
    const data = JSON.parse(recall(STORAGE_KEY));
    if (Array.isArray(data?.l)) {
      return { ...data, l: data.l.filter((entry) => entry.e === SITE.version) };
    }
  } catch {
    // Damaged entry: start with an empty form
  }
  return { n: '', d: '', l: [] };
}

const save = () => remember(STORAGE_KEY, JSON.stringify(stored));

function drawSentFeedback() {
  const entries = stored.l.flatMap((entry) => [
    element('div', 'small', `${entry.a}, ${entry.w}, ${entry.v}`),
    element('p', '', entry.t),
  ]);
  const title = entries.length ? [element('h2', '', 'Schon geschickt')] : [];
  $('#feedback-sent').replaceChildren(...title, ...entries);
}

$('#feedback-open').onclick = () => {
  $('#feedback-name').value = stored.n;
  $('#feedback-text').value = stored.d;
  $('#feedback-page').textContent = PAGE_NAMES[currentPage()];
  $('#feedback-status').textContent = '';
  drawSentFeedback();
  $('#feedback-dialog').showModal();
  $('#feedback-text').focus();
};

$('#feedback-close').onclick = () => $('#feedback-dialog').close();

$('#feedback-name').oninput = (event) => {
  stored.n = event.target.value.trim();
  save();
};

$('#feedback-text').oninput = (event) => {
  stored.d = event.target.value;
  save();
};

async function send(entry) {
  const response = await fetch('feedback.php', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // `website` is a hidden field: only spam bots fill it in
    body: JSON.stringify({ ...entry, n: stored.n, website: $('#feedback-website').value }),
  });
  return response.ok && (await response.text()).trim() === 'ok';
}

$('#feedback-form').onsubmit = async (event) => {
  event.preventDefault();
  const text = $('#feedback-text').value.trim();
  if (!text) {
    $('#feedback-text').focus();
    return;
  }
  const entry = {
    a: $('#feedback-kind').value,
    w: $('#feedback-priority').value,
    t: text,
    v: PAGE_NAMES[currentPage()],
    e: SITE.version,
  };
  $('#feedback-send').disabled = true;
  $('#feedback-status').textContent = 'Wird geschickt';
  const sent = await send(entry).catch(() => false);
  if (sent) {
    stored.l.unshift(entry);
    stored.d = $('#feedback-text').value = '';
    save();
    drawSentFeedback();
  }
  $('#feedback-status').textContent = sent
    ? 'Danke, ist angekommen.'
    : 'Hat nicht geklappt. Dein Text bleibt stehen, versuch es gleich noch mal.';
  $('#feedback-send').disabled = false;
};
