// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Commands of the overview and of the groups.

import { ONLY_WITH_REAL_AMP } from './jobs.js';
import { endLive } from './live.js';
import { setPower } from './power.js';
import {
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
  const tooLoud = changes.find(({ level }) => level > 0);
  if (tooLoud) {
    throw Error(`Mehr geht nicht: ${tooLoud.amp.name} steht dann über 0 dB`);
  }
  for (const { amp, key, level } of changes) {
    amp.ist[key] = level;
  }
  Object.assign(group, change);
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

function replaceGroups(channelsByName) {
  const groups = {};
  for (const [name, channels] of Object.entries(channelsByName)) {
    groups[name] = { ...copy(rig.groups[name] || createGroup()), kanaele: channels };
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
  recordUndoStep();
  const rename = ([name, group]) => [name === oldName ? newName : name, group];
  rig.groups = Object.fromEntries(Object.entries(rig.groups).map(rename));
  log(`Gruppe umbenannt: ${oldName} → ${newName}`);
}

// ---------- Amplifiers ----------

function setValue({ amp: id, p: key, wert: value }) {
  const amp = findAmp(id);
  amp.ist[key] = value;
  forgetOpened(id, key);
  const [kind, index] = key.split('/');
  log(`${amp.name} ${kind === 'mute' ? 'Mute' : 'Pegel'} ${Number(index) + 1} = ${value}`);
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

const groupCommand = (undoKey, action) => (request) => {
  const name = request.gruppe;
  recordUndoStep(undoKey && `${undoKey} ${name} ${request.band}`);
  action(rig.groups[name], request, name);
};

const nothing = () => {};

const COMMANDS = {
  '/setzen': (request) => {
    recordUndoStep(request.amp + request.p);
    setValue(request);
  },
  '/gruppe/gain': groupCommand('gain', (group, { wert }) =>
    changeGroupLevel(group, { gain: wert }),
  ),
  '/gruppe/balance': groupCommand('balance', (group, { wert }) =>
    changeGroupLevel(group, { balance: wert }),
  ),
  '/gruppe/mute': groupCommand('', (group, { an }, name) => muteGroup(group, name, an)),
  '/gruppe/eq': groupCommand('eq', changeGroupEq),
  '/gruppe/eingang': groupCommand('', (group, _, name) => enableInputEq(group, name)),
  '/gruppe/name': ({ gruppe, neu }) => renameGroup(gruppe, neu),
  '/gruppen': ({ gruppen }) => {
    recordUndoStep();
    replaceGroups(gruppen);
  },
  '/alles/stumm': ({ an: isMuted }) => {
    recordUndoStep();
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
  '/stand/laden': ({ name }) => {
    recordUndoStep();
    restoreState(rig.savedStates[name]);
  },
  '/anlage/weg': ({ amp }) => removeAmp(amp),
  '/anlage/suchen': nothing,
  '/nachsenden': nothing,
  '/abmelden': nothing,
  '/live/ende': endLive,
};

export function runCommand(path, request) {
  if (!COMMANDS[path]) {
    throw Error(ONLY_WITH_REAL_AMP);
  }
  COMMANDS[path](request);
  return { ok: true };
}
