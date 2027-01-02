// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Jobs at one amplifier: read, send, load and save presets, settings.

import { isLive } from './live.js';
import { muteAll, openChannels, setPower } from './power.js';
import { backups, copy, findAmpByIp, isCvr, log, rig } from './rig.js';
import { findRisks, LOUDER_ERROR } from './risks.js';
import { createPreset, readSettings, writeSettings } from './settings.js';

export const ONLY_IN_PROGRAM =
  'Das geht nur im Programm selbst. Hier auf der Webseite siehst du Beispieldaten.';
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

/** Content of a slot: what was saved there, or an example. */
function readSlot(amp, slot) {
  const name = slotsOf(amp)[slot - 1];
  return copy(amp.sim.slotPresets?.[slot] || createPreset(amp.typ, name));
}

function writeSlot(amp, slot, preset, name) {
  slotsOf(amp)[slot - 1] = name;
  amp.sim.slotPresets = { ...amp.sim.slotPresets, [slot]: { ...copy(preset), name } };
}

function loadSlot(amp, { platz: slot }) {
  amp.preset = slotsOf(amp)[slot - 1];
  writeSettings(amp, readSlot(amp, slot));
  muteAll(amp);
  log(`${amp.name}: Preset „${amp.preset}“ geladen`);
  return { preset: copy(readSettings(amp)), offen: openChannels(amp) };
}

function requireAgreement(amp, { preset, mute, ja: agreed = [] }) {
  const before = readSettings(amp);
  const opened = (mute === 'preset' ? preset : before).kanaele.map(
    (channel) => mute !== 'stumm' && channel.offen,
  );
  const risks = findRisks(before, preset, opened);
  if (risks.some((risk) => !agreed.includes(risk))) {
    throw Error(LOUDER_ERROR + risks.join('\n'));
  }
}

function sendPreset(amp, request) {
  requireAgreement(amp, request);
  const { preset, mute } = request;
  writeSettings(amp, preset, { withMutes: mute === 'preset' });
  if (mute === 'stumm') {
    muteAll(amp);
  }
  amp.preset = preset.name + FROM_COMPUTER;
  log(amp.name + ': Preset übertragen');
  return transferResult(amp);
}

/** The same names as in the program, as far as a visitor will try them. */
function requireSlotName(amp, name) {
  if (isCvr(amp) && !/^[ -~äöüÄÖÜß]{1,24}$/.test(name)) {
    throw Error('Name: 1 bis 24 Zeichen, ohne Emoji und Sonderzeichen, nicht „leer“');
  }
  if (!isCvr(amp) && !/^[ ->@-~]{1,16}$/.test(name)) {
    throw Error('Name: 1 bis 16 Zeichen, ohne Umlaute');
  }
}

function savePreset(amp, { preset, platz: slot, name }) {
  requireSlotName(amp, name);
  writeSettings(amp, preset);
  amp.preset = name;
  writeSlot(amp, slot, preset, name);
  muteAll(amp);
  return transferResult(amp, { platz: slot, name });
}

function backUp(amp) {
  const slots = slotsOf(amp).flatMap((name, i) => (name ? [i + 1] : []));
  const path = `Ampsicherungen/${amp.typ}_${amp.ip.replaceAll('.', '-')}.json`;
  backups[path] = {
    amp: amp.typ,
    ip: amp.ip,
    zeit: new Date().toLocaleString('de-DE'),
    plaetze: Object.fromEntries(slots.map((slot) => [slot, readSlot(amp, slot)])),
  };
  muteAll(amp);
  return { datei: path.split('/').pop(), anzahl: slots.length, fehler: [] };
}

function restore(amp, { pfad: path, plaetze: slots }) {
  for (const slot of slots) {
    const preset = backups[path].plaetze[slot];
    writeSlot(amp, slot, preset, preset.name);
  }
  muteAll(amp);
  return { gut: slots, fehler: [] };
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
  '/amp/sichern': backUp,
  '/amp/zurueck': restore,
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
    throw Error(ONLY_IN_PROGRAM);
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
