// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Known amplifiers. They come from the overview; searching is only needed for new ones.

import { $ } from '../shared/dom.js';
import { get, runJob } from './server.js';
import { guarded } from './ui.js';

const POLL_MS = 2000;
/** Amplifiers that were silent for longer are not offered. */
const MAX_AGE_MS = 5000;

export const amps = {
  /** { amp: 'CVR' or 'IPD', ip, name } */
  list: [],
  errors: [],
  /** Address of the amplifier used last. */
  target: null,
  /** Set by amp-list.js. */
  onChange: () => {},
};

export const ampTitle = (amp) => amp.name || `${amp.amp} ${amp.ip}`;
export const ampAddress = ({ amp, ip }) => ({ amp, ip });
export const ampChoices = (list) =>
  list.map((amp) => [amp.ip, `${amp.amp} ${amp.ip} ${amp.name || ''}`]);

export function selectAmp(ip) {
  amps.target = ip;
  amps.onChange();
}

export function addAmp(amp) {
  if (!amps.list.some((known) => known.ip === amp.ip)) {
    amps.list = [...amps.list, amp];
  }
}

async function readOverview() {
  const state = await get('/stand');
  if (!state.amps) {
    return;
  }
  const isPresent = (amp) => (amp.alter_ms !== null && amp.alter_ms < MAX_AGE_MS) || amp.leih;
  const list = state.amps
    .filter(isPresent)
    .map((amp) => ({ amp: amp.typ, ip: amp.ip, name: amp.name }));
  if (JSON.stringify(list) !== JSON.stringify(amps.list)) {
    amps.list = list;
    amps.onChange();
  }
}

export function followOverview() {
  setInterval(() => {
    if (!document.hidden && $('#access-prompt').hidden) {
      readOverview().catch(() => {
        // The next poll tries again. Actions of the user report a lost connection.
      });
    }
  }, POLL_MS);
}

$('#find-amps').onclick = guarded(async () => {
  const button = $('#find-amps');
  button.disabled = true;
  $('#amps').textContent = 'Suche läuft …';
  try {
    const { amps: found } = await runJob('/amps', {});
    amps.list = found.filter((amp) => amp.ip);
    amps.errors = found.filter((amp) => amp.fehler).map((amp) => amp.fehler);
    amps.onChange();
    if (!amps.list.length) {
      $('#amps').append(
        'Keine Endstufe gefunden. Gleiches Netz? Andere Amp-Programme geschlossen?',
      );
    }
  } finally {
    button.disabled = false;
  }
});
