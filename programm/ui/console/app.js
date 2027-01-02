// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// State shared by all pages, and the connection to the program.

import { $, recall, remember } from '../shared/dom.js';
import { showOnTop } from '../shared/on-top.js';
import { askPatiently } from '../shared/requests.js';

// Set by the public demo page (web/), empty in the real program.
export const SITE = window.AMP_SITE || {};

export const isTouchDevice = matchMedia('(pointer:coarse)').matches;
export const phoneLayout = matchMedia('(max-width:820px)');

const DEFAULT_LOAD_OHMS = 8;
const JOB_POLL_MS = 250;
const SUCCESS_MESSAGE_MS = 3500;
const ERROR_MESSAGE_MS = 9000;
const COMMAND_TIMEOUT_MS = 2500;
const SLOW_COMMAND_TIMEOUT_MS = 60000;
/** These wait for the amplifiers or transfer files. */
const SLOW_COMMANDS = ['/ende', '/anlage/suchen', '/bib/einlesen'];

export const app = {
  /** Last answer of /stand. The German field names in it are the wire format. */
  state: null,
  // Touch devices always start locked, a pocket must not operate the amplifiers
  unlocked: !isTouchDevice && recall('frei') === '1',
  showWatts: recall('einheit') !== 'V',
  loads: readLoads(),
  terminated: false,
  /** Clock of the program minus clock of this device in ms, NaN in the demo. */
  clockOffset: NaN,
  /** Set by main.js. Redraws the visible page from `state`. */
  render: () => {},
  /** Set by access.js. Shows the password prompt if the program is locked. */
  checkAccess: () => {},
};

function readLoads() {
  try {
    return JSON.parse(recall('ohm') || '{}');
  } catch {
    return {}; // Damaged setting: fall back to the default load
  }
}

export const loadOf = (channelName) => app.loads[channelName || '?'] || DEFAULT_LOAD_OHMS;

export function setLoad(channelName, ohms) {
  app.loads[channelName] = Math.round(ohms * 100) / 100;
  remember('ohm', JSON.stringify(app.loads));
}

export function setUnlocked(unlocked) {
  app.unlocked = unlocked;
  remember('frei', unlocked ? 1 : 0);
  if (app.state) {
    app.render();
  }
}

export const groups = () => app.state.regie.gruppen;
export const findAmp = (id) => app.state.amps.find((amp) => amp.id === id);
export const ampName = (amp) => amp.name || amp.ip;
export const isCvr = (amp) => amp.typ === 'CVR';
export const channelKey = (amp, index) => amp.id + '/' + index;

let messageTimer;

export function showMessage(text, success = false, duration = 0) {
  clearTimeout(messageTimer);
  const box = $('#message');
  box.textContent = text;
  box.hidden = true;
  box.classList.toggle('success', success);
  if (text) {
    showOnTop(box);
    const fallback = success ? SUCCESS_MESSAGE_MS : ERROR_MESSAGE_MS;
    messageTimer = setTimeout(() => (box.hidden = true), duration || fallback);
  }
}

function commandHeaders() {
  const headers = { 'Content-Type': 'application/json', 'X-Amp': '1' };
  if (!isNaN(app.clockOffset)) {
    // The program refuses commands that arrive after we have reported them as failed
    headers['X-Amp-Zeit'] = Date.now() + app.clockOffset;
  }
  return headers;
}

function unansweredText(path, data) {
  const isMute = /\/(mute|stumm)$/.test(path) || String(data.p).startsWith('mute/');
  const command = isMute ? 'Mute ist' : 'Der Befehl ist';
  return `${command} vermutlich nicht angekommen: Das Programm antwortet nicht`;
}

/**
 * Sends a command. Shows the error and returns null if it failed. It is never repeated by itself:
 * the amplifiers could be in another state by then.
 */
export async function post(path, data = {}) {
  const abort = new AbortController();
  const isSlow = SLOW_COMMANDS.includes(path);
  const timeout = isSlow ? SLOW_COMMAND_TIMEOUT_MS : COMMAND_TIMEOUT_MS;
  const timer = setTimeout(() => abort.abort(), timeout);
  try {
    const response = await fetch(path, {
      method: 'POST',
      headers: commandHeaders(),
      body: JSON.stringify(data),
      signal: abort.signal,
    });
    const answer = await response.json();
    if (response.status === 401) {
      app.checkAccess();
    }
    if (answer.fehler) {
      showMessage(answer.fehler);
      return null;
    }
    return answer;
  } catch {
    showMessage(unansweredText(path, data));
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** Starts a job that takes several seconds and waits for its result. */
export async function runJob(path, data) {
  const started = await post(path, data);
  if (!started) {
    return null;
  }
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS));
    const job = await askPatiently('/auftrag').catch(() => null);
    if (!job) {
      showMessage('Das Programm antwortet nicht. Der Auftrag läuft vielleicht noch.');
      return null;
    }
    if (job.nr !== started.nr) {
      return null;
    }
    if (job.fertig) {
      if (job.fehler) {
        showMessage(job.fehler);
        return null;
      }
      return job.ergebnis;
    }
    showMessage(job.text + ' …', true);
  }
}
