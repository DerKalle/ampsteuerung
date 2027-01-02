// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The example rig: six amplifiers and four groups. Field names follow the answer of /stand.

import { describeChanges, describeRisks } from './changes.js';

const MAX_LOG_ENTRIES = 30;
const MAX_UNDO_STEPS = 60;
/** Changes of the same value within this time are undone together. */
const SAME_CHANGE_MS = 1500;

const AMPS = [
  {
    typ: 'CVR',
    ip: '10.10.0.21',
    name: 'Main links',
    channels: ['Top 12 L', 'Sub 18 L', 'Top 12 L', 'Sub 18 L'],
    preset: 'Top12 + Sub18',
  },
  {
    typ: 'CVR',
    ip: '10.10.0.22',
    name: 'Main rechts',
    channels: ['Top 12 R', 'Sub 18 R', 'Top 12 R', 'Sub 18 R'],
    preset: 'Top12 + Sub18',
  },
  {
    typ: 'CVR',
    ip: '10.10.0.23',
    name: 'Seite und Bar',
    channels: ['Side L', 'Side R', 'Bar L', 'Bar R'],
    preset: 'Top 8 Fullrange',
  },
  { typ: 'IPD', ip: '10.10.0.31', name: 'Delay', channels: ['', ''], preset: 'Delay 8' },
  { typ: 'IPD', ip: '10.10.0.32', name: 'Monitor 1+2', channels: ['', ''], preset: 'Monitor 12' },
  { typ: 'IPD', ip: '10.10.0.33', name: 'Monitor 3+4', channels: ['', ''], preset: 'Monitor 12' },
];
/** Shows what a missing amplifier looks like. */
const MISSING_AMP = '10.10.0.33';

/** Inputs of each output of the CVRs, by address. The IPD channels have their own input. */
const ROUTING = {
  '10.10.0.21': [[0], [0, 1], [0], [0, 1]],
  '10.10.0.22': [[1], [0, 1], [1], [0, 1]],
  '10.10.0.23': [[0], [1], [0], [1]],
};

/** Backups of whole amplifiers, by their path in the library. */
export const backups = {};

export const copy = (value) => JSON.parse(JSON.stringify(value));
export const isCvr = (amp) => amp.typ === 'CVR';

function createReadings(isSub, { typ, ip, channels }) {
  const routing = ROUTING[ip] || isSub.map((_, i) => [i]);
  return {
    kanalname: typ === 'CVR' ? channels : undefined,
    limit: isSub.map((sub) => (sub ? 49 : 35)),
    peak: isSub.map((sub) => (sub ? 139 : 98)),
    rms_ms: isSub.map(() => 2000),
    amp_gain: isSub.map(() => 37),
    weg: isSub.map((sub, i) => ({ q: routing[i].map((input) => [input, 37, 0]), sub })),
    clip: ['ok', 'ok', 'ok', 'ok'],
    strom: [],
    schutz: false,
  };
}

function createValues(isSub, typ) {
  const values = {};
  isSub.forEach((_, i) => {
    values['gain/' + i] = typ === 'CVR' ? -3 : -6;
    values['mute/' + i] = 0;
  });
  return values;
}

function createAmp(description) {
  const { typ, ip, name, channels, preset } = description;
  const isSub = channels.map((channel) => channel.startsWith('Sub'));
  return {
    ip,
    typ,
    name,
    preset,
    kanaele: channels.length,
    id: typ + ' ' + ip,
    sub: isSub,
    leih: false,
    ist: createValues(isSub, typ),
    warten: {},
    standby: false,
    dicht: true,
    eq_fremd: false,
    fremd: '',
    vorb: null,
    oeffnet: [],
    fehler: '',
    hinweis: [],
    eq_aus: '',
    wieder_offen: [],
    eq_neu: false,
    offen_s: 0,
    rate: typ === 'CVR' ? 43 : 36,
    ms: typ === 'CVR' ? 24 : 310,
    mess: createReadings(isSub, description),
    /** State of the simulation. Not part of the answers. */
    sim: {
      isMissing: ip === MISSING_AMP,
      isPanelLocked: false,
      /** Mean square of the output voltage per channel. */
      heat: null,
      history: [],
      /** Settings of the loaded preset, created when needed. */
      settings: null,
      slots: null,
      mutesBeforeStandby: [],
      bypassedInputs: channels.map(() => false),
    },
  };
}

export const flatEq = () => [100, 400, 1600, 6400].map((hz) => ({ hz, db: 0, q: 1.4 }));

export const createGroup = (channels = []) => ({
  kanaele: channels,
  seite: 'A',
  A: flatEq(),
  B: flatEq(),
  ein: true,
  gain: 0,
  balance: 0,
  basis: {},
});

function createGroups(amps) {
  const groupOf = (...indices) =>
    createGroup(indices.flatMap((i) => amps[i].sub.map((_, k) => `${amps[i].id}/${k}`)));
  const groups = {
    Main: groupOf(0, 1),
    Seite: groupOf(2),
    Delay: groupOf(3),
    Monitore: groupOf(4, 5),
  };
  groups.Main.A[1] = { hz: 315, db: -3, q: 1.4 };
  groups.Main.B = copy(groups.Main.A);
  return groups;
}

const amps = AMPS.map(createAmp);
// Shows the hint about an input EQ that has settings but is bypassed
amps[2].sim.bypassedInputs = [true, true, false, false];

export const rig = {
  amps,
  groups: createGroups(amps),
  /** Outputs muted by "Alles stumm", null if it is not active. Entries: 'amp id|mute/0'. */
  mutedByAll: null,
  isLocked: false,
  log: [],
  /** Remembered states by name. */
  savedStates: {},
};

export function log(text) {
  rig.log.push([new Date().toLocaleTimeString('de-DE'), text]);
  rig.log.splice(0, rig.log.length - MAX_LOG_ENTRIES);
}
log('Beispielanlage gestartet');

export const findAmp = (id) => rig.amps.find((amp) => amp.id === id);
export const findAmpByIp = (ip) => rig.amps.find((amp) => amp.ip === ip);

/** Channels of a group that can be controlled: { amp, index }. */
export function reachableChannels(group) {
  return group.kanaele
    .map((key) => {
      const [, id, index] = key.match(/^(.*)\/(\d+)$/);
      return { amp: findAmp(id), index: Number(index) };
    })
    .filter(({ amp }) => amp && !amp.sim.isMissing);
}

/** Inputs feeding an output. */
export const inputsOf = (amp, index) =>
  isCvr(amp) ? amp.mess.weg[index].q.map(([input]) => input) : [index];

// ---------- States and undo ----------

/** { number, text, state } */
const undoSteps = [];
let lastChange = { key: '', time: 0, number: 0 };

export const undoCount = () => undoSteps.length;

export const readState = () =>
  JSON.stringify({
    groups: rig.groups,
    mutedByAll: rig.mutedByAll,
    values: rig.amps.map((amp) => amp.ist),
    bypassed: rig.amps.map((amp) => amp.sim.bypassedInputs),
  });

export function restoreState(state) {
  const { groups, mutedByAll, values, bypassed } = JSON.parse(state);
  Object.assign(rig, { groups, mutedByAll });
  rig.amps.forEach((amp, i) => {
    amp.ist = values[i];
    amp.sim.bypassedInputs = bypassed[i];
  });
}

/** German lines: what would change with this state. */
export const compareWithNow = (state) =>
  describeChanges(rig.amps, JSON.parse(readState()), JSON.parse(state));

/** Call before a change. Without a key every call is a step of its own. */
export function recordUndoStep(text, key = '') {
  const time = performance.now();
  let { number } = lastChange;
  if (!key || key !== lastChange.key || time - lastChange.time > SAME_CHANGE_MS) {
    number += 1;
    undoSteps.push({ number, text, state: readState() });
    undoSteps.splice(0, undoSteps.length - MAX_UNDO_STEPS);
  }
  undoSteps.at(-1).text = text;
  lastChange = { key, time, number };
}

/** What the undo button would take back now, null if there is nothing. */
export function describeUndo() {
  const step = undoSteps.at(-1);
  if (!step) {
    return null;
  }
  const risks = describeRisks(rig.amps, JSON.parse(readState()), JSON.parse(step.state));
  return { nr: step.number, text: step.text, fragen: risks };
}

/** Throws if there is nothing to undo, or if it is not what the page has shown. */
export function undo({ nr: number, gefragt: agreed = [] }) {
  const newest = describeUndo();
  if (!newest) {
    throw Error('nichts zum Zurücknehmen');
  }
  if (newest.nr !== number || newest.fragen.some((line) => !agreed.includes(line))) {
    throw Error(
      `Inzwischen hat sich etwas geändert, zuletzt: ${newest.text}. ` +
        'Bitte noch einmal auf „Rückgängig“ drücken',
    );
  }
  restoreState(undoSteps.pop().state);
  lastChange.key = '';
  log('Zurückgenommen: ' + newest.text);
}
