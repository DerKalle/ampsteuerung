// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Presets of the example amplifiers, kept in step with volumes, mutes and group EQ.

import { copy, inputsOf, isCvr, reachableChannels, rig } from './rig.js';

/** Filled in by build.py: empty presets by amplifier type. */
export const TEMPLATES = __PRESET_TEMPLATES__;

/** The group EQ uses the last bands of the input EQ. */
const GROUP_BANDS = 4;
const SUB_MAX_LOW_PASS_HZ = 400;

const TOP = {
  name: 'Top 12',
  highPass: 95,
  eq: [
    { hz: 210, db: -3, q: 1.4 },
    { hz: 1250, db: -2.5, q: 2 },
    { hz: 3400, db: 2, q: 1.2 },
  ],
};
const SUB = {
  name: 'Sub 18',
  highPass: 32,
  lowPass: 95,
  eq: [
    { hz: 42, db: 3, q: 1.8 },
    { hz: 74, db: -2, q: 2.5 },
  ],
};
/** Not from a group and bypassed: the program points it out. */
const BYPASSED_EQ = { an: true, typ: 'Glocke', hz: 160, db: -4, q: 1.2 };

/** Input EQ bands that were written by a group. */
const groupBands = new WeakSet();

function applyBox(channel, { name, highPass, lowPass, eq }) {
  channel.name = name;
  Object.assign(channel.hp, { an: true, hz: highPass });
  if (lowPass) {
    Object.assign(channel.lp, { an: true, hz: lowPass });
  }
  eq.forEach((band, i) => Object.assign(channel.eq[i], { an: true, ...band }));
}

/** Preset with tops, on the CVR alternating with subs. */
export function createPreset(typ, name) {
  const preset = copy(TEMPLATES[typ]);
  preset.name = name;
  preset.kanaele.forEach((channel, i) => {
    channel.ein.aus = false;
    applyBox(channel, typ === 'CVR' && i % 2 ? SUB : TOP);
  });
  return preset;
}

function createSettings(amp) {
  const settings = createPreset(amp.typ, amp.preset);
  if (isCvr(amp)) {
    settings.kanaele.forEach((channel, i) => {
      const inputs = inputsOf(amp, i);
      channel.mix.forEach((source, input) => {
        Object.assign(source, { an: inputs.includes(input), db: 0 });
      });
    });
  }
  if (amp.sim.bypassedInputs.some(Boolean)) {
    Object.assign(settings.kanaele[0].ein.eq[0], BYPASSED_EQ);
  }
  return settings;
}

// ---------- Group EQ ----------

const groupOfInput = (amp, input) =>
  Object.values(rig.groups).find((group) =>
    reachableChannels(group).some(
      (channel) => channel.amp === amp && inputsOf(amp, channel.index).includes(input),
    ),
  );

const lastBands = (channel) => channel.ein.eq.slice(-GROUP_BANDS);

function writeGroupEq(amp) {
  amp.sim.settings.kanaele.forEach((channel, input) => {
    const group = groupOfInput(amp, input);
    const bands = lastBands(channel);
    if (!group) {
      bands.filter((band) => groupBands.has(band)).forEach((band) => (band.db = 0));
      return;
    }
    group[group.seite].forEach(({ hz, db, q }, i) => {
      if (db || groupBands.has(bands[i])) {
        Object.assign(bands[i], { an: true, typ: 'Glocke', hz, db: group.ein ? db : 0, q });
        groupBands.add(bands[i]);
      }
    });
  });
}

/** Changes made in the setup arrive in the group. */
function readGroupEq(amp, newSettings) {
  amp.sim.settings.kanaele.forEach((channel, input) => {
    const group = groupOfInput(amp, input);
    if (!group?.ein) {
      return;
    }
    const before = lastBands(channel);
    const after = lastBands(newSettings.kanaele[input]);
    group[group.seite].forEach((band, i) => {
      if (JSON.stringify(before[i]) !== JSON.stringify(after[i])) {
        const { an: isOn, hz, db, q } = after[i];
        Object.assign(band, { hz: Math.round(hz), db: isOn ? db : 0, q });
      }
    });
  });
}

// ---------- Access ----------

const volumeField = (amp) => (isCvr(amp) ? 'volume' : 'gain');

/** Everything that is set in the amplifier now. */
export function readSettings(amp) {
  amp.sim.settings ||= createSettings(amp);
  amp.sim.settings.kanaele.forEach((channel, i) => {
    channel.offen = !amp.ist['mute/' + i];
    channel[volumeField(amp)] = amp.ist['gain/' + i];
    channel.ein.aus = amp.sim.bypassedInputs[i];
  });
  writeGroupEq(amp);
  return amp.sim.settings;
}

function describeOutput(channel) {
  const inputs = channel.mix.flatMap((source, i) =>
    source.an ? [[i, 37 + source.db, source.db]] : [],
  );
  return { q: inputs, sub: channel.lp.an && channel.lp.hz < SUB_MAX_LOW_PASS_HZ };
}

export function writeSettings(amp, preset, { withMutes = false } = {}) {
  if (amp.sim.settings) {
    readGroupEq(amp, preset);
  }
  const settings = copy(preset);
  amp.sim.settings = settings;
  amp.sim.bypassedInputs = settings.kanaele.map((channel) => channel.ein.aus);
  settings.kanaele.forEach((channel, i) => {
    amp.ist['gain/' + i] = channel[volumeField(amp)];
    if (withMutes) {
      amp.ist['mute/' + i] = channel.offen ? 0 : 1;
    }
  });
  if (isCvr(amp)) {
    amp.mess.weg = settings.kanaele.map(describeOutput);
    amp.mess.kanalname = settings.kanaele.map((channel) => channel.name);
  }
}

/** Per input the bands that have no effect because the input EQ is bypassed, else null. */
export function readBypassedBands(amp) {
  const usedInputs = amp.sub.flatMap((_, i) => inputsOf(amp, i));
  return amp.sim.bypassedInputs.map((isBypassed, input) => {
    if (!isBypassed || !usedInputs.includes(input)) {
      return null;
    }
    return readSettings(amp)
      .kanaele[input].ein.eq.filter((band) => band.an && band.db && !groupBands.has(band))
      .map(({ hz, db }) => ({ hz, db, art: '' }));
  });
}
