// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Jobs at one amplifier: read, send, load and save presets, settings.

import { isLive } from './live.js';
import { muteAll, openChannels, setPower } from './power.js';
import { copy, findAmpByIp, isCvr, log, rig } from './rig.js';
import { createPreset, readSettings, writeSettings } from './settings.js';

export const ONLY_WITH_REAL_AMP =
  'Das geht nur mit einer echten Endstufe. Hier auf der Webseite siehst du Beispieldaten.';
const LIVE_IS_ACTIVE = 'Diese Endstufe ist gerade live im Setup. Bitte erst Live beenden.';

const SLOT_COUNT = { CVR: 40, IPD: 100 };
const SLOT_NAMES = {
  CVR: ['Top12 + Sub18', 'Top 8 Fullrange', 'Monitor 12', 'Top12 + Sub18 laut'],
  IPD: ['Delay 8', 'Monitor 12', 'Top 12'],
};
/** Marks a preset that is only in the working memory of the amplifier. */
const FROM_COMPUTER = ' (vom PC)';

let job = { nr: 0, fertig: true };

export const currentJob = () => job;

function slotsOf(amp) {
  amp.sim.slots ||= Array.from(
    { length: SLOT_COUNT[amp.typ] },
    (_, i) => SLOT_NAMES[amp.typ][i] || '',
  );
  return amp.sim.slots;
}

const transferResult = (amp, extra = {}) => ({
  geprueft: isCvr(amp) ? 412 : 198,
  geschrieben: 37,
  offen: amp.sub.map((_, i) => !amp.ist['mute/' + i]),
  sicherung: '',
  warnungen: [],
  ...extra,
});

function loadSlot(amp, { platz: slot }) {
  amp.preset = slotsOf(amp)[slot - 1];
  writeSettings(amp, createPreset(amp.typ, amp.preset));
  muteAll(amp);
  log(`${amp.name}: Preset „${amp.preset}“ geladen`);
  return { preset: copy(readSettings(amp)), offen: openChannels(amp) };
}

function sendPreset(amp, { preset, mute }) {
  writeSettings(amp, preset, { withMutes: mute === 'preset' });
  if (mute === 'stumm') {
    muteAll(amp);
  }
  amp.preset = preset.name + FROM_COMPUTER;
  log(amp.name + ': Preset übertragen');
  return transferResult(amp);
}

function savePreset(amp, { preset, platz: slot, name }) {
  writeSettings(amp, preset);
  amp.preset = name;
  slotsOf(amp)[slot - 1] = name;
  muteAll(amp);
  return transferResult(amp, { platz: slot, name });
}

function changeDevice(amp, { name, sperre: isLocked }) {
  amp.name = name ?? amp.name;
  amp.sim.isPanelLocked = isLocked ?? amp.sim.isPanelLocked;
  const panelLock = isCvr(amp) ? amp.sim.isPanelLocked : null;
  return { name: amp.name, sperre: panelLock, an: !amp.standby };
}

function changePower(amp, { an: isOn }) {
  if (isOn !== undefined) {
    setPower(amp, isOn);
  }
  return { an: !amp.standby, auf: isOn ? openChannels(amp) : [] };
}

const AMP_JOBS = {
  '/amp/lesen': (amp) => ({
    preset: { ...copy(readSettings(amp)), name: amp.preset.replace(FROM_COMPUTER, '') },
  }),
  '/amp/namen': (amp) => ({ namen: slotsOf(amp) }),
  '/amp/platz': loadSlot,
  '/amp/senden': sendPreset,
  '/amp/speichern': savePreset,
  '/amp/geraet': changeDevice,
  '/amp/strom': changePower,
};

function searchAmps() {
  const found = rig.amps.filter((amp) => !amp.sim.isMissing);
  return { amps: found.map(({ typ, ip, name }) => ({ amp: typ, ip, name })) };
}

function runJob(path, request) {
  if (path === '/amps') {
    return searchAmps();
  }
  if (isLive(request.ip)) {
    throw Error(LIVE_IS_ACTIVE);
  }
  const amp = findAmpByIp(request.ip);
  if (!amp || amp.sim.isMissing || !AMP_JOBS[path]) {
    throw Error(ONLY_WITH_REAL_AMP);
  }
  return AMP_JOBS[path](amp, request);
}

export const isJob = (path) => path === '/amps' || path.startsWith('/amp/');

/** The page asks for the result with /auftrag. */
export function startJob(path, request) {
  job = { nr: job.nr + 1, fertig: true, text: 'Beispiel', anteil: 1 };
  try {
    job.ergebnis = runJob(path, request);
  } catch (error) {
    job.fehler = error.message;
  }
  return { nr: job.nr };
}
