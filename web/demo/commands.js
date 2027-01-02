// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Commands of the overview and of the groups.

import { describeMute, describeValue, signedDecibels } from './changes.js';
import { ONLY_WITH_REAL_AMP } from './jobs.js';
import { endLive } from './live.js';
import { setPower } from './power.js';
import {
  compareWithNow,
  copy,
  createGroup,
  findAmp,
  flatEq,
  inputsOf,
  isCvr,
  log,
  reachableChannels,
  readState,
  recordUndoStep,
  restoreState,
  rig,
  undo,
} from './rig.js';

// ---------- Groups ----------

const VALID_GROUP_NAME = /^[^<>&"]{1,24}$/;

/** Balance only lowers one side: positive the tops, negative the subs. */
const groupOffset = ({ gain, balance }, isSub) =>
  gain + (isSub ? Math.min(0, balance) : -Math.max(0, balance));

function changeGroupLevel(group, change) {
  const changes = reachableChannels(group).map(({ amp, index }) => {
    const isSub = amp.sub[index];
    const key = 'gain/' + index;
    const offset = groupOffset({ ...group, ...change }, isSub) - groupOffset(group, isSub);
    return { amp, key, level: amp.ist[key] + offset };
  });
  for (const { amp, key, level } of changes) {
    amp.ist[key] = Math.min(0, level);
  }
  Object.assign(group, change);
}

/** As loud as possible if an amplifier cannot get so loud, so that the balance stays. */
function changeGroupGain(group, gain, name) {
  const channels = reachableChannels(group);
  const loudest = Math.max(...channels.map(({ amp, index }) => amp.ist['gain/' + index]));
  const highest = Math.max(group.gain, Math.floor((group.gain - loudest) * 10 + 0.5) / 10);
  const isLimited = gain > group.gain && gain > highest;
  changeGroupLevel(group, { gain: isLimited ? highest : gain });
  if (isLimited) {
    const isLoudest = ({ amp, index }) => amp.ist['gain/' + index] > -0.1;
    const names = [...new Set(channels.filter(isLoudest).map(({ amp }) => amp.name))];
    const limited = `${names.join(', ')} ${names.length > 1 ? 'sind' : 'ist'} am Anschlag`;
    throw Error(`Mehr geht nicht, ${name} steht auf ${signedDecibels(highest)}: ${limited}`);
  }
}

/** Who switches a channel after "all muted" decides about it, so "open again" skips it. */
function forgetOpened(id, key) {
  const remaining = (rig.mutedByAll || []).filter((entry) => entry !== `${id}|${key}`);
  rig.mutedByAll = remaining.length ? remaining : null;
}

function muteGroup(group, name, isMuted) {
  for (const { amp, index } of reachableChannels(group)) {
    amp.ist['mute/' + index] = isMuted ? 1 : 0;
    forgetOpened(amp.id, 'mute/' + index);
  }
  log(`${name}: ${isMuted ? 'stumm' : 'offen'}`);
}

/** Inputs of the CVRs, or channels of the IPDs, that a group changes with its EQ. */
const eqPlaces = (group) =>
  reachableChannels(group).flatMap(({ amp, index }) =>
    isCvr(amp) ? inputsOf(amp, index).map((input) => amp.id + input) : [`${amp.id}/${index}`],
  );

/** Groups sharing an input can only have the same EQ. Includes the group itself. */
function groupsWithSharedInputs(group) {
  const connected = [group];
  for (const current of connected) {
    const places = eqPlaces(current);
    for (const other of Object.values(rig.groups)) {
      const isShared = eqPlaces(other).some((place) => places.includes(place));
      if (isShared && !connected.includes(other)) {
        connected.push(other); // Visited later by the outer loop
      }
    }
  }
  return connected;
}

function changeGroupEq(group, request) {
  const { seite: side, kopie: copySide, ein: isOn, flach: makeFlat, band, hz, db, q } = request;
  group.seite = side || group.seite;
  if (copySide) {
    group[group.seite === 'A' ? 'B' : 'A'] = copy(group[group.seite]);
  }
  group.ein = isOn ?? group.ein;
  if (makeFlat) {
    group[group.seite] = flatEq();
  }
  if (band !== undefined) {
    const values = group[group.seite][band];
    Object.assign(values, { hz: hz ?? values.hz, db: db ?? values.db, q: q ?? values.q });
  }
  for (const other of groupsWithSharedInputs(group).slice(1)) {
    const { A, B, seite, ein } = copy(group);
    Object.assign(other, { A, B, seite, ein });
  }
}

function enableInputEq(group, name) {
  for (const { amp, index } of reachableChannels(group)) {
    for (const input of inputsOf(amp, index)) {
      amp.sim.bypassedInputs[input] = false;
    }
  }
  log(name + ': Eingangs-EQ eingeschaltet');
}

/** If all channels come from one group, its level and EQ go on, so nothing changes. */
function findCommonGroup(channels) {
  const sources = channels.map((key) =>
    Object.values(rig.groups).find((group) => group.kanaele.includes(key)),
  );
  return sources.every((group) => group === sources[0]) ? sources[0] : undefined;
}

/** Every channel keeps its level. */
function replaceGroups(channelsByName) {
  const groups = {};
  for (const [name, channels] of Object.entries(channelsByName)) {
    const source = rig.groups[name] || findCommonGroup(channels) || createGroup();
    groups[name] = { ...copy(source), kanaele: channels };
  }
  rig.groups = groups;
}

function renameGroup(oldName, newName) {
  if (!VALID_GROUP_NAME.test(newName)) {
    throw Error('Gruppenname ungültig');
  }
  if (newName in rig.groups) {
    throw Error('Diese Gruppe gibt es schon');
  }
  recordUndoStep(`Gruppe ${oldName} umbenannt`);
  const rename = ([name, group]) => [name === oldName ? newName : name, group];
  rig.groups = Object.fromEntries(Object.entries(rig.groups).map(rename));
  log(`Gruppe umbenannt: ${oldName} → ${newName}`);
}

// ---------- Amplifiers ----------

const channelName = (amp, key) => `${amp.name} Kanal ${Number(key.split('/')[1]) + 1}`;

function setValue({ amp: id, p: key, wert: value }) {
  const amp = findAmp(id);
  log(`${channelName(amp, key)}: ${describeValue(key, amp.ist[key], value)}`);
  amp.ist[key] = value;
  forgetOpened(id, key);
}

function removeAmp(id) {
  rig.amps = rig.amps.filter((amp) => amp.id !== id);
  for (const group of Object.values(rig.groups)) {
    group.kanaele = group.kanaele.filter((channel) => !channel.startsWith(id + '/'));
  }
}

function muteEverything() {
  const opened = rig.amps.flatMap((amp) =>
    amp.sub.map((_, i) => ({ amp, key: 'mute/' + i })).filter(({ key }) => !amp.ist[key]),
  );
  for (const { amp, key } of opened) {
    amp.ist[key] = 1;
  }
  // A second press must not forget what the first one muted
  if (opened.length || !rig.mutedByAll) {
    rig.mutedByAll = opened.map(({ amp, key }) => `${amp.id}|${key}`);
  }
  log('Alles stumm');
}

function openAgain() {
  for (const entry of rig.mutedByAll || []) {
    const [id, key] = entry.split('|');
    findAmp(id).ist[key] = 0;
  }
  rig.mutedByAll = null;
  log('Wieder an');
}

// ---------- Dispatch ----------

/** describe: what the undo button says, after the name of the group. */
const groupCommand = (undoKey, describe, action) => (request) => {
  const name = request.gruppe;
  const key = undoKey && `${undoKey} ${name} ${request.band}`;
  recordUndoStep(`Gruppe ${name} ${describe(request)}`, key);
  action(rig.groups[name], request, name);
};

const nothing = () => {};

const COMMANDS = {
  '/setzen': (request) => {
    const { amp, p: key, wert: value } = request;
    const action = key.startsWith('mute') ? describeMute(value) : 'Pegel';
    recordUndoStep(`${channelName(findAmp(amp), key)} ${action}`, amp + key);
    setValue(request);
  },
  '/gruppe/gain': groupCommand(
    'gain',
    () => 'Pegel',
    (group, { wert }, name) => changeGroupGain(group, wert, name),
  ),
  '/gruppe/balance': groupCommand(
    'balance',
    () => 'Top/Sub',
    (group, { wert }) => changeGroupLevel(group, { balance: wert }),
  ),
  '/gruppe/mute': groupCommand(
    '',
    ({ an }) => describeMute(an),
    (group, { an }, name) => muteGroup(group, name, an),
  ),
  '/gruppe/eq': groupCommand('eq', () => 'EQ', changeGroupEq),
  '/gruppe/eingang': groupCommand(
    '',
    () => 'Eingangs-EQ ein',
    (group, _, name) => enableInputEq(group, name),
  ),
  '/gruppe/name': ({ gruppe, neu }) => renameGroup(gruppe, neu),
  '/gruppen': ({ gruppen }) => {
    recordUndoStep('Kanäle auf Gruppen verteilt');
    replaceGroups(gruppen);
  },
  '/alles/stumm': ({ an: isMuted }) => {
    recordUndoStep(isMuted ? 'Alles stumm' : 'Wieder an nach „Alles stumm“');
    if (isMuted) {
      muteEverything();
    } else {
      openAgain();
    }
  },
  '/undo': undo,
  '/power': ({ amp, an }) => setPower(findAmp(amp), an),
  '/sperre': ({ an }) => {
    rig.isLocked = an;
  },
  '/stand/speichern': ({ name }) => {
    if (!name) {
      throw Error('Bitte einen Namen eingeben');
    }
    rig.savedStates[name] = readState();
  },
  '/anlage/weg': ({ amp }) => removeAmp(amp),
  '/anlage/suchen': nothing,
  '/nachsenden': nothing,
  '/abmelden': nothing,
  '/live/ende': endLive,
};

/** Loads only what the page has shown. Otherwise it gets the new list. */
export function loadState({ name, zeilen: shownLines }) {
  const lines = compareWithNow(rig.savedStates[name]);
  if (JSON.stringify(lines) !== JSON.stringify(shownLines)) {
    return { ok: false, zeilen: lines };
  }
  recordUndoStep(`Stand ${name} geladen`);
  restoreState(rig.savedStates[name]);
  return { ok: true };
}

export function runCommand(path, request) {
  if (!COMMANDS[path]) {
    throw Error(ONLY_WITH_REAL_AMP);
  }
  COMMANDS[path](request);
  return { ok: true };
}
