'use strict';
{
const module3 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Numbers and units as shown to the user (German notation).

const oneDecimal = (value) => value.toFixed(1).replace('.', ',').replace('-', '−');

const decibels = (value) => (value > 0 ? '+' : '') + oneDecimal(value) + ' dB';

const toDecibels = (ratio) => (ratio > 0 ? 20 * Math.log10(ratio) : -99);

function watts(power) {
  if (power < 1) {
    return 'unter 1 W';
  }
  const rounded = power < 100 ? Math.round(power) : Math.round(power / 10) * 10;
  return rounded + ' W';
}

function frequency(hertz) {
  if (hertz < 1000) {
    return hertz + ' Hz';
  }
  const digits = hertz >= 10000 ? 1 : 2;
  return (hertz / 1000).toFixed(digits).replace('.', ',') + ' kHz';
}

const parseDecimal = (text) => parseFloat(text.replace(',', '.'));

const formatDecimal = (value) => String(value).replace('.', ',');

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

return { oneDecimal, decibels, toDecibels, watts, frequency, parseDecimal, formatDecimal, clamp };
})();
const module2 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// German lines about the differences between two states, like control/wording.py of the program.
// A state is { groups, values: [values of an amplifier], bypassed: [inputs of an amplifier] }.

const { oneDecimal } = module3;

const NOTICEABLE_RAISE_DB = 6;
/** Order of the lines: the dangerous ones first. */
const [OPENS, LOUDER, OTHER] = [0, 1, 2];

const decimal = (value) => oneDecimal(value).replace(/,0$/, '');

const signedDecibels = (value) => (value > 0 ? '+' : '') + decimal(value) + ' dB';

const describeMute = (mute) => (mute ? 'stumm' : 'offen');

function describeValue(key, before, after) {
  return key.startsWith('mute')
    ? `${describeMute(before)} → ${describeMute(after)}`
    : `Pegel ${decimal(before)} → ${decimal(after)} dB`;
}

function compareValue(key, before, after) {
  const order = key.startsWith('mute') ? OPENS : LOUDER;
  const isQuieter = key.startsWith('mute') ? after : after < before;
  const isOpening = order === OPENS && !isQuieter;
  return {
    order: isQuieter ? OTHER : order,
    isRisky: isOpening || (order === LOUDER && after - before > NOTICEABLE_RAISE_DB),
    place: 'Kanal',
    number: Number(key.split('/')[1]) + 1,
    text: describeValue(key, before, after),
  };
}

const compareBypass = (after, input) => ({
  order: OTHER,
  place: 'Eingang',
  number: input + 1,
  text: after ? 'Eingangs-EQ ein → aus' : 'Eingangs-EQ aus → ein',
});

function compareAmp(before, after, i) {
  const values = Object.keys(after.values[i])
    .filter((key) => before.values[i][key] !== after.values[i][key])
    .map((key) => compareValue(key, before.values[i][key], after.values[i][key]));
  const inputs = after.bypassed[i].flatMap((isBypassed, input) =>
    isBypassed === before.bypassed[i][input] ? [] : [compareBypass(isBypassed, input)],
  );
  return [...values, ...inputs];
}

/** Channels with the same change share a line. */
function joinChannels(name, changes) {
  const lines = new Map();
  for (const { order, place, number, text } of changes) {
    const key = place + text;
    const line = lines.get(key) || { order, place, text, numbers: [] };
    line.numbers.push(number);
    lines.set(key, line);
  }
  return [...lines.values()].map(({ order, place, text, numbers }) => ({
    order,
    line: `${name} ${place} ${numbers.join(', ')}: ${text}`,
  }));
}

const inOrder = (lines) => lines.sort((a, b) => a.order - b.order).map(({ line }) => line);

const equalizerOf = ({ seite, ein, ...sides } = {}) => JSON.stringify(ein && sides[seite]);

function compareGroups(before, after) {
  return Object.keys(after.groups)
    .filter((name) => equalizerOf(before.groups[name]) !== equalizerOf(after.groups[name]))
    .map((name) => ({ order: OTHER, line: `Gruppe ${name}: anderer EQ` }));
}

const describeChanges = (amps, before, after) =>
  inOrder([
    ...amps.flatMap((amp, i) => joinChannels(amp.name, compareAmp(before, after, i))),
    ...compareGroups(before, after),
  ]);

/** Only what opens an output or makes it much louder. */
const describeRisks = (amps, before, after) =>
  inOrder(
    amps.flatMap((amp, i) =>
      joinChannels(
        amp.name,
        compareAmp(before, after, i).filter((change) => change.isRisky),
      ),
    ),
  );

return { signedDecibels, describeMute, describeValue, describeChanges, describeRisks };
})();
const module7 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The example rig: six amplifiers and four groups. Field names follow the answer of /stand.

const { describeChanges, describeRisks } = module2;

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
const backups = {};

const copy = (value) => JSON.parse(JSON.stringify(value));
const isCvr = (amp) => amp.typ === 'CVR';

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

const flatEq = () => [100, 400, 1600, 6400].map((hz) => ({ hz, db: 0, q: 1.4 }));

const createGroup = (channels = []) => ({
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

const rig = {
  amps,
  groups: createGroups(amps),
  /** Outputs muted by "Alles stumm", null if it is not active. Entries: 'amp id|mute/0'. */
  mutedByAll: null,
  isLocked: false,
  log: [],
  /** Remembered states by name. */
  savedStates: {},
};

function log(text) {
  rig.log.push([new Date().toLocaleTimeString('de-DE'), text]);
  rig.log.splice(0, rig.log.length - MAX_LOG_ENTRIES);
}
log('Beispielanlage gestartet');

const findAmp = (id) => rig.amps.find((amp) => amp.id === id);
const findAmpByIp = (ip) => rig.amps.find((amp) => amp.ip === ip);

/** Channels of a group that can be controlled: { amp, index }. */
function reachableChannels(group) {
  return group.kanaele
    .map((key) => {
      const [, id, index] = key.match(/^(.*)\/(\d+)$/);
      return { amp: findAmp(id), index: Number(index) };
    })
    .filter(({ amp }) => amp && !amp.sim.isMissing);
}

/** Inputs feeding an output. */
const inputsOf = (amp, index) =>
  isCvr(amp) ? amp.mess.weg[index].q.map(([input]) => input) : [index];

// ---------- States and undo ----------

/** { number, text, state } */
const undoSteps = [];
let lastChange = { key: '', time: 0, number: 0 };

const undoCount = () => undoSteps.length;

const readState = () =>
  JSON.stringify({
    groups: rig.groups,
    mutedByAll: rig.mutedByAll,
    values: rig.amps.map((amp) => amp.ist),
    bypassed: rig.amps.map((amp) => amp.sim.bypassedInputs),
  });

function restoreState(state) {
  const { groups, mutedByAll, values, bypassed } = JSON.parse(state);
  Object.assign(rig, { groups, mutedByAll });
  rig.amps.forEach((amp, i) => {
    amp.ist = values[i];
    amp.sim.bypassedInputs = bypassed[i];
  });
}

/** German lines: what would change with this state. */
const compareWithNow = (state) =>
  describeChanges(rig.amps, JSON.parse(readState()), JSON.parse(state));

/** Call before a change. Without a key every call is a step of its own. */
function recordUndoStep(text, key = '') {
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
function describeUndo() {
  const step = undoSteps.at(-1);
  if (!step) {
    return null;
  }
  const risks = describeRisks(rig.amps, JSON.parse(readState()), JSON.parse(step.state));
  return { nr: step.number, text: step.text, fragen: risks };
}

/** Throws if there is nothing to undo, or if it is not what the page has shown. */
function undo({ nr: number, gefragt: agreed = [] }) {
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

return { backups, copy, isCvr, flatEq, createGroup, rig, log, findAmp, findAmpByIp, reachableChannels, inputsOf, undoCount, readState, restoreState, compareWithNow, recordUndoStep, describeUndo, undo };
})();
const module6 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Simulated music: meters, limiters, temperatures and the history of every amplifier.

const { isCvr, rig } = module7;

const HISTORY_STEP_MS = 5000;
const HISTORY_LENGTH = 360;
/** Time constant of the long-term voltage in seconds. */
const HEAT_SECONDS = 30;
const SILENT_IPD_DB = -100;
const SIDE_FILL_IP = '10.10.0.23';

/** Typical voltages by kind of box: peak level, long-term mean, and both in the history. */
const VOLTAGES = {
  sub: { level: 84, mean: 26, history: 80, historyMean: 28 },
  top: { level: 27, mean: 14, history: 26, historyMean: 14 },
  small: { level: 17, mean: 9, history: 16, historyMean: 9 },
};

let lastUpdate = performance.now();

function voltagesOf(amp, index) {
  if (amp.sub[index]) {
    return VOLTAGES.sub;
  }
  return amp.ip === SIDE_FILL_IP ? VOLTAGES.small : VOLTAGES.top;
}

const toDecibels = (value) => (value > 0 ? Math.round(20 * Math.log10(value)) : SILENT_IPD_DB);

/** Level of the music at this moment, 0 to about 1: tops play melody, subs a kick drum. */
function createMusic(seconds) {
  const loudness = 0.75 + 0.25 * Math.sin(seconds / 9);
  const kick = Math.exp(-((seconds * 2) % 1) * 5);
  const melody = 0.45 + 0.3 * Math.abs(Math.sin(seconds * 3.1)) + 0.25 * Math.random();
  return { top: melody * loudness, sub: (0.15 + 0.85 * kick) * loudness };
}

/** Factor from the volume and mute of a channel; 1 at the example's normal volume. */
function channelFactor(amp, index) {
  if (amp.standby || amp.ist['mute/' + index]) {
    return 0;
  }
  const normalVolume = isCvr(amp) ? -3 : -6;
  return 10 ** ((amp.ist['gain/' + index] - normalVolume) / 20);
}

function limiterReduction(volts, peakLimit) {
  const share = volts / (peakLimit / Math.SQRT2);
  return share > 0.8 ? Math.min(3, (share - 0.8) * 9) : 0;
}

function updateCvr(amp, levels, music, elapsed, position) {
  const { mess: readings, sim } = amp;
  readings.ein = [0.62 * music.top, 0.6 * music.top, 0, 0];
  readings.aus = levels.map((level, i) => level * channelFactor(amp, i) * voltagesOf(amp, i).level);
  readings.red = readings.aus.map((volts, i) => limiterReduction(volts, readings.peak[i]));
  const drift = 2 * Math.sin(performance.now() / 200000);
  readings.temp = amp.sub.map((_, i) => 48 + (i % 2) * 3 + position * 2 + drift);
  sim.heat ||= amp.sub.map((_, i) => voltagesOf(amp, i).mean ** 2);
  const share = 1 - Math.exp(-elapsed / HEAT_SECONDS);
  sim.heat = sim.heat.map((heat, i) => heat + (readings.aus[i] ** 2 / 2 - heat) * share);
  readings.dauer = sim.heat.map(Math.sqrt);
}

/** The IPD reports whole decibels. */
function updateIpd(amp, levels) {
  const { mess: readings } = amp;
  readings.temp = [];
  readings.ein = levels.map((level) => toDecibels(level * 1.6));
  readings.aus = levels.map((level, i) => toDecibels(level * channelFactor(amp, i) * 1.9));
  readings.red = [0, 0];
}

/** Point of the invented past. `age` in steps before now. */
function inventPoint(amp, age, position) {
  const level = 0.7 + 0.25 * Math.sin(age / 23) + 0.12 * Math.random();
  if (!isCvr(amp)) {
    return {
      aus: amp.sub.map(() => Math.round(-4 + 8 * level)),
      dauer: [],
      red: amp.sub.map(() => 0),
      temp: null,
    };
  }
  const voltages = amp.sub.map((_, i) => voltagesOf(amp, i));
  return {
    aus: voltages.map(({ history }) => history * level),
    dauer: voltages.map(({ historyMean }) => historyMean * (0.6 + 0.4 * level)),
    red: amp.sub.map((sub) => (sub && level > 0.98 ? (level - 0.98) * 25 : 0)),
    temp: 50 + position * 2 + (HISTORY_LENGTH - age) / 90,
  };
}

function updateHistory(amp, position) {
  const { history } = amp.sim;
  const now = Math.floor(Date.now() / HISTORY_STEP_MS);
  if (!history.length) {
    for (let age = HISTORY_LENGTH; age > 0; age--) {
      history.push({ t: now - age, ...inventPoint(amp, age, position) });
    }
  }
  if (history[history.length - 1].t < now) {
    const { aus: output, dauer: mean, red: reduction, temp: temperatures } = amp.mess;
    history.push({
      t: now,
      aus: output.map((value) => Math.max(-48, value)),
      dauer: [...(mean || [])],
      red: [...reduction],
      temp: isCvr(amp) ? temperatures[1] : null,
    });
  }
}

function updateReadings() {
  const now = performance.now();
  const elapsed = Math.min(1, (now - lastUpdate) / 1000);
  lastUpdate = now;
  const music = createMusic(now / 1000);
  rig.amps.forEach((amp, position) => {
    const levels = amp.sub.map((sub, i) => {
      const wobble = 1 + 0.04 * Math.sin((now / 1000) * 7 + i + position);
      return (sub ? music.sub : music.top) * wobble;
    });
    if (isCvr(amp)) {
      updateCvr(amp, levels, music, elapsed, position);
    } else {
      updateIpd(amp, levels);
    }
    updateHistory(amp, position);
  });
}

return { updateReadings };
})();
const module9 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Complex numbers as pairs [real, imaginary].

const ONE = [1, 0];

const add = (a, b) => [a[0] + b[0], a[1] + b[1]];
const scale = (a, factor) => [a[0] * factor, a[1] * factor];
const multiply = (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]];
const conjugate = (a) => [a[0], -a[1]];
const magnitude = (a) => Math.hypot(...a);
const phase = (a) => Math.atan2(a[1], a[0]);
const rotation = (angle) => [Math.cos(angle), Math.sin(angle)];

function divide(a, b) {
  const square = b[0] ** 2 + b[1] ** 2 || 1e-30;
  return [(a[0] * b[0] + a[1] * b[1]) / square, (a[1] * b[0] - a[0] * b[1]) / square];
}

/** Polynomial with real coefficients (highest power first) at a complex point. */
function polynomial(coefficients, point) {
  return coefficients.reduce((sum, c) => add(multiply(sum, point), [c, 0]), [0, 0]);
}

const decibelsOf = (a) => 20 * Math.log10(magnitude(a) + 1e-9);

return { ONE, add, scale, multiply, conjugate, magnitude, phase, rotation, divide, polynomial, decibelsOf };
})();
const module10 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Frequency response of a preset. Same formulas as measured on the amplifiers.

const { add, divide, multiply, ONE, polynomial, scale } = module9;

const SAMPLE_RATES = { CVR: 48000, IPD: 96000 };
/** Gain of the IPD output stage in dB, measured. */
const IPD_FIXED_GAIN = 32.6;
const DRAWABLE_TYPES = ['Glocke', 'Notch', 'Allpass', 'Allpass 1', 'Low Shelf', 'High Shelf'];

/** Frequencies of the chart: 20 Hz to 20 kHz, 24 per octave. */
const FREQUENCIES = Array.from({ length: 241 }, (_, i) => 20 * 2 ** (i / 24.2)).filter(
  (f) => f <= 20000,
);

// ---------- Crossovers ----------

/** Butterworth polynomials as products of sections, by order. */
const BUTTERWORTH = {
  1: [[1, 1]],
  2: [[1, Math.SQRT2, 1]],
  3: [
    [1, 1],
    [1, 1, 1],
  ],
  4: [
    [1, 0.76536686, 1],
    [1, 1.84775907, 1],
  ],
  6: [
    [1, 0.51763809, 1],
    [1, 1.41421356, 1],
    [1, 1.93185165, 1],
  ],
  8: [
    [1, 0.39018064, 1],
    [1, 1.11114047, 1],
    [1, 1.66293922, 1],
    [1, 1.96157056, 1],
  ],
};

function besselSections(order, amp) {
  if (order === 1) {
    return [[1, 1]];
  }
  // The CVR builds higher orders from identical second-order sections
  if (amp === 'CVR' || order === 2) {
    return Array(order / 2).fill([1, Math.sqrt(3), 1]);
  }
  return [order === 3 ? [1, 2.4329, 2.4662, 1] : [1, 3.1239, 4.3916, 3.2011, 1]];
}

function crossoverSections(type, amp) {
  const [, family, slope] = /([A-Za-z]+)(\d+)/.exec(type);
  const order = slope / 6;
  if (family === 'BW') {
    return BUTTERWORTH[order];
  }
  if (family === 'LR') {
    return [...BUTTERWORTH[order / 2], ...BUTTERWORTH[order / 2]];
  }
  return besselSections(order, amp);
}

function crossoverResponse(crossover, isHighPass, f, amp) {
  if (!crossover.an) {
    return ONE;
  }
  const ratio = f / crossover.hz;
  const s = isHighPass ? [0, -1 / ratio] : [0, ratio];
  return crossoverSections(crossover.typ, amp).reduce(
    (response, section) => divide(response, polynomial(section, s)),
    ONE,
  );
}

// ---------- EQ bands ----------

/** Response of a digital second-order filter with numerator b and denominator a. */
function biquad(b, a, f, sampleRate) {
  const w = (2 * Math.PI * f) / sampleRate;
  const evaluate = (c) => [
    c[0] + c[1] * Math.cos(w) + c[2] * Math.cos(2 * w),
    -c[1] * Math.sin(w) - c[2] * Math.sin(2 * w),
  ];
  return divide(evaluate(b), evaluate(a));
}

function peakingCoefficients({ cos, sin, amplitude, band }) {
  const alpha = sin / 2 / Math.max(0.05, band.q);
  return [
    [1 + alpha * amplitude, -2 * cos, 1 - alpha * amplitude],
    [1 + alpha / amplitude, -2 * cos, 1 - alpha / amplitude],
  ];
}

/** The IPD stores the slope of a shelf in dB per octave, the CVR as S. */
function shelfSlope(band, amp) {
  if (amp !== 'IPD') {
    return Math.max(0.05, band.q);
  }
  const decibelsPerOctave = Math.min(25, Math.max(3, band.q));
  return Math.max(0.25, ((decibelsPerOctave - 6) * 5) / 48);
}

function shelfCoefficients({ cos, sin, amplitude: A, band, amp }) {
  const slope = shelfSlope(band, amp);
  const root = Math.sqrt(A) * sin * Math.sqrt(Math.max(0, (A + 1 / A) * (1 / slope - 1) + 2));
  const side = band.typ === 'Low Shelf' ? 1 : -1;
  return [
    [
      A * (A + 1 - side * (A - 1) * cos + root),
      side * 2 * A * (A - 1 - side * (A + 1) * cos),
      A * (A + 1 - side * (A - 1) * cos - root),
    ],
    [
      A + 1 + side * (A - 1) * cos + root,
      -side * 2 * (A - 1 + side * (A + 1) * cos),
      A + 1 + side * (A - 1) * cos - root,
    ],
  ];
}

function allPassCoefficients({ cos, sin, band, amp }) {
  const alpha = sin / 2 / Math.max(0.05, amp === 'IPD' ? band.q / 2 : band.q);
  return [
    [1 - alpha, -2 * cos, 1 + alpha],
    [1 + alpha, -2 * cos, 1 - alpha],
  ];
}

function notchCoefficients({ cos, sin, band }) {
  const alpha = sin / 2 / Math.max(0.05, band.q);
  return [
    [1, -2 * cos, 1],
    [1 + alpha, -2 * cos, 1 - alpha],
  ];
}

const COEFFICIENTS = {
  Glocke: peakingCoefficients,
  'Low Shelf': shelfCoefficients,
  'High Shelf': shelfCoefficients,
  Allpass: allPassCoefficients,
  Notch: notchCoefficients,
};

function bandResponse(band, f, amp) {
  if (!band.an) {
    return ONE;
  }
  if (band.typ === 'Allpass 1') {
    const ratio = f / band.hz;
    return divide([1, -ratio], [1, ratio]);
  }
  const coefficients = COEFFICIENTS[band.typ];
  if (!coefficients) {
    return ONE;
  }
  const sampleRate = SAMPLE_RATES[amp];
  const w = (2 * Math.PI * band.hz) / sampleRate;
  const amplitude = 10 ** (band.db / 40);
  const [b, a] = coefficients({ cos: Math.cos(w), sin: Math.sin(w), amplitude, band, amp });
  return biquad(b, a, f, sampleRate);
}

/** Active bands the chart cannot show. */
const bandsNotDrawn = (part) =>
  part.eq.filter((band) => band.an && !DRAWABLE_TYPES.includes(band.typ));

/** Crossovers and EQ of a channel or of its input (`channel.ein`). */
function filterResponse(part, f, amp) {
  let response = multiply(
    crossoverResponse(part.hp, true, f, amp),
    crossoverResponse(part.lp, false, f, amp),
  );
  if (!part.aus) {
    for (const band of part.eq) {
      response = multiply(response, bandResponse(band, f, amp));
    }
  }
  return response;
}

// ---------- Level and routing ----------

const channelGain = (channel, amp) =>
  amp === 'CVR'
    ? channel.gain + channel.trim + channel.volume
    : IPD_FIXED_GAIN +
      channel.gain +
      channel.schutz.komp_gain +
      channel.ein.gain +
      (channel.ein.schutz?.komp_gain ?? 0);

const mixerFactor = (source) => (source?.an ? 10 ** (source.db / 20) : 0);

/**
 * Inputs feeding an output, as { input, factor }. `input` is the index of the channel holding
 * the input EQ. CVR: the input EQ sits before the matrix. IPD: analog and AES carry the same
 * signal, and the EQ belongs to the channel.
 */
function feedingInputs(preset, index) {
  const mixer = preset.kanaele[index].mix;
  if (preset.amp === 'CVR') {
    return mixer
      .map((source, input) => ({ input, factor: mixerFactor(source) }))
      .filter((feed) => mixer[feed.input].an);
  }
  return [0, 1]
    .map((q) => Math.max(mixerFactor(mixer[q]), mixerFactor(mixer[q + 2])))
    .filter(Boolean)
    .map((factor) => ({ input: index, factor }));
}

const sumOfFactors = (feeds) => feeds.reduce((sum, feed) => sum + feed.factor, 0);

/** Gain of the matrix in dB if all its inputs carry the same signal. */
function matrixGain(preset, index) {
  const sum = sumOfFactors(feedingInputs(preset, index));
  return sum ? 20 * Math.log10(sum) : 0;
}

const totalGain = (preset, index) =>
  channelGain(preset.kanaele[index], preset.amp) + matrixGain(preset, index);

/** Effect of the input EQ on an output, weighted by the share of each input. */
function inputResponse(preset, index, f) {
  const feeds = feedingInputs(preset, index);
  const total = sumOfFactors(feeds);
  if (!total) {
    return ONE;
  }
  return feeds.reduce(
    (sum, { input, factor }) =>
      add(sum, scale(filterResponse(preset.kanaele[input].ein, f, preset.amp), factor / total)),
    [0, 0],
  );
}

return { FREQUENCIES, bandsNotDrawn, filterResponse, channelGain, feedingInputs, matrixGain, totalGain, inputResponse };
})();
const module11 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Presets of the example amplifiers, kept in step with volumes, mutes and group EQ.

const { copy, inputsOf, isCvr, reachableChannels, rig } = module7;

/** Filled in by build.py: empty presets by amplifier type. */
const TEMPLATES = {"CVR": {"amp": "CVR", "name": "Neu", "kanaele": [{"name": "", "gain": 33.0, "trim": 0.0, "volume": 0.0, "offen": true, "delay": 0.0, "invert": false, "mix": [{"an": true, "db": 0.0}, {"an": false, "db": 0.0}, {"an": false, "db": 0.0}, {"an": false, "db": 0.0}], "aus": false, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "ein": {"aus": true, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "delay": 0.0}, "gate": false, "schutz": {"peak_v": 100.0, "peak_hold": 20, "peak_decay": 320, "rms_v": 28.0, "rms_attack": 1500, "rms_release": 3}}, {"name": "", "gain": 33.0, "trim": 0.0, "volume": 0.0, "offen": true, "delay": 0.0, "invert": false, "mix": [{"an": false, "db": 0.0}, {"an": true, "db": 0.0}, {"an": false, "db": 0.0}, {"an": false, "db": 0.0}], "aus": false, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "ein": {"aus": true, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "delay": 0.0}, "gate": false, "schutz": {"peak_v": 100.0, "peak_hold": 20, "peak_decay": 320, "rms_v": 28.0, "rms_attack": 1500, "rms_release": 3}}, {"name": "", "gain": 33.0, "trim": 0.0, "volume": 0.0, "offen": true, "delay": 0.0, "invert": false, "mix": [{"an": false, "db": 0.0}, {"an": false, "db": 0.0}, {"an": true, "db": 0.0}, {"an": false, "db": 0.0}], "aus": false, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "ein": {"aus": true, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "delay": 0.0}, "gate": false, "schutz": {"peak_v": 100.0, "peak_hold": 20, "peak_decay": 320, "rms_v": 28.0, "rms_attack": 1500, "rms_release": 3}}, {"name": "", "gain": 33.0, "trim": 0.0, "volume": 0.0, "offen": true, "delay": 0.0, "invert": false, "mix": [{"an": false, "db": 0.0}, {"an": false, "db": 0.0}, {"an": false, "db": 0.0}, {"an": true, "db": 0.0}], "aus": false, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "ein": {"aus": true, "hp": {"an": false, "typ": "LR24", "hz": 20.0}, "lp": {"an": false, "typ": "LR24", "hz": 19900.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "delay": 0.0}, "gate": false, "schutz": {"peak_v": 100.0, "peak_hold": 20, "peak_decay": 320, "rms_v": 28.0, "rms_attack": 1500, "rms_release": 3}}], "basis": "MDAwMDAwMDAtMTA2MTE5LURTUC0zMDA0AAAAAAAAAAAAAAEBAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAADcBQMAAOBBAABCixBDFABAAQAAyEIAfixMQ/kAAAAAAACgQQAAAAAA/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/APkAAAAAAHibRgAAAAAAAfkAAAAAAACgQQAAAAAA/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/APkAAAAAAHibRgAAAAAAAAABAAAAAAEAAABBSW4xAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABIAEgASABIAEgASABIAEgAeAN4A3gDeAMBAQEBAAAHwwAAgsIAAAAAAACoQQAAB8MAAILCAAAAAAAAqEEAAAfDAACCwgAAAAAAAKhBAAAHwwAAgsIAAAAAAACoQQAAyEIAAHpEAEAcRgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAANwFAwAA4EEAAEKLEEMUAEABAADIQgB+LExD+QAAAAAAAKBBAAAAAAD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A+QAAAAAAeJtGAAAAAAAB+QAAAAAAAKBBAAAAAAD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A+QAAAAAAeJtGAAAAAAAAAAEAAAAAAQAAAEFJbjIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEgASABIAEgASABIAEgASAB4A3gDeAN4AwEBAQEAAAfDAACCwgAAAAAAAKhBAAAHwwAAgsIAAAAAAACoQQAAB8MAAILCAAAAAAAAqEEAAAfDAACCwgAAAAAAAKhBAADIQgAAekQAQBxGAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAEAAAAAAAAAAAAA3AUDAADgQQAAQosQQxQAQAEAAMhCAH4sTEP5AAAAAAAAoEEAAAAAAP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD5AAAAAAB4m0YAAAAAAAH5AAAAAAAAoEEAAAAAAP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD5AAAAAAB4m0YAAAAAAAAAAQAAAAABAAAAQUluMwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAASABIAEgASABIAEgASABIAHgDeAN4A3gDAQEBAQAAB8MAAILCAAAAAAAAqEEAAAfDAACCwgAAAAAAAKhBAAAHwwAAgsIAAAAAAACoQQAAB8MAAILCAAAAAAAAqEEAAMhCAAB6RABAHEYBAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAQAAAAAAAAAAAADcBQMAAOBBAABCixBDFABAAQAAyEIAfixMQ/kAAAAAAACgQQAAAAAA/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/APkAAAAAAHibRgAAAAAAAfkAAAAAAACgQQAAAAAA/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/AP8AAAAAAAB6RAAAgD8A/wAAAAAAAHpEAACAPwD/AAAAAAAAekQAAIA/APkAAAAAAHibRgAAAAAAAAABAAAAAAEAAABBSW40AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABIAEgASABIAEgASABIAEgAeAN4A3gDeAMBAQEBAAAHwwAAgsIAAAAAAACoQQAAB8MAAILCAAAAAAAAqEEAAAfDAACCwgAAAAAAAKhBAAAHwwAAgsIAAAAAAACoQQAAyEIAAHpEAEAcRgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAKE0pTmV1AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAQEBAAECAwAAAbAAAAGwAAABsAAAAbAAAARCAAAEQgAABEIAAARCoaGhugAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAtLS0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgD8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAALS0tAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAIA/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAC0tLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAPwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAtLS0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgD8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARklSPT0yMDgwAAAAAAAAAA=="}, "IPD": {"amp": "IPD", "name": "Neu", "kanaele": [{"name": "", "gain": 0.0, "offen": true, "delay": 0.0, "invert": false, "aus": false, "hp": {"an": false, "typ": "BW24", "hz": 20.0}, "lp": {"an": false, "typ": "BW24", "hz": 20000.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "schutz": {"limit_dbv": 36.8, "limit_release": 100.0, "komp_dbv": 28.9, "komp_ratio": 25.0, "komp_attack": 1000.0, "komp_hold": 500.0, "komp_release": 2500.0, "komp_gain": 0.0}, "ein": {"name": "", "gain": 0.0, "offen": true, "delay": 0.0, "invert": false, "aus": false, "hp": {"an": false, "typ": "BW24", "hz": 20.0}, "lp": {"an": false, "typ": "BW24", "hz": 20000.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "schutz": {"limit_dbv": 24.0, "limit_release": 50.0, "komp_dbv": 24.0, "komp_ratio": 20.0, "komp_attack": 20.0, "komp_hold": 10.0, "komp_release": 50.0, "komp_gain": 0.0}}, "mix": [{"an": true, "db": 0.0}, {"an": true, "db": -48.0}, {"an": false, "db": 0.0}, {"an": false, "db": -48.0}]}, {"name": "", "gain": 0.0, "offen": true, "delay": 0.0, "invert": false, "aus": false, "hp": {"an": false, "typ": "BW24", "hz": 20.0}, "lp": {"an": false, "typ": "BW24", "hz": 20000.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "schutz": {"limit_dbv": 36.8, "limit_release": 100.0, "komp_dbv": 28.9, "komp_ratio": 25.0, "komp_attack": 1000.0, "komp_hold": 500.0, "komp_release": 2500.0, "komp_gain": 0.0}, "ein": {"name": "", "gain": 0.0, "offen": true, "delay": 0.0, "invert": false, "aus": false, "hp": {"an": false, "typ": "BW24", "hz": 20.0}, "lp": {"an": false, "typ": "BW24", "hz": 20000.0}, "eq": [{"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}, {"an": false, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}], "schutz": {"limit_dbv": 24.0, "limit_release": 50.0, "komp_dbv": 24.0, "komp_ratio": 20.0, "komp_attack": 20.0, "komp_hold": 10.0, "komp_release": 50.0, "komp_gain": 0.0}}, "mix": [{"an": true, "db": -48.0}, {"an": true, "db": 0.0}, {"an": false, "db": -48.0}, {"an": false, "db": 0.0}]}], "kopplung": [true, true], "basis": "UEsDBBQAAAAAAAAAIQDEUmwVoFEAAKBRAAAMAAAATmV1LmljcHJlc2V0cmFySTNMaTc1OTNQblozaHg3bWs3TDdCMGNHNm5hM2F6SjJkMzlhV3RPUGF2THlpeFo2enM4VzJyclMxdGNMT3c4dTZ6THFvbGVIRXJjVHBwdDdlME5QSDNONng0dHJndXBTczA4aTYydGZRcmRmZnpwT3JyOC15dWVYVnNzdXp6YWpGcmJhNzFaUzIyZERjcmRQUDZydlZ5clhHd3E2MjE2dTh3ZFc2dWJlODBMUFlyN1RiNU16ZXE3bTJxODNocGVQV2s2N1R6TGl3eXJXMng3dXZvTGJYejlxeDF0SGhzZVMybTdfVXI2aWx6OFBUdEsyNDJyLXVwZEdycHF6YXJhMnYzYXV0cE5XOHJzZTExcWZGdGRtWDBldW0xTkxXci1uVjE3aXY0OUs5eDcydnRjcXRtNjNSMmU2bTN0V1hzZVMtbDduWnE2cWx6c3pocDlHODBybk4ydG5RM01DdnhlUzB1YjZ3NFptdHo5X1pydUhWMjhEWXpLNjl2TEc5MHJPMXZkYXkwTGJGemF2anY3ZlU1c1RndDY2dHVzN2t0ZEhGbnE3TjByR3d4LU90dUx2VXVMQzMxTFhCdU5xZTE3S3UycnVfcDdYQTRLbml0NnF2NjYtazV0X0Y1TUMtd2JMSDVLWFF6cU9uMDliQXNMdlR1TURTMUxUQXQ2dWV1ZERacGFiWnZKaTM0S2JodDdfa3FyZkduTnVsNUxMWnQ4M2Q1YjN0dDZfSThMMnlyN0RWcDZYTzN1T3lwTjZ1dWJmYnRNUEo0NVRQc0szbHdMLV9zN3pPdGEzT3FNM2N0dGZOMGJmZjFPQzhyTkxaeHNLNnRzYTNxN25GeXFubHVhZmVyYS0wMjVyV3Fxemx1TGkzc3JUZ3ROaTRxOVRvdmZDdHRyLXV6ZWkyMmNlVHNkVE90THpIMUxXM3pkN0FyN2VfbWE3VjRxZTUyYmFhdDlHczY3S3IzcjJ2dTlQb3plV3R0YjZxeGVTNTB0R2lwdFRTc3FfcDFiTzN2LVN0dDdUWXJxLTMxSnZPckxqdHNNZV9yOERndGQ2eHI2dnRyczIwdGNlVjBkMnZ6OVBZdzluajBybXIwdDNHdjh1enZiaTlrcTdoMWR1MjJkRGJyZGEyb3NQWnBPTEIxZFd5d0tUYTZNendyYmUxcmRIZHBlRE9tclhOeXJpNXRkcXhyN2ZqcmJpLXJhS200Yy1jdDlXOG5zamFwZHU4NHRheHU3bVk0cTNVdk9Tdnl1WFV4ZVRFdnREbHRiV3RxTmFscDlYWnFLWFZ6dWJBMWN1MXhyZWp0ZHF0d01YR3I2LWNwZDItNGJleXRhN05wY3ZkcGRfTTJiZmQzdVN4dE5uVHdjcTlzcmVfcjhHMXQ3UzF0N2V2cjlDdXZiM1pwcmlacnRXODU4Q3VxdC10MHNMUXVOM1owczNvc3E3RTRyVzl1YkRPNUxiWjBPVEJwTnE0djhmVXRyZW4zcFBHdWJYaHY4Nmp1YjNPcTl5dnQtUGR4ZVN0dWE2OXgtVzMxTTJldHRYTXJidTgxclM3NExXMnZicXZ3YlczdzdEUHNzbkcyYS10NHFYT3hPcW4yTHprcjlIUzNjM2xzYlhOM2JPMXdhclpvNmJXMWVLbDNkRGh0OWpmcnIzSHJhX0d2cmEtemFxMzc2YmV3OXk3NE5PeXg1M043NlhNMjlpeDJ0N1N1cWZhMmNtMnVLLS12cXlldHRiaDM2M1AzOW11NUx5VHlOeW0zTGZmMUxtN3ZOUGt6ZWl1dHI2cXplaTE0OGVjcmNfV3JiREUyN1NfcGRLNHVMaXpuS1hoM3BhdTJMYWV1T1NsNU1LbzJyWEFyZFRkeU9XdnRibTl4LVd0MDlHbXBjemVyN2ktd0w3SnY3bTF0YmVzdnJlLXI4SEdzclhCMXEtdG03Yk91LVBEcHQ3c3ZlV3pzNjI1eU9PdDI5ZVRyZHpRcnJESDFMVzMzZDdBc01lem1iSGgxLUNuMmJ5bXQ5RzA0N0xLM3F1NXVyU2V1ZERCMHJqUjB0M041Y096eE43RnJiYTcxWlMyMmREYnJkUFA2cnZWeXJYR3dyNjIxNnU4d2RXNnJaLXQwY2ZicjdlczRiN09vN25PbHMzZ3BkX2IwYmpoMU55eHQ5UGF4N3VfdWNiQXFhN0J2NmUxd2NxeHRzNnV3TW5GcDctWnJ0WFE2OE92cGVHdXpheS14NXpSNzZYVHk5ekE0dFRZd2FUUjJjbTV3NzIydjdlenRjYXE0cm1fNUsyNDZ0aVV4cnl1NHJmUTJjRzEzYV9kdmJmYzRiN2xzOEd0cXRia3A5RFJsS19QMDdURXMtT3V1THZUdU1DX3Y1eXR6OS1UcnVTOGs4amNwdDIzcWRTNXU3LWs0Y0N4bWVLMjBiamN2OTNUMjhUZ3U2Njg3YnkxdmFuTm42N1AxZUNsNGQ3YXJ0WFA2S2JrdHB2SjFhdm93TDNVcXJ1ODF1VEk4SzIydGEzUjhLWFEyWld1MDktOXhMelV0S19hMjcyeHZyZXJwZFhPb3JiWnRwckkwYVBrdzh6ZXViQ19zNXlsNExQWHQ5WGowc1R0dGEtODhMVzJ0YXZacDZiZTFkMjh0OXl4c2ItenE2WE8zcHluMGNDVXdkU3M1TVBaNDZ1NHE5UG96ZVdfczdXcjE5eXU0ODJUdHRmTnJiaTUxTHk3ck5PMHdMX1Z0Y0swMnA3V3ZLN2p0LUNfcnJUZHJMWFZsc1hucnMzUzFhX3Q0OUc1cTlQZHRzcTV0c2U3cjduR3dLbmN2YXpXdEx1MzFKdk9yTGp0cjkzTHNMM1V2T3JEcjZYZnI2VGI3YjdrdDhHdHNjYm90dGpIbXJiTXlyVEV0dDY4c05MYXNxLXoxYk80ci1TVHpybXkyNl93dmJhODBMUEJ4cVhOM2JIZjFOV3g0dHJrc0tUaTJiZTNzOTJ2MGRiaHVjM2UzTGpVeXJuR3Y3ZXp6cXpHdGM2NnQ1YTIyYjdhcmRheTRMdlMwdG5ONkxLMnpkMjd1YjI3ejUydDBkbmNzTFRidEwtNHE2T3V6OVdZcGVURms4RFlwZWl5dDlTeXdhcWU1YmJhc3RHNzB0WFp5UEN4dHNUZ3Y4R3RxT0dXcnRYaTZybld6LUtsenRhanA5akFwcmZZcE9qQ3ZOU3h3S1RTNU5EZnQ3MnVzczNpcGRfSW1hM1gzSzI0eE5pdXI5M1V0YmVuM3NDeXhOcVUwcnkyM3JLdnE4RzB6YmkxeDVYUjNhX1AwOWpEMmVQU3VhdlMzY2FfeTdPOXVMMlNydUhWMjhEWTBLNjl2S1c5MHJPMXZkYXl0dU8yenNQbHZ1Q2x0ODJZMGR5bDNOUFl2OXZTM0xtbDJkYTF5c2l1dnI2bHViYktxYmJIdTdlNTE3UzJ0dEd2dC1PeDRiM2lyZFM4NUtfSzVkVEY1TVMtME9XMXRhMm8xdXluMWRtcXBkWE81c0RWejdYR3Q2TzEycTNBeGNhdnUtS2wzYjdncmR6QzBiZmExOU84OExHMnhPQ193YTY0MVpXeDRkZmVwOWJWN3FfTjJyVzN0OUd2MEs2OXZkbW14SlN1MWJ6bHR0bkUxcmZMNDlIRjhMZXV6ZWkycnJXdHoteXgxczdrdHRuUTQ4RE4xYm5GeXFXM3pxN0F0c1czdkp1MXo3dm9ydEs0MWFfZDR0TEY1TEc1dmZDMXRyLXMxZWJBMDlTdHU5WEp0Y0hLcWVTNXQ5N0FyNlRtbGMtd3dlckVyNzIxdE0yMHBLZll2T1N2MGRMZHplV3h0YzNkczdYQnF0bWpwdGJWNGJDejFiTzN2LVN0dDdUWWxNYThydUs0cXRIQnRkMnJyOUdvei1DbjFOTGtyOXJqMkxLazNkT191dEsxeWJhNGxhN1Z6dVcyMXVIZnJkTEdrc0RrcTVQQ3I5V3F0Nm5VN01qbHJMVy10Y2psdHRETm5yWGZ6TGEzdXJldXRjZTh0Y1c0bzdtLXVLdXl4cjdGdHM2dXRhT200YjNrd3FqYTZNM21yYTY1c3Nua3NlUEhtNjNQMXNDd3RPYXZ1TlRJdnNtX3FlT3h0TnU5czd2ZXBzYXdyZVhCdjZXMXhjMmp0ZG1YMGV1bTFOTFdyLW5WMTdpdjQ5Szl4OEd2dGNxMXRyMjZyOEcyeDZ1djByNi11c2V2di02bHpzempzcVRlM3NiZ3RMWEJxZGJlcnRmR25yYlUzcks0cGVTc3VPM2FyY0RDcnBldDA4X3BzZG0xbXNqY3BwekF5dHExdi0tWTQ2M1V2Tkd2MnRyWnpONnZ1Y1hldTdLdHU5N2JydFhQNWFiaHotTzMwdFhsdHRxMms4UFpwNXU3N2RTeXRycV9xcVhSeE5PNDBlYmkwT1d4dGJ6ZHZMNnZyOW1ucGRYTzZMYld6LUcyenMzaXVkUEFvcmpacTVtd3M5V3d0OEs5bDYzaHR0S3YzZFBheE9DN3diM3R1Ni01dTllWXA5YlY3cVhPM3VLbnp0bmNyOVM5bXN2UXRKVzV1OU8xd0wtMzM3ZW5xTm11NUxqUndOWFUwc1Rpc2IzSTViUzF2clBRbkxiTzFlZTE0Y19rdDlEWnJyWEh3TFhXckxUQnpxaV9tYVhoek51MzFLVzV4cWpINUxmUTB0ekE0OVRSdkt6VjJjSEt1YmE5dXJ2QnRiZTNzTDYtM3I3YXM3YTl4YWZBcHFmVngtNnYxTXE1MXAzSDQ3Yk15dGpEM043Z3NheloxN1hHdXJTOXdybXV2Y2V0cjdYS3ZiYk9yc0RKeHJlX21MSGh4ZC14cjZ2dHJzMjB0Y2VWMGQydno5UFl3OW5qMHJtcjB0M0d2OHV6dmJpOXJiN0tyOXpDdjlXdHQ2blVvdEt4cmVIQnd0QzJ4YzJ2NDctMzFPYkU0TGV1cmJyTzVMWFJ4WjZ1emRLeHI4cThycjYteDdtMnlxbmt3N2phdU1DdDFKUFNzYkRodk9DbHRyelF3LTJ2cE9iZnhlVEF2c0d5eC1TbDBNNmpwOVBXd0xDcjA3akExYlcxeHJlbnRjbTVyNzNIczd5N3hiYS00YTNaemRxMjNhbXZ4YWpINUszUDF1U3c2dHJTdkxmYjFyZV92OEcxdDd5MXQ3ZXozYnUzMjdURDJlT1V6N0N0NWNIVnY3Tzh6cm5YdUxmYTNjM29ycTYxcjhmc3NkakdtcmJYemJYQnROcTR2LUMxdDcyNnI2NjF4OFMxMXF5MHdjNm93LUdsNGN6YXJ0aXkzTERkMDlyTzRiZTV6ZWExcnJtdzBadXg0Y19pcmRIWjdxX040YkMtdnNDLTJyTzJ2Y1dueEtPbjFjZnRydFNrdWRhZHgtTzJ6TXJZdzl6ZTRMR3MyZGUxeHRDMHZjTEIyNjNlMDl1bDRjLWJyZFRBcHJqaHE1YTh4OXl1c2E2ZTdhWFJ3ZGl4eXQzVHh1QzR0ZERjeEstMnI4NmZ0dGJoMzYzUDM5cTQ0Tld1eHNLcXJzNnd0c1hScjd5Y3R0bS00cl9OcTduVnFNZmxyY19XMGFfcTI5akFwZEhkdnJpX3NyWEt2SzYtdnFubnNzZlV0Y080MnA3WHNxN2F2TlhKdGNEZ3FlQzNwOTd3dk4yX3NMYXgydTI1Mk1lYXBjelR2Yks3M3NDdjFMUzV4ci1sdGNhM3liWGFyY0RGeHFfRG5LWGR2dUN0M01MUnQ5clgwN3p3c2JiRTRMX0JycmpWbWJIaDEtR3h2TnJBcjZUanRMSEszcFRRckxYaHhNemVyNzNVcE9QQXJPYml4TjY5cmJhOXpkMjIyOGlUcmRITXZMdlMwN1RDcjlXMXdLVGF1TC0zMUp6T3JMamFzTzJzdGNUT283bk9sczNncGRfYjBiamgxTnl4dDlQYXg3dV91Y2JBcWE3QnY2dmp2Y2ZVdGJtbjNxYkdxY0RjdWVTOHZzalZxZUd2cDZ6b3NhdmU4THprckxtLXNzZmt0dERGbXJuTzFyeXh2TnF5ci1uVnM3ZkN2WmV0M3RPVnBlUzJtN19VcjZtdzJ0cXJ1OHExbTZmWnVPU3Z5dUxadnQyN3I4Ymd2TFhCcDk3YnJ0WE81YmJXNGVDM3p0dXR2c3FycnRlMnQ3Yk5yTWZzc2RhODRiYmNzOW5BeXRuZHpQQ3h0OFRndjY2dHVOYml2OHZTdUxtbDJyR3Z5cnlZcnRYUDVhYmt0cHZKMWF1aHdhM1VxcnZWemQtOXg5VGx4T0Mzd2EycTJkLXUxOXFqdWRUTXRMQzAyNzJ4NGQ3QXI3NnNvcmJXei1HMjBiU2F5OU92cGJHODJxLXZ4cTZkcmR6QzBiZmExOU84OExHMnhPQ193YTY0MWR5eDRkZmdzcXphd0stMDQ3U3h0TjZVMEt5MTRjVGN6Sy05MUtpNTFwM1o0YTNOM05DNDdkclJ3YV9VMHIyOHFldXgxczZjdHRuUTQ4RE4wYm5GeXFXM3pxN0F0c1czenAyMXo3dm51YmlyM3FYa3dkRzQwZFBkdmZDeHRzN2h1N20tc2MtVXNkYlI0ckhoei1PMzBObkJ0YmVfc00teXljYlpyOGVlcGM3RTY3R3VyLTJ1MUtTNTFwM0g0N2JNeXRqRDNON2dzYXpaMTdYR3VyUzl3cjJ1dmNldHI3WEt0YmJPcnNESnhyZk5tYkhoeGQtbjJiamtyOHJpMmI3ZHU2X0c0THkxd2FmZTNMbXIwN2pBdjgtenZiaTUyN3JIMnEzQXI5V1R6cTZ1NmIydnBMWEk1OGpTdkthcjFidTVwZE96cWFfS3E3YXMwYnVubzlXMTI5cmVzYnE0cnM2Y3gtZW0zOHpad2Q3YTNNR3QwOUxCdjlHMXdjcXRuNjNSMmU2bHp1SGNydGpKbzh2WnBaNnZ5dHZIcnVPdjNhdXRwTlc4cnFYUnZkclM0Y1dwdTczR25jM2hwZHZOMTdmbDVORzR0TmZUdGNxNXRyMjZzOEcyeDZfZHZjZmNzYkxpMnFiR3FiM2hzNmVfcjc3UXNPSERwclRadUt2VDZNM2x2N08xcTlmY3J1UE5rN2JYemEyNHVkUzh1OUxUdE1DXzFiWEIydHFlMXJ5dTQ3bXF3NjYwM2JDMTFaYkY1NjdOMHRXdjdlUFJ1YXZUM2JiS3ViYkh1N09ldHRmUDI3dlZ6YlhCeXEyMnpxN0F5Y1duM1pldTFkRHF3dFdsdGNXVnp1eW4wOWJrci1IVDNNR3MwOW5HdDdlMXlibXZ2YmFfcTdPMXhySzB6cmJHdHMyM3o1ZWw0YjNpcmRTODVMRGEyZFBJOExteXZ1Vzd3YTJvM3B1bnp0bmNyOUhXNHNQTTNxLS12clM1MTdQSXU4Mm8yNWF1NGNQYndMS20ycmJTcGIzUm5jYmp0dGZOMmNEYTJ0ekF0OVBidmJyRHJyWEh0TFhGdUtlNXZyaXpzc2EteGJiT3JzdWpwdUc5NDdmVnVOekEwOVBTeU9XenRjand0YmExcTltbnBjN2gzNjdWNHV2RDFjdTF0YmZXdnNpeXdNbkZyczdsdHRhOTRzRE55ZF9EcHQ3c3ZlV3pzNjI1eU9PdDI5ZVRyZHpRcnJESDFMVzMwTF9CdHNldjNiMjMzTEd5NHRxbXhxbTk0Yk8zczYtLTBLeTEyWlRXM2E3VHk5ekE0dWJXdUtYajBiN0t2NjdHd3FhdXZieWx2Y0dfcExYWHRyZS0xcWZWNTdYaHZlT3QxTHpScjlyYTJjemVyN25GM3J1eXJidmVrNjdWei1hbTRjX2p0OUxWNWJiYXRwUEQyYWVmdS0zVXNyZlFyLXV2cE9iZnhlVEF2c0d5eC1TbDBNNmpwOVBXd0xDNzA3akExYlcxeHJlbjQ4V20zcnl4ck5xWXhyaXY0TG5DeGE2ODNhblpyN2ZVNWNUZ3Q4R3V1czNlc2VQUGw2ZlUwc0N3dE9PMHNhVGVycm1uMjdURXMtT1V6N0N0NWNLX3k3Tzh6cld0enFqTjNMYlh6ZEczMzlUZ3ZLelMyY2JDdXJiR3Q3TzV4Y3FwdDcyNjFhN0d1NzI5MWFqTm9LN1B3OS1sNU1IUnVOSFQzYjN3c2JiTzRidTV2ckhQbExIVzBlTzh0OVMxdDdxM3FxWE80WnF1Mk1tank5bWxuN0RhMjdxeHE5N3d2T1NzdWI2eXgtUzIwTVdhdWM3V3ZMR3Myckt2dzlXenQ4SzlsNjNlMDl1bDVMYWJ2OVN2cTdLMDJxdTc0SzNjc2F6YThMemR2TFd2cXRIZXI5UE9tcm5MMjY2NDRkTzR3TlhIczcyNHVkdTZ4OXF0d0tfVms4NnVydW05djg2MXhkaW10dGFWemVlMTM4emF0OTNlMGJDMDJ0bkZ1S2U1dnJpemw2WGgzdHF1MWNfbnB1UzJtOG5WcS1iQXNLV3V3TldudGRHb3gtU3R6OWJrcjlybTA3bXI1dUxKdjZtMXRiZXN2cmUtcjhHMXZxeTUxN08ydmRhbnAtSER0dDY1c0t6YTRyenNyclMxdGRmZHJlRExsS1hmekxXNHQ5N0FzT3JhcnJ2SDNMR3h2TnFteHFtOTRiRzNyOTJ2MGNUaXc4emFyODZjeHVlMjFON1d0OXZrMExtMzJkTEd3c2l1dmJ5cG9ySFd6dUcyMmREaXR0Rzhuc2ZrcGVTM3FydXV0TjJzdGRXV3hlZXV6ZExWci0zajBibXIwOTIyeXFua3Q5TFZuN2JYejl1NzFjMjF3Y3FsdHM2dXdNbkZwN3ZjdWF2bnVzT19wZUd2cE52dHZ1UzN3YTJ4eHVpMjJNZWF0c3pLdE1PMjNyeXcxYnV6dGNhbXRMM0N1YTdPdTdxM3hicXA0cmkzM3Iyd3hOcmV5UEMxc3EteXpmQ2wwTmFhcDh6V3JycTMyN1REMmVPdXVMdlR1TURTNXBqT3FyN1p1TXFybGJiWnZ0dTMwc3U5MFozRzQ3Ylh6ZG5BMnRyY3dMZlQyNzI2dzY2MXg3QzF4YmlqdWI2NHc3TEd2c1cyenE2cDViSHQxTExCdTZ2bHdLLVkyckhadE5pNzNkUGF4T0M3d2J6ZHg3QzJyLUtrdWRiUDVLWE8xdXVuMWRtcHBkaTFuc2pacGVMQXA4bTF5TS16NjdLczJ1Szg3SzYwdGJYWDNhM2d5NVNsMzh5MXVMZmV3TERFMnE2N3Q5eXhzcnphcHNhcHZlR3h0Ni1acjlIRTRzT210TnUzMUtTNTFwM1o0YTNOM05DNDdkclJ3YV9VMHIyOHViM0J2NnkxeHNLcTVNS2sycmlfN2RTY3pxeTQycV9Ic09HMXo3dm10ODZyc3NXbzF0eXUwOHpjc08zVTJjS28yZDNHd0tuY3NkYlI0Ykhoei1PdDBkbnRwZEhJbGNEWXVPdkR2Nm0xdE0yc3ZzZWMwZS1sMDh2Y3dPTFUyTUdrMGRuSnVjTzl0ci16bUtYZDBPR3QyZC1WcmVHNmxMZmtwZU8zdXJmQnRkMnJyOUdvei1DbjFOTGtyOXJqMkxLazNkT191c0MxeWJhNHI3Ni1wTG5Hdjdlenpxekd0YzY2cjl2QTVkV3F0N3lsNmJ1dWwtRzIzTFBad01yWjNjendzYmZFNEwtdXJialdtN1hQemVldXo5WGZyLURhcnI2LXRibkh2cmEtMTZ1djVzR3QxS3E3dnByaHNlU3kyYmZOM2VXODNjT3d4ZVRJdnNHd3o1dWx6dGJzc3F2ZXdLLTcwN2pCdk5TYTE2bXM0Y081czZPbTFzUGZwZUN6MTdmVjQ5TEU3Yld2dlBDMXRyV3IyYWVtM3RYYnNlSFgzN0hWMGNHMXQ3aTF5S3ZBdDgtcXNPTEV5ZU9ydUsyWDViYlp4TmEzeS1QUnhmQzNyczNvdHE2MXJjLWpzZGJPNDdiWjBPUEF6ZEc1eGNyUHQ4NnV3TGJGdDdEaXdOdlN0YmkzbnQ2bDVNSFJ1TkhUM2Izd3NiYk80YnU1dnJIUGxySFcwZUs4dDlTMXQ3cTNxcVhPNGR5dTJNbWp5OW1sNHEtMzByNjIxS19CeFp6RzU3YlV6TmpBMnRMWXhLYmQ0YmFfdjdPMXhxYTB2Y0s1M0xtMDJLNnczZFNienF5NDdiREhyNW14NGNYZXA5bTQ1S19LNHRtLTNidXZ4dUM4dGNHbjN0eTQwZE80d05YWnM3MjR0YTIteXF1dTE3YTN0czJzcWV1N3JOT3h3TmltdHRhVnplZTEzOHphdDkzZTBiQzAydG5GdUstNXZyaTNzclhLdUs2LXZxVzV4NzYydnRlcnItZkF2ZFNxdS1TYTRiSGtzdG0zemQzbHZOM0RzTVhreUw3QnNNLWJwYzdXNjZmVjJlNmwxYzdvdHRtMm1zalJvLUxEejdlOXRkV3YzNi0ycHQ2M3ItVGR4TzJ4cjYyOXgtV3QwOUdtcHR6U3JydnQzTEd4dk5yQXI3ZThuNmZPMmR1djFMMmF5OUMwM0xqVXNMbkYxYl9mdDZpMTJiZmdxNjdXb01qY3JkSE00THZpMDlqQnI5VGF4cmZSdWNYS3FaMnQwZG5icjkzU3RjVzRvN25Qckx5NnhicTQzTG1yMUxXd3Q5VGx6dUd6dWI2eng5MngyTW1hc2RfTXRiaTMzc0N2emNld3ZyNjh2c21fejdYR3E3M0d4NjZ6NzdDNzA3WEFyTlRremQycnRjR3MwZXltMk0yWXBkdk5zN2pWNUsyNHROaXVyOHF0bjYzUjJlMm00YnlVdy1TdDM3SFZ3OEcwemNDY3NNM1ZyOC1ZenVPNXk5dlN1T0hUM01HczVkZTl1TG10dnNxems3YlowTnV0MDhfcHNkbTFtc2pjcHVQQXpjMjV4T0NwdDgyWTBkeWwzTlBZdjl2UzNMbWwyZGExeXNpdXZyNnh1YmJLcWVURHVOcTR3T1BVazlLeHNPRzd5cTJmcmRISDdxX04zYkRPbk5yc3VkVE0yS19hMi1HeXE5M2x0YjY0dWNhX3FiWEd0NmZqeGFiZXZMSzgycGpHdUtfZ3Q4SzltSzNld2R5dnVxWGl0dEN2d2NhbHpkMngzOVRWc2VMYTVMQ2s0dG0zdDctdnY3cTR0Y20ydUstLXZxUzUxN1BJdTgyb3VkeTR0OXFxd09lWjJxM1dzdUM3MHRMWnplaXl0czNkdTdtOXU4LWRyZEhaM2FYZTF1S196czI1dnJpN3NzYS14YmJPcnFub3NNZlVzc0c3czZLMjJyTFJ1OUxWMmNqd3NiYkU0TF9CcmFqaGxxN1Y0dXU1MXNfaXI4M1N2cmUtdjhIR3NyWEIxcS1wNU1ESzBySER1YV9wc0s2ZTM2WGdzOWUzMWVQU3hPMjFyN3p3dGJhMXE5bW5wdDdWM2JIaDE5Nm4xdFh0cGRIRm1yblJyOXk1NExpMXlNeTRyODZjeHVlMjFON1d0OXZrMExtMzJkTEd3cnF1dmJ5eHZjR19xT1BDdjlXMXdyVGFudGE4cnVPM3VydVRwZDdFNHJfT3llTzRwZHJodlBDOHJyYXh4LWltNDhlYnQ5RFN1TUc5MUsyN3JOYTB1OGZVdGJtbjNxYkdxY0RjdUw3RXBMbld2ZUdsMGJuaHNkSGQ1Ynprc0xuTjViVzF2cWpObTduUTJlcW0xdFhncjl6TXRMM0N3YTdPdTdxM3hicXA1YmpOM3Iyd3g2dmJ1N21nM3FmWnVPU3Z5dUxadnQyN3I4Ymd2TFhCcDk2VnJ0WE81N2JXNGQtdHo5LVRydVM4azhqY3B0dTM0c2U5d05Xb3RkYWd5T1Myek5MY3YtM1UycmluM2RLMXg3RGp0Y19Ob2E3UDFkLWw0ZDdhcnRpMm5yamtwZVBCNGRHNXhkYXAyckhadE5pNzNkUGF4T0M3d2J6ZHg3QzJyLUtqdWRiUDQ3Q2syNzJ4dnJlcnBkWE81YmJadHBySTBhUGl3OV9admJYVnE5MnZzOVhqeE9pOXJyVzZ5OTZsNDhlYnJjX1d3TEhFMnE2NzNkeXhzYXphd0xESzQ1cklxYmpidWJxODRibk56Tnl1MkxIY3dOTGwxOFRld2EzRjhMdXV2clBRbEszVHotdThyTk8wd01LdW9MYk8xZWkxNUxhY3Y5U3YyN0Mzc0xYRXpxUGp1S1hhNGJ6d3ZLNjJzY2ZvcHVQSG03ZlEwcmpCdmRTdHU2eld0THZIMUxXM3pkNm14cW5BM0xpLXlPeTUxcjNocGRHNTRiSFIzZVc4NUxDNXplVzF0YjZvemVMRHB0NjhzTldfczdYR3F1SzVyLVN0dDlyWWxNYThydUszdXJfd3B0N0QzTEhrdXRXeDB0bmx2TjNBdGI3ZHY2LTNxOWFidWMzZTI2N1Z6dWEyMXVIZ3JkTEdrc0RrcTl2QnNyYXV2TktsdmRHZHh1TzIxODNad05yYTNNQzMwOXU5dXRtdXRjZXduTFhQemVXdXo5WGVwZVRGazhEWXBlYXh1cm0yeWVET3ZjM0V1Y3EzcnFmUnQ3bWwwck9wcjkycnByZk10ZUhuNnNPX3RaeWwwYm5oc2RIZDViemtzTG5ONWJXMXZxak5tN25RMmV5bTF0WGdyOXpNdEwzQ3dhN091N3EzeGJxcG03amQzcjJ3eDdPWXNlUzYxYkhTMmVXODNjQzF2dDJfcjdlcjF1UEV0c2l2dnI2c283Ylc0ZC10ejlfYXJ1UzhrOGpjcHR1NHJNdTl3LVRIMDliYnEtRE5xYVBrMU9QY29iblF0NWE2N2EzUXY3cWE1YlhiMnQ2dnlzU1lydGl5M0xEZDA5ck80YmU1emVhMXJybXcwWnV4NGNfaXJkSFo3YVhPNFpxdTJNbWp5OW1sNHJDM3JMNjIxS19CeFp6RzU3YlV6TmpBMnRMWXhLYmQ0YmFfdjdPMXhxNlpyZG5mMjdmZDA2LTF5c3UyenE3QXljYTNyNVc3eDl5dXNhemE4THpkdkxXdnF0SGVyOVBPbXJuTDI2NjV1OU80d0x6bXNyZTE1S3k2dDlxVDE3U3YycmU4dWV1eDFyeml3TEttNHJfTnE3blZxTWZscmNfVzBhX3EyOWpBcGRIZHZyaTNzclhLdUs2LXZxbTV0c3FsdHRpdnZNSFdzS21VdS1MV3NidmdwZUszcXFfcnI2VG0zOFhrd0w3QnNzZmtwZERPbzZmVDFzQ3Z1OU80d0t6VXRNQzAwclREM042aXg3RzAzNl9HdXBtdDJjM2FyZUcyMHFfZDA5ckU0THZCdmUyN3I3bTcxOTZuMXRYdHBjN2U0YWZPMmR1djFMMmF5OUMwM0xtLXVMbkYxYmV6elpiWDI2N2YwdEhBNWRYUnVLblQ0Y0dfcU9PMjJkQ2R0czdWNXJYaHotT3QxTUNUdC1HczRzQzR1N205enJfZXBlVEIwYmpSMDkyOThMRzJ6dUc3dWI2eHo1U3gxdEhrc2VIUDRxM1IyZTJsMGNpVndOaTQ2OFNfeDdXMHpiRHNzNnZlOEx6a3JMbS1zc2ZrdHRERm1ybk8xcnl4MHRxeXNOblZzN2VfNUsyM3ROaVV4cnl1NHJlNnc2cW0zc09WdTdmYzRiN2xzOEd0cXRia3A5RFJsS19QMDdURXMtT3V1TkhUdU1DX3Y1MnR6OS1TcnVTOGs4amNwdHU0dk0tOXdOV28zOEN2MWVYTjNiTzV2YjNINXEzVDBaT2wzTk8wdjdpenViNjRyNW1sNGQ3YnJ0WFA1YWJrdHB2SjFhdm13ZGFscnNQa3lkRzN1YVhTczZtdjNhdW10OHkwcmJqYXY2NmwwYXphMi1xeHZzZnVwZGl4M01EUzA5bk4zYS0xME4tX3ZhNncxWm1sM2REaHJkbmYyNjNlMDVlbDVMYWJ2OVN2N3JIZHM2X0E0TEhlc2EtcjY2LWs0LVMtM2JldnQ2M081TG5QMXBTdTA4dTR3Ynptc3JmTDVLeTR5ck9ZdHRuUWxxM1d0cUxEMmFUaXdkaXl0c1hOci1PX3Q5VG14T0MzcnEyNnp1UzEwY1dlcnMzU3NiREg0NjI0MUxXNXRzcWx0c2U3czduWHRMYTIwYS1ybkx5MzFMSzNwOTd3dk4yX3NMYXgydTI1Mk1lYXBjelR2Yks3M3NDdnE5TzR3TC10bjdiT3paeTUwOENpdU5tcjRMRGN1clM4MkxXdXphWEwzYVhmek5tMzNkN2tzYlRaMDhIS3diSzN2Nl9CdGJlNHRiZTN2Nl9RcnIyOTJhYTRscm5SMDdYQXY3ZmZ0NmVvMmE3a3VOSEExZFRTeE9LeHZjamx0TFctczlDY3RzN1Y1N1hoei1TMzBObXV0Y2UwdGRhc3RNSE9xSy1ac08zanFyaTltT1dtNUxMWndjN1ozYzNtc2E3STViZTF1YnZQbkszUjJmQ2x6dUhjcnRYaXFMblp0cHEzMGF6cnN0VFZ3YlRVcU9mQ3JOVGt6ZDJydGNHczBleW0yTTJZcGR2TnM3aV81SzIzM2JtdnRjcWx0cjI2MGNISHU3eTMwYnF4bWJPODJyMnZwT1BrdnQyM3I3ZXR6dVM1ejlhVXJ0UEx1TUc4NXJLM3BlU3N1TXF6bUxiWjBKU3QxcmFpdzltazRzSG9wcmJGemF2anY3ZlU1c1RndDY2dHVzN2t0ZEhGbnE3TjByR3czZU90dWRIVXVMREtyYUMzMHRYbHR0cTJrOFBacC1LODhLbTJ2TkN6N2EtazV0X0Y1TUMtd2JMSDVLWFF6cU9uMDliQXNMdlR1TURWdGJYR3Q2TzF5Ym1fdmNlenZMdkZ0cXFjdDlYa3FyZTAyTjY4OEsyMnRhM1I4S2JnelpTeDM5U3hzcnphd0stazQ3U3h0N2VacjlIVzRiblF4WlRBMktUbXdlWERzN3pPdGRlNHQ5cmR6ZWl1cnJXdngteXgyTWFhdHRmTnRjRGEycmlfNExXM3ZicXZyclhIckxYV3JMVEJ6cWl2bXJDMzQ2cTRyWmpscHVTeTJjSE8yZDNONXJHdXlPVzN0Ym03ejV5dDBkbnZwYzdoM2JqVTRyN0p2OHUxeHF1OXhzZXVzNm13dTlPMXdMelU1TTNkcTdYQnJOSHNwdGpObUtYYnpiTzR2LVN0dDkyNXI3WEtwYmE5dXRuQng3dTh0OUc2c1pxeTB0cTlyNlRqNUw3ZHQ2LTNyYzdrdWNfV2xLN1R5N2pCdk9heXQ2WGtyTGpIMnEzQjFkV1R6cTZ1NmJ1X3hwMjIyYjdpdHRHNDNMX2QwOXZFNEx1dXZPMjh0YjJwelotdXo5WGdzTGZqcmJpLXJhT200Yy1idDlXOG5zamFwZHU4NWMyMXdPQ2w0TGVuM3ZDODNiLXd0ckhhN2JuWXg1cWx6Tk85c3J2ZXdLLTcwN2pBdjYyZnRzN05uN25Ud0tLNDJhdmdzT3pRdEx6WXVkcTN0Nm5acjdmVTVjVGd0OEd1dXMzZXNlUFBsNmZVMHNDd3RPTzBzZHJlcnJtNnRKNjV6ZDZVcnRpMW5zalp0LUM1cUxXdHZlQ3YzTUt2MWQzRTRxMjl1YkxHNUxiYnlKdTJ6Tks0d01mVXRyZW4zcTJ2eE51MHdOdlNucy1xdE42dnl0cmJydFc5NWFia3N0bkJ6dG5kemVheHJzamx0N1c1dTgtY3JkSFo4S1hPNGQyNDFONi15Yl9IdGNhcnZjYkhyck9xcjlIVHRjQ19yWjYyMGJEWXc4emQ0YjNsdDdPODdMYTB0YlBmbHEzZTA5eXd0OVMxdDdxM3E2YmUxZHV4NUw2WHVkbXI3ckdud0xXMnphLXZ6NWpPNDduTDI5SzQ0ZFBjd2F6bDE3MjR1ZHV1NGRXVXR0blEyNjNUei1teDJiV2F5TnltNDhLbnU3bkU0SzNqcmRTODBhX2EydG5NM3EtNXhkNjdzcTI3M3BTdTFjX29wdUhQNDhIUjBibkd3SzJ1MHJPNHZkRzZxWi00dDk2OXI3ZV9tYTdZeGVIRDB0UFp2TjI0dnI3a3Y4R3RyODZmdHRiUDRiYk96ZUc1ME5ucXB0bThtTGZncHVHNXNzMnV2TjJwcjhXb3gtU3R6OWJrc09yYTByeTMyOWEzdjdfQnRiZTR0YmUzczkyN3Q5dTB3NlBqbE0td3JlWEF2OTJicmNfTjJyaTZxOXFfMkthdXpackg2N0hVeTlqQTVkWFp3YVRaM2NYS3ViZTl1cmV1dGNld3RjVzR1N25Qckx5NnhicTRsN3FyMUxXd3g5VGx6dUd6dWI2eng5MngyTW1hc2RfTXRiZTZ0OEcxdDdld3ZyNjg3TVc4MUxTdnBOdWp5TEM0N2EtLXlxTzIxcjNodHRHdzJNUE0zZUc5NWJlenZPeTJ0TFd6MzVTdDN0UGRzTGZVdGJlNnQ2cW0zdFhlc2VTLWw3blpxLTZ4dDdTMXRzMnYyYm1uMi1UUTNMeXZ0ckhHNkxiWTJaaXR6ZHlzdWNmYXJjQ18xYTIzdksybnNkYk9tN2JjdDV2STBhdm13Y3FwdDd6UXM5cXZ0NnpmdjZYUzZNWGVzN0t0dmRiZHJ0ZkhucWJmekxYQ3VOcTR3TlBVcmJ1ODFyUzd4OVNienF5NDdhLTM0ZDZ1MWREcnVkbXkyS19LMnVLLTVMdkJ2T1MwdWI2d3o1dTJ6czNrdWREWjZyRFYwYk8xeHN5MHpyYkd0czIzclptdjdkU3l0N3EzcXFiaHVOSzczZHZXdnVXM3diemR4TFd2cU5tVnI5SFc0OFNqNDY2NHZxeWl0dGJoMzYzU3hwTEE1S3Zid3NLMnJyelNwZWU3ck5Qa3plaXV0cjZxemVpMTQ4ZWNyY19XcmJERTI3U19wZEs0dUxYYXNiREg0NVBQc0s3bHNNclBuTGZTdy1XMjJyTFJ1OUxWMmNqd3NiYkU0TF9CcmFqaGxxN1Y0dXpFck5TMHI3ZTBwNmZWMmFlbDJMV2V5Tm1sNHNLM3U3WEl6Nl9uc0t6YTRyenNyclMxdGRmZHJlRExsS1hmekxXNHQ5N0FzTFRhcnJ1MzNMR3kwdHFteHFtOTRiRzMyWmV2MGNUaHVkREIwcmpSMHQzTjVjT3p4TjdGcmJhNzFkdkExZFd0dDlMSHZjR19xT1BDcjlXMXdLVGFudGE4cnVPM3V0bVhwZDdFNDhDMTB1akYzck95cmIzVzNhN1h4NTZtMzh5MXdyamF1TUN0MUsyN3JOYTB2TzNVbTg2c3VPMnZ0LUdhcnRYUTZyblpzdGl2eXRyaXZ1Uzd3YnprdExtLXNNX2p0czdObnJuUTJlcXcxZEd6dGNhbXRNNjJ4cmJOdDdIYnI3ZlVzcmVuM3ZDOTdiT3Z1YjNQNGFmWXphYWx6TnUwc2JlM3I3LTZ2TFhKdHJpdnZyNmt1ZGV6eUx2TnFMM1p1TWZhcXNEWXRxN05tc2Zyc2RUTDJNRGwxZG5CcE5uZHhjcXB0NzI2cjY2MXg2eTF4Yml2dWMtc3ZMckZ1cnphdU5IVXRhX0t0Wi0zMWJqY3dOUFQwc2psczdYSThMVzJ0YXZacUtYTzRaV3UxZUxydWRiUDRhWFJ2YU81MktfdnI2Nnd1Y1hWclpxMjBiRFl3OHpkNGIzbHQ3Tzg3TGEwdGJQZjNhM2UwOTZsNGNfanQ5RFZ3YmJIcTZfU3ZyNjZ4Ni16N2JDazQ3R3gydDdleHVDMHRjR3AxdDZ1MThhZXR0VGVzcmkxNUt5NHQ5cXR3TUt1bDYzVHo2ZXgyYldheU55bTVNQ252N25FNEtXM3paalIzS1hjMDlpXzI5TGN1YVhaMXJYS3VLNi12cVc1dHNxbHRzZTdxN25YdExhMjBhLXY0YnpkMUxLM3A5N3d2TjJfc0xheDJ1MjUyTWVhcGN6VHZiT3Izc0N2dnJpNXhyLXB0Y2EzbzdYYXJjREZ4cS16MzdEcDFiQzNyLVRkeE8yeHI2Mjl4LVd0MDlHbXB0elNycnpIM0xHeDR0ckFyN1RqdExIYTNwVFFyTFhodzh5MG1LN1Z2T2JBMWQyenpaYlgyNjdmMHRIQTVkWFJ1S25UNGNHX3VMWEd3cXEyeHJlcnVjWEt6N2ZPcnNDMnhiZTA0Y0cxMHJXNHVLdmVyN21uMnE3WXN0eXczZFBhenVHM3VjM210YTY1c05HYXNlSFA1YTNSMmU2dnplR3d2cjY0dnRxenRyM0ZwN1Ryc2F2ZXZhX2psLVcyMmJMWXdNclIyZERmdTcyOTVidXpyYmZRbXEzWjM5MnQzdFBjcGVIUG02M1V3S2E0NGF2ZHU4cXhzcmJWci0teHBPUGt2dDIzcjdldHp1UzV6OWFVcnRQTHVNQzg1ckszenNXdHZzcXZyc2JDcnE3T3NMYkYwYS1zNHNEVjFiTEFwTnJvelBDdHQ3V3QwZDJsNE02YXRjM0t1TG0xMnJHdngtT3R1S3ZVdUxHMzFKdllyYlRsd05hcDNiSFd2LUs3dXFYaXR0Q3Z3Y1dWMmQ2dTA5X2h3LUxVMkxDazJ1SzN2c1BCdGI2c3VjYV9xZVBDcE5LMHc2YmVvc2V4dE4tdjNLcVpyZG5OMjdiZHFhX0ZxTWZrcmNfVzVMRHEydEs4dDl2V3Q3LV93Ylczd0xXM3Q3T3Z2N3JXdGRxcXhiZk9ycXptd2J6bXI3ZTR2WmF1NUxqUndOWFUwc1Rpc2IzSTViUzF2clBRNDhESzJyakE3ZFMydDdxM2w2WGUxdUcxMHJTZXdOS3I0S19Leks2OTFMbmxzTGZVNWM3aHM3bS1zOGZkc2RqSm1ySGZ6TFc1dDk3QXI3ZmRzTDYtdUw3SnY2VzF4cXU5eHNldXQtNnc0ZE8xd2RMVTVNM2RxN1hCck5Ic3B0ak5tS1hiemJPNHYtU3R0OXJZcnFfS3JaLXQwZG1ucHVHOGxNUGtyZUN4djlIQnRNMjQzN0drM3Q3RzRMUzF3YW5XM3E3WHhwNjIxTjZ5dUxYa3JMamd1NjdHd3FxdXZieTF2ZEt6dGIzV3NxN2p3clRhdGItMzFPYkU0TGV1cmJyTzVMWFJ4WjZ1emRLeHNNZmpyYmlyMUxpd3lxMmZ0OUxWNTdiYXRwUEQyYWZqdS1DbHRyelFyLXV2cE9iZnhlVEF2c0d5eC1TbDBNNmpwOVBXd0xEUjA3akIwdFMwd0tUU3RNT20zcUxIc2JUZnI5eXU0YTNaelpTM3ROamV2UEN0dHJXdDBmQ200TTJVc2RfVXNiSzgyc0N2eXVPMHNiZTNtS19SMXB5NTBNV1V3TmlrNThEVnY3Tzh6cm10enFqTjNMYlh6ZEczMzlUZ3ZLelMyY2JDdXJiR3Q3T2V0ZUhQNUszUjJkMmw0YjJheDlLajU3ak90N0swNExTdXpwekg1NmJmek5uQjN0cmN3YTNUMHNHX3Q3WEJ5cTJicmRIWjdhWE80ZHl1Mk1tank5bWw0Nl9Odkw2MjFLX3JyNnZUNk0zbHJiVy1xc1hrdWRMUm9xYlUwckt2eHFhMHZjSzlsSzNlMDl1bDRjX2tyZFRBcHJqaHE5Mjc0TUd5dHRXdndjV1YxdU9uek5iU3VkM2IyTVNqNHRPLXZyaTV4ci0zczcyNHVkdTZ0OXF0d2FfVms4NnVydW03MWF5Y3R0bS00cl9OcTduVnFNZmxyY19XMGFfcTI5akFwZEhkdnJpX3NyWEt2Sk91MWNfbXB1SFBuN2ZWdko3STJxWGN1OVhKdGNEZ3BiYk5tTkh2cGN6ZTA3amg1LUhFck5QWnRiZXN2cmUtcjhHMXZxam53cnpVdE1DazBwcmFxN2pwc05Xem5LWGR2dUN0M01MUnQ5clgwN3p3c2JiRTRMX0JycmpWbWJIaDEtQ3pyTnJBcjhyanRMR2szcFRRckxYaHc4eThtYTdXc055OHJyZlBzNmUxeWJTNXE5RzIzS2JjdC1LbHZkR2R4dU8yMTgzWndOcmEzTUMzMDl1OXVzT3V0Y2U0dGNXNHAtZTZ0ZHF4cjdmams4LXdydVd3NExIanQ5TEQ1c0RXeTY3Um5jbmpzZF9NMmJmZDN1U3dwT1hVdnI2ODdMbld6NXlsenRicnNkVFp3YlctcExuWHM3YTkxcWVyNU1QTTNybXcxYl9mcjdQVjQ4VG92YTYxdXN2ZXBlUEhtNjNQMXNDeHhOcXV1OGZjc2JHX3M2cWx6dDZlcDlIQWxNSFVyT1BEM01DdnZkU281Y0N2dDkyM3BlVGN4ZkN6cnI2MXlOMnQxY2Vpc2RUTHRNR18xYlhBemJ1NXhjcWx0NzI2czY3R3U3MjkxYWlyNkxtbDJxNnZ0LVBkeGVTdHVhNjl4LVczMU0yZXR0WE1yYnk4MXJTNzdkUzF0N3EzcTZYTzRaYXUyTW1qeTltbDQ2X2R3TDYyMUxQdnNhdlQ2TTNscmJXLXFzWGt1ZExSb3FiVTByS3d3OVd6dDdfa3JiZkhzWmlsNGMtZXJkVEFwcmpocTkyNzhNV3l0dFd2N2EtbnROLXhwTjdleHVDMHRjR3AxdDZ1MThhZXR0VGVzcmkxNUt5NDNkcXR3S19WcmJlNTFLTFNzYTNod05peW5yYk93LWExNUxMYXQ4M2Qwcnp0dUxYTTNyTzV0cW5WbUtYaDN0MnUxY19tc09EUHRzZTd3N25YdExhMjBhLXY1TDIzMUxLM3VyZXFwZEhFMDdqUjV1TFE1Ykcxdk4yOHZxLXYyYXVsMWM3bndxelV0TUdrMHJURHB0Nml4N0cwMzZfY3NwNnQyc0hSczdhcHk2dTVwZEt6cWFfa3B1R3IzYnk2cmJMSG5jM3ZwY3piMkxIYTN0SzZwOXJaeWJiSXI3Ni1xTG5Hdjd2aHVhWGtyTGpkMnBQWHRLX2F0OUsxNnJIV3ZPTEFzcWJpdjgycnVkV294LVd0ejliUnItcmIyTUNsMGQyLXVMLXl0Y3E4cnI2LXBibTJ5cTIyMkstOHdkYXdyWk83MHRheHU4ZlU1Y1RndDhHdHF0bmZydGZhbzduVXpMU3Z0N3ktdDc2enFLWFZ6dWJBMWN1MXhyZWp0ZHF0d01YR3I3T1lyLW5WdmJUbnRjcXp0cW5McTdtbDByT3ByOTJzdHF2THQ3bXQxYWZacS0td3A4UzF4NVhSM2FfUDA5akQyZVBTdWF2UzNjYV95N085dUwyU3J1SFYyOERZMEs2OXZNZTkwck8xdmRheXJwdkJ0TnExdjdmVTVzVGd0NjZ0dXM3a3RkSEZucTdOMHJHd3gtT3R1S3ZVdUxES3JhQzMwdFdpdHRxMms4UFpwLU84dXIyMnZOQ3Z3Y1dWMmQ2dTA5X2h3LUxVMkxDazJ1SzN2c1BCdGI2b3VjYV9xZVBDcE5LMHc3YmVvc2V4dE4tdjNMYWNyZG5OMjdlM3FkdXU0S1cyelpqUjc2YmMwdEs3N2R6VnNxelo1YlczeUxXM3Q3ZXZ2N3FzdGNtMjFxX1BzclhCMXEtX21MbWw1S200eDlyZHplaXVycld2eC15eDJNYWF0dGZOdGNHMDJyaV80TFczdmJxejNMSEUyN1NfeTlLZXo2cTAzcV9neEppdTFiM2xyLUNsdHRlWnplZTIxY3pSdS1MVzJMeTMwOXE5dXRuQnRiZkRsNjdWNHVxNTFzX2hwZEc5bzduWXItLXd2cVM1eGRXeG03YlJzTmpEek4zaHZlVzNzN3pzdHJTMXM5LVVyZDdUM2FYaHotS3QwZG1xcHVHOGxNUGtyZUN5djZfQnRNMjR0Y2VWMGQydno5UFl3OW5qMHJtcjB0M0d2OE96dmJpNXJiN0tyOXpDcjlXdHQ2blVvdEt4cmVIQTJMcmt0czdENTctNnBlTzNxYUxhcGVHNTJMX0wwZDNGM3JleXZQREVycmF2ejUtbTRjX2t3cWphdU1EQXJaaXgxdEhpc2VTMm03X1VyLS13dDhPd3ZkUzQ2TU9zMU9TODNiUy1yN0hSOEtYWHhwNjIxTXkwd2JUU3RNT20zcnl3dk5xeXI3UFZtYzYwdnRxMzNiMlVwZUc5NHEzVXZPU3cydG5UeVBDNXNyN2x1OEd0cU43a3A4N1ozYnFuMjdURHRyeVlydFhPNWJiWnlKaV8wclhidWNxX3JzWFlwcTdObXNmcnNkVEwyTURsMWRuQnBObmR4Y3ExdDcyNnM2NjF4N0Rqd2JYU3VMaWwycGZHdkwzYXVOUzVvS2JodmVUQnFwN2x0dHF5MGJ2UzFkbkk4TEcyeE9DX3dhMm80WmF1MWVMcnVkYlA0cVhPMXFpbjJNQ210OWlrNThHX3g3WEZ6YWZodzZtdjU3Q3MydUs4N0s2MHRiWFgzYTNneTVTbDM4eTF0N2Zld0xDMDJxNjd4OXl4c2RMYXBzYXB2ZUd4emNPWXI5SEUzc1NtMnFfT25NYm50dFRlMXJmYjVOQzV0OW5TeHNLcXJyMjhwYjNCdjZpMXhzS3F0dGVydk1IVnVxMmR1YmZlcXEtMDItVE0zcXU1dHF2TjRhWGoxcE91MDh5NHNlM1V0Y0c3dTduR3dLbXV3Yi1udGRLLXRyN05xcmVvcjZUbXJMaXI1LTNRNWEyMXJhck83YWZYMGFhbDA4dTR3YnpVdE1EYTByVERwdDY4c2F6YW1NYTRyLUMzMk0zYnJkN0IzS19neTdiTm1OSHZwdHpTMHJ2dDNOV3lyTm5sdGJmSXRiZTN1Ni1fdXF5MXliYThyOC15dGNIV3I3LWF0OHZrcWJqS3M1ZTIzTFBSdDhfVDRjamxzTFhONkxhMnZxalZuN1hoei1TdDBkbmJwZDdXNGJYU3RKN0EwcXZnc09EQXJyM1VxZVd3dXFYZ3dhamE2TTNtcmE2NXNzbmtzZVBIbTYzUDFzQ3d0T2F2dU5IbnZjT19yWi1senRhbHA5akFwcmZZcE9mQjFiVzF4YzJudGRtWDBldW0xTkxXci1uVjE3aXY0OUs5eDlPdnRjcXRuNjNSMmZDbTN0WGJzZVMtbDduWnEtLXd6Y2kxdWR6Unk3V3ByTkdfcGJUTHRLM0d1ZGF2djVxNHktVGN4ZkN6cnI2MXlOMnQxY2Vpc2RUTHRNR18xYlhBemJ1NXhjcWx0NzI2dTY3R3U3MjkxYWlyb0xuYjJxNnZ0LVBkeGVTdHVhNjl4LVczMU0yZXR0WE1yYnk4MXJTN3Q5UzF0N3EzcTZYTzRacXUyTW1qeTltbDQ3RE4wcjYyMUtfQnhaekc1N2JVek5qQTJ0TFl4S2JkNGJhX3Y3TzF4ckswdmNLMXJyM0h2YV9HdnJhLXphcTNxTExFMnF1N3lyV2JwOW00NUtfSzR0bS0zYnV2eHVDOHRjR24zcFd1MWM3bnR0Ymg0TGZPMzYyLXlxLXUxN2EzdHMyc3JhVzdyTk94d01HWjRyYlJ1TnlfM2RQYnhPQzdycnp0dkxXOXFjM211TXZhc2EtMzQ2MjRxOVM0c0xmVW05aXR0T1hBMXNmYnNkYV80Ykhrc3RtM3pkM2x2TjNEc01Ya3lMN0JzTS1icGM3VzdMS3Izc0N2cTlPNHdLelVtdGVwck9IRHo5SHJwdGJEMzZYZ3M5ZTMxZVBTeE8yMXI3end0YmExcTltbnB0N1YyN0hoMTkteDFkWEJ0YmZFdGNpcndMZlBxclNkdzluanE3aXRsLVcyMmNUV3Q4dmowY1h3dDY3TjZMYXV0YTNQbzdIV3p1UEJyOVcxd0tUYXVNREgxSnpPckxqYXI5M09tclhQdS1XdTByalZyOTNpMHNYa3NibTk4TFcydjZ6Vm43Ylh6OXF4MXRIaXUtRFB0cjI2dThIR3E4aTR6cTdBcHNTODFMR3ZwcF9xcDlpODVLX1IwdDNONWJHMXpkMnp0Y0dxMmFPbTF0WGlwZDNRNEszWjM1V3Q0YnFVdC1TbDVMamd4OEcxM2FfZHZiZmM0YjdsczhHdHF0YmtwOURSbEtfUDA3VER5ZU91dXF2VHVNQzg1ckszcGVTU3o3eTAyc0RZeUphdDA3M3BzZG14Mk1EVjFOck4zYmU1elBDMXQ3V3IyWmlsM3Ria3Y3WFN1TGlsMnJHd3gtT1R6N0N1NWJEZ3g1LTMwc1BsdjlhbHJ0R2R5ZU94Mzh6WnQ5M2U1TENrNWRTLXZyenN1ZGJQNDdEYTI3Mnh1OTdBcjZ2VG50ZXhydUhBemNXZnVkREg2N0NzMnVLODdLNjB0YlhYM2EzZ3k1U2wzOHkxdU0zZXdMRzAycTY3eXJXY3A5YlY3YVhSeFpxNTBhX2R1NnFzdGNqTXdKYTMxTXE1MXAzWjRhM04zTkM0N2RyUndhX1UwcjI4dWIzQnY3QzF4c0ttdHNhM3pibld2cmFfemFxM2w2X0UyN0dfdUt1aXJ0SzQxYV9kNHRMRjVMRzV2ZkMxdHItczFlYkEwOVN0dkt6V3RMdktyWi10MGRudHBkSElsY0RZdU96RnI2MjF0TTIwcDdEVTJjSEZuTWJudHRUTTJNRGEwdGpFcHQzaHRyX1ZzN1hHc3VHdDJkX2FyZDdUM3FYa3RwdV8xS192c3JlM3I4RGdyZHl4ck5yd3ZOMjh0YS1xMGQ2djA4NmF1Y3ZicnJxcjA3akF2OHV6dmJpNTI3ckgycTNBcjlXVHpxNnU2YnZWeXBxMjJiN2l0dEc0M0xfZDA5dkU0THV1dk8yOHRiMnB6WjZ1ejlYaHBlSGUycTdWei1XbTVMYWJ5ZFdyNThLd3VhN0ExYlBmdTdmVTVjVGd0OEd0cXRuZnJ0ZmFvN25VekxTd3ROdTlzZUhld0stLXJLSzIxcy1jdHRHMG1zdlRyLXV5cjhPenROeXE0cm12NU4zRTdiR3ZyYjNINWEzVDBhYW0zTkt1dThmY3NiSFZ1OEcxdDdpMXQ3ZTdyOUN1dmIzWnByeVl1ZUhUdGNDczV1TEUzcjJ0dHIzTjNiYmJ5Sk90MGN5OHUtTFR0TURsMWJYQXBOcTR2N2ZVbk02c3VOcXYzZEtldGMtNzZMZk9xN0xGcU5iY3J0UE0zTER0MU5uQ3FObmR4c0M1cnNHX3M3WEJ5cW5rdWFmZXdLLTA1cFhQc01IcXc5WExuNlhPeE91eDFOWEJ4WnpHNTdiVXpOakEydExZeEtiZDRiYV92N08xeHFhMHZjSzFycjNIejZfR3ZyYS16YXEzcTdDMDJxdTd0OXpodnVXendhMnExdVNuME5HVXI4X1R0TVN6NDY2NHU5TzR3TC1fbmEzUDM5cXU1THlUeU55bTNMbThxYjNBMWFqaHdMS200TUNrMnVqTThLMjN0YTNSM2FYZ3pwcTF6Y3E0dWJYYXNhX2Q0NjI0dTlTNHNjZlVtOWl0dE9YQTFzX2NzZGFfNHJIa3N0bTN6ZDNsdk4zRHNNWGt5TDdCc01faXI4cmJ2Yks3M3NDdnZxeWp0dGJQNGJiUnRKckwwNl9yc3ItM3M3VGNxdUMzc3JXdXphWEwzYVhmek5tMzNkN2tzYlRaMDhIS3NlQ24xdFdwcGM3ZTRhZk8yZHV2MUwyYXk5QzAzYnEtdExuRjFidmZyZExDMExqZDJkTE42TEt1eE9LMXZibXd6cHUyMmREanRzN1Y1cl9nejdlOXVzZXV4cnU5dmRXb3E2TzV0ZHF1cjhxMDJyaXRtT1dtNUxMWndjN1ozYzNtc2E3STViZTF1YnZQbkszUjJlLWx6dUhkcnRYaTZyblp0cHEzMGF6c3M3N0h3YlRVcUxuV25jZmp0c3pLMk1QYzN1Q3hyTm5YdGNhNnRMM0N1YTY5eDYydnRjcTV0czZ1d01uR3Q3T1p2TzNjcnJHX3EtMnZwcWZocDlHODBybk4ydG5RM01DdnhlUzB1YjZ3NFptdHo5X2J1YmZhcmNEQ3JwZXQwOF9xc2RtMW1zamNwdVRDdDlHNXhPQ2w0YmVuM3QyODdiUzF2YXZGNks3UnpaZWwzOXV0dWJ2VXVMQzMxTFhCcU5xNHdOUFVrOUt4c09HNzRNLWdyZEhIN2FYUnhOTzQwZWJpME9XeHRiemR2TDZ2cjltbnBkWE81N2JXei1LMnpzM2t1ZFBBb3JqWnEtS3Z0cWEwdk5pNXJzMmx5OTJsMzh6WnQ5M2U1TEcwMmRQQnlzR3l0Ny12d2JXM3VMVzN0N2V2MEs2OXZkbW13TnU0dTlPMXdMLTMzN2VucU5tdTVMalJ3TlhVMHNUaXNiM0k1YlMxdnJQUW5MYk8xZWZBdDlTMnQ3cTNsNlhlMXB5MTByU2V3TktyNGEtNnZLNjkxS1c1eHFqSDVMZlEwdHpBNDlUUnZLelYyY0hLdGJhOXVyZW1wYzdoM2JqVTNyN0p2NlcxeHF1OXhzZXV1LTJ2NGRPMXdLNlk0YmJSc05qRHpOM2h2ZVczczd6c3RyUzFzOS1VcmQ3VDI2WGh6LU8zME5YQnRzZlJyOUstdnJySHI3ZnRzS1Rqc2JHazN0N0c0TFMxd2FuVzNxN1h4cDYyMU42eXVMWGtyTGkzMnEzQXI5V3R1S25Vb3RLeHJlSEE2S2FjdHM3RDViWGtzdHEzemQzU3ZPMjR0Y3plczdtMnFkV1lwZUhlM0s3VnotYW00Yy1ndDlXOG5zamFwZDI3cjctMXdPQ3B0czJZMGUtbHpON1R1T0huNGNTczA5bTF0OEMtdDc2M3BxWFZ6dWJBMWN1MXhyZkp0ZHF0d01YR3I3ZmZzT25Wc0xldjVOM0U3Ykd2cmIzSDVhM1QwYWFtM05LdXZNZmNzYkhpMnNDdnBPTzBzZHJlbE5Dc3RlSEQzTFNZcnRXODVzRFYzYlBObHRmYnJ0X1MwY0RsMWRHNHFkUGh3Yi00dGNiQ3FyYkd0Nl9ud2NmVXRyZmQzcFBHdWJYaHY5NmpvNjdQdzktdnVyVGF0OVNsdWNhb3gtUzMwTkxjd09QVTBieXMxZG5CeXFtMnZicXZ3YlczdDdDLXZyeS0yck8ydmNXbnVPdXhxOTY5cnI2MG9yYlpzdGpBeXRIWjBOLTd2YjNsdTdPdHQ5RGdyZG5mMnEzZTA5eWw0Y19pcmRUQXByamhxOTY3eXJHeXR0V3J3Y1dWMXVPbnpOYlN1ZDNiMk1TajR0Ty12cmk1eHJfRHM3MjR1YTIteXF1dTE3YTN0czJzc2VxNzB0T3h3TUt1bjdiUnVOeV8zZFBieE9DN3JyenR2TFc5cWMyZnJzX1YzNlhoM3RxdTFjLWlwdVMybThuVnEtakF3TEd1d05XcjRidTZwZUMzcDk3d3ZOMl9zTGF4MnUyNTJNZWFwY3pUdmJLNzNzQ3Y0ZE80d0x6VXRNRzAwcHJhcTdqcHNPV3ZtS1hkdnVHMzJOdXV6YVhMM2FYZnpObTMzZDdrc2JUWjA4SEtzZUNuMXRXb3BjN2U0YWZPMmR1djFMMmF5OUMwM3JpLXVMbkYxY3ZmcmRMQzBMamQyZExONkxLdXhPSzF2Ym13enB1MjJkRGp0czdWNWJYaHo1LXQxTUNUdC1HczVMLTR1N205enFfZXI3cTAyTGlyMU9pOThLMjJ2NjdONkxiWng1T3gxTTYwdk1mVXRiZk4zc0N2dDctWnJ0WGk2N25adHBxMzBhenRzYjdSd2JUVXFPUEFyTlRremQycnRjR3MwZXltMk0yWXBkdk5zN2lfNUsyMzZ0aXVyOGZVdGJqTjNxYkh1YlRidV9DeG02Zld3LTZ2emRxMXg1WFIzYV9QMDlqRDJlUFN1YXZTM2NhX3k3Tzl1TUd0dnNxdnJzYkN6SzdPc0xiRjBhLXc0c0tfMWJMQXQ3T2l0ZVN5MnJmTjNkSzg3Ymkxek42enViYXAxWmlsNGQ3YnJ0WFA1YWJoei1TMzFieWV5TnFsM2J2VnA3WEE0S25pdDZxdjY2LWs1dC0zMGJTd1BLAQIUABQAAAAAAAAAIQDEUmwVoFEAAKBRAAAMAAAAAAAAAAAAAAC2gQAAAABOZXUuaWNwcmVzZXRQSwUGAAAAAAEAAQA6AAAAylEAAAAA"}};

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
function createPreset(typ, name) {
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
function readSettings(amp) {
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

function writeSettings(amp, preset, { withMutes = false } = {}) {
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
function readBypassedBands(amp) {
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

return { TEMPLATES, createPreset, readSettings, writeSettings, readBypassedBands };
})();
const module8 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Questions before something gets louder, like in programm/ampcontrol/protocol/transfer_risks.py.

const {
  conjugate,
  decibelsOf,
  magnitude,
  multiply,
  rotation,
  scale,
} = module9;
const { channelGain, feedingInputs, filterResponse } = module10;
const { copy } = module7;
const { TEMPLATES } = module11;

const LOUDER_LIMIT_DB = 6.01;
/** Below this difference the change is the same at all frequencies. */
const FLAT_DB = 0.1;
/** From 5 Hz to 20 kHz, 12 per octave. */
const TEST_FREQUENCIES = [...Array.from({ length: 144 }, (_, i) => 5 * 2 ** (i / 12)), 20000];
/** Bandwidth of a third of an octave, relative to its center. */
const SMOOTHING = 2 ** (1 / 6) - 2 ** (-1 / 6);
const MAX_COHERENCE = 0.99;
const REFINED_PEAKS = 4;
/** More than this is only possible if the output had no input before. */
const FROM_SILENCE_DB = 100;
const SAME_FREQUENCY = 1.01;
const QUARTER_OCTAVE = 2 ** 0.25;
const LABELS = { CVR: '1234', IPD: 'AB' };
const LOUDER_ERROR = 'LAUTER|';
const EMPTY_PRESET =
  'Das Preset ist leer: kein Hochpass, keine Trennung, Limiter nicht eingestellt';

const describeHertz = (f) =>
  f < 1000 ? Math.round(f) + ' Hz' : (f / 1000).toFixed(1).replace('.', ',') + ' kHz';

// ---------- Level, like in programm/ampcontrol/formats/comparison.py ----------

/** Signals of the inputs at the mixer, for the same signal on all of them. */
function signalsAt(preset, index, f) {
  const { mix } = preset.kanaele[index];
  // Analog and AES carry the same signal
  const ipdInputs = [0, 1].filter((number) => mix[number].an || mix[number + 2].an);
  return feedingInputs(preset, index).map(({ input, factor }, i) => {
    const { ein: settings } = preset.kanaele[input];
    // The IPD has its input EQ behind the mixer, so it belongs to the level of the output
    return preset.amp === 'IPD'
      ? { way: ipdInputs[i], response: [factor, 0], delay: 0 }
      : {
          way: input,
          response: scale(filterResponse(settings, f, 'CVR'), factor),
          delay: settings.delay,
        };
  });
}

/** Two inputs with different delay cancel each other, averaged over a third of an octave. */
function powerOfSum(signals, f) {
  let power = 0;
  signals.forEach(({ response, delay }, i) => {
    power += magnitude(response) ** 2;
    for (const other of signals.slice(0, i)) {
      const periods = (f * (delay - other.delay)) / 1000;
      const x = Math.PI * periods * SMOOTHING;
      const coherence = MAX_COHERENCE * (x ? Math.sin(x) / x : 1);
      const product = multiply(response, conjugate(other.response));
      power += 2 * coherence * multiply(product, rotation(-2 * Math.PI * periods))[0];
    }
  });
  return Math.max(0, power);
}

/** Level in dB for the same signal on all inputs, and for each input alone. */
function levelsAt(preset, index, f) {
  const { amp, kanaele: channels } = preset;
  const channel = channels[index];
  const signals = signalsAt(preset, index, f);
  let own = channelGain(channel, amp) + decibelsOf(filterResponse(channel, f, amp));
  if (amp === 'IPD') {
    own += decibelsOf(filterResponse(channel.ein, f, amp));
  }
  const together = own + decibelsOf([Math.sqrt(powerOfSum(signals, f)), 0]);
  const alone = signals.map(({ way, response }) => [way, own + decibelsOf(response)]);
  return { together, alone: new Map(alone) };
}

function increaseAt(before, after, index, f) {
  const old = levelsAt(before, index, f);
  const current = levelsAt(after, index, f);
  const alone = [...current.alone].map(
    ([way, level]) => level - (old.alone.get(way) ?? old.together),
  );
  return Math.max(current.together - old.together, ...alone);
}

const activeBands = ({ eq }) => eq.filter((band) => band.an).map((band) => band.hz);

/** Where narrow filters have their peak, so that they are not missed. */
const filterFrequencies = (preset) =>
  preset.kanaele
    .flatMap((channel) => [...activeBands(channel), ...activeBands(channel.ein)])
    .filter((f) => f >= 5 && f <= 20000);

/** The highest local peaks. Between the test frequencies they can be still higher. */
const findPeaks = (rated) =>
  rated
    .filter(({ change }, i) =>
      rated.slice(Math.max(0, i - 1), i + 2).every((r) => r.change <= change),
    )
    .sort((a, b) => b.change - a.change)
    .slice(0, REFINED_PEAKS);

const frequenciesAround = (f) =>
  Array.from({ length: 15 }, (_, i) => Math.min(20000, f * 2 ** ((i - 7) / 96)));

/** For example "wird 9 dB lauter (bei 80 Hz)", or ''. */
function describeLouder(before, after, index) {
  const rate = (frequencies) =>
    frequencies.map((f) => ({ f, change: increaseAt(before, after, index, f) }));
  const centers = [before, after].flatMap(filterFrequencies);
  const rated = rate([...TEST_FREQUENCIES, ...centers].sort((a, b) => a - b));
  const refined = rate(findPeaks(rated).flatMap(({ f }) => frequenciesAround(f)));
  const { f: loudest, change: largest } = [...rated, ...refined].reduce((a, b) =>
    b.change > a.change ? b : a,
  );
  if (largest <= LOUDER_LIMIT_DB) {
    return '';
  }
  if (largest > FROM_SILENCE_DB) {
    return 'bekommt jetzt ein Signal, vorher war kein Eingang gewählt';
  }
  const isFlat = largest - Math.min(...rated.map(({ change }) => change)) <= FLAT_DB;
  const where = isFlat ? '' : ` (bei ${describeHertz(loudest)})`;
  return `wird ${Math.round(largest)} dB lauter${where}`;
}

// ---------- Crossovers ----------

/** A missing high pass is told in words, so the level is compared without crossovers. */
function withoutCrossovers(preset) {
  const result = copy(preset);
  for (const channel of result.kanaele) {
    for (const side of [channel, channel.ein]) {
      side.hp.an = side.lp.an = false;
    }
  }
  return result;
}

const highPass = ({ hp }) => (hp.an && hp.hz > 20 ? hp.hz : 0);
const lowPass = ({ lp }) => (lp.an && lp.hz < 19900 ? lp.hz : Infinity);

function inputsOfOutput({ amp, kanaele: channels }, index) {
  const used = [...channels.keys()].filter((i) => channels[index].mix[i].an);
  const inputs = amp === 'IPD' || !used.length ? [index] : used;
  return inputs.map((i) => channels[i].ein);
}

function describeHighPass(before, after, index) {
  const [old, current] = [before, after].map((preset) => {
    const inputs = inputsOfOutput(preset, index).map(highPass);
    return Math.max(highPass(preset.kanaele[index]), Math.min(...inputs));
  });
  if (current * SAME_FREQUENCY >= old) {
    return '';
  }
  return current
    ? `Hochpass nur noch ${describeHertz(current)} statt ${describeHertz(old)}`
    : `Hochpass ${describeHertz(old)} fällt weg`;
}

function describeLowPass(before, after, index) {
  const [old, current] = [before, after].map((preset) => {
    const inputs = inputsOfOutput(preset, index).map(lowPass);
    return Math.min(lowPass(preset.kanaele[index]), Math.max(...inputs));
  });
  if (current <= old * QUARTER_OCTAVE) {
    return '';
  }
  return current === Infinity
    ? `Tiefpass ${describeHertz(old)} fällt weg`
    : `Tiefpass erst bei ${describeHertz(current)} statt ${describeHertz(old)}`;
}

// ---------- Whole preset ----------

/** Nobody has set anything yet, apart from names and mutes. */
function isEmpty({ amp, kanaele: channels }) {
  const settings = (channel) => JSON.stringify({ ...channel, name: '', offen: true });
  return channels.every((channel, i) => settings(channel) === settings(TEMPLATES[amp].kanaele[i]));
}

/** One line for each channel with a risk. `opened`: which outputs will be open afterwards. */
function findRisks(before, after, opened) {
  const risks = opened.some(Boolean) && isEmpty(after) ? [EMPTY_PRESET] : [];
  opened.forEach((isOpen, i) => {
    const texts = [
      describeLouder(withoutCrossovers(before), withoutCrossovers(after), i),
      describeHighPass(before, after, i),
      describeLowPass(before, after, i),
    ].filter(Boolean);
    if (isOpen && texts.length) {
      risks.push(`Kanal ${LABELS[after.amp][i]}: ${texts.join(', ')}`);
    }
  });
  return risks;
}

return { LOUDER_ERROR, describeLouder, findRisks };
})();
const module5 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The live connection of the setup page to one of the example amplifiers.

const { updateReadings } = module6;
const { copy, findAmpByIp } = module7;
const { describeLouder, LOUDER_ERROR } = module8;
const { readSettings, writeSettings } = module11;

const NOT_CONNECTED = 'Live ist beendet';

/** { amp, revision, sent, original } or null */
let connection = null;

const isLive = (ip) => connection?.amp.ip === ip;

function requireConnection() {
  if (!connection) {
    throw Error(NOT_CONNECTED);
  }
}

function readLiveDocument() {
  requireConnection();
  const { amp, revision, original } = connection;
  return {
    nr: revision,
    preset: 1,
    doc: copy(readSettings(amp)),
    anfang: original,
    ip: amp.ip,
    name: amp.name,
    sicherung: 'Beispiel',
    vorher_geaendert: false,
  };
}

function startLive({ ip }) {
  const amp = findAmpByIp(ip);
  if (amp.standby) {
    throw Error('Die Endstufe ist im Standby');
  }
  const original = copy(readSettings(amp));
  connection = { amp, revision: 1, sent: JSON.stringify(original), original };
  return readLiveDocument();
}

function endLive() {
  connection = null;
}

// ---------- Changes ----------

function writeLive({ preset, ja: isConfirmed }) {
  requireConnection();
  const { amp } = connection;
  if (!isConfirmed) {
    const before = readSettings(amp);
    const louder = preset.kanaele
      .map((_, i) => [i + 1, describeLouder(before, preset, i)])
      .filter(([, text]) => text)
      .map(([number, text]) => `Kanal ${number} ${text}`);
    if (louder.length) {
      throw Error(LOUDER_ERROR + louder.join('\n'));
    }
  }
  writeSettings(amp, preset, { withMutes: true });
  connection.sent = JSON.stringify(readSettings(amp));
  connection.revision += 1;
  return { nr: connection.revision };
}

// ---------- Regular poll ----------

function readLiveStatus() {
  if (!connection) {
    return { aktiv: false };
  }
  updateReadings();
  const { amp } = connection;
  const current = JSON.stringify(readSettings(amp));
  if (current !== connection.sent) {
    connection.sent = current;
    connection.revision += 1; // Changed in the overview meanwhile
  }
  const readings = amp.mess;
  return {
    aktiv: true,
    ip: amp.ip,
    nr: connection.revision,
    preset: 1,
    alter: 0,
    fehler: '',
    mess: {
      netzteil_c: 44,
      eingang_v: readings.ein,
      ausgang_v: readings.aus,
      ausgang_a: readings.aus.map((volts) => volts / 8),
      begrenzung_db: readings.red,
      temperatur_c: readings.temp,
      zustand: readings.aus.map(() => 'normal'),
    },
  };
}

return { isLive, readLiveDocument, startLive, endLive, writeLive, readLiveStatus };
})();
const module12 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Standby and power-on of the example amplifiers.

const { log } = module7;

function setPower(amp, isOn) {
  if (isOn === !amp.standby) {
    return;
  }
  const mutes = amp.sub.map((_, i) => 'mute/' + i);
  if (isOn) {
    amp.sim.mutesBeforeStandby.forEach((mute, i) => (amp.ist[mutes[i]] = mute));
    amp.oeffnet = [];
  } else {
    const before = mutes.map((name) => amp.ist[name]);
    amp.sim.mutesBeforeStandby = before;
    amp.oeffnet = before.flatMap((mute, i) => (mute ? [] : [i + 1]));
    for (const name of mutes) {
      amp.ist[name] = 1;
    }
  }
  amp.standby = !isOn;
  log(`${amp.name}: ${isOn ? 'eingeschaltet' : 'Standby'}`);
}

/** Numbers of the channels that are not muted. */
const openChannels = (amp) =>
  amp.sub.flatMap((_, i) => (amp.ist['mute/' + i] ? [] : [i + 1]));

function muteAll(amp) {
  amp.sub.forEach((_, i) => (amp.ist['mute/' + i] = 1));
}

return { setPower, openChannels, muteAll };
})();
const module4 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Jobs at one amplifier: read, send, load and save presets, settings.

const { isLive } = module5;
const { muteAll, openChannels, setPower } = module12;
const { backups, copy, findAmpByIp, isCvr, log, rig } = module7;
const { findRisks, LOUDER_ERROR } = module8;
const { createPreset, readSettings, writeSettings } = module11;

const ONLY_IN_PROGRAM =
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

const currentJob = () => job;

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

const isJob = (path) => path === '/amps' || path.startsWith('/amp/');

/** The page asks for the result with /auftrag. */
function startJob(path, request) {
  job = { nr: job.nr + 1, fertig: true, text: 'Beispiel', anteil: 1 };
  try {
    job.ergebnis = runJob(path, request);
  } catch (error) {
    job.fehler = error.message;
  }
  return { nr: job.nr };
}

return { ONLY_IN_PROGRAM, currentJob, isJob, startJob };
})();
const module1 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Commands of the overview and of the groups.

const { describeMute, describeValue, signedDecibels } = module2;
const { ONLY_IN_PROGRAM } = module4;
const { endLive } = module5;
const { setPower } = module12;
const {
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
} = module7;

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
function loadState({ name, zeilen: shownLines }) {
  const lines = compareWithNow(rig.savedStates[name]);
  if (JSON.stringify(lines) !== JSON.stringify(shownLines)) {
    return { ok: false, zeilen: lines };
  }
  recordUndoStep(`Stand ${name} geladen`);
  restoreState(rig.savedStates[name]);
  return { ok: true };
}

function runCommand(path, request) {
  if (!COMMANDS[path]) {
    throw Error(ONLY_IN_PROGRAM);
  }
  COMMANDS[path](request);
  return { ok: true };
}

return { loadState, runCommand };
})();
const module13 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The preset library of the demo. Saved files last until the page is closed.

const { ONLY_IN_PROGRAM } = module4;
const { backups, copy } = module7;
const { createPreset } = module11;

const PRESET_FORMAT = 'tmf-preset/1';
const BOX_FIELDS = ['name', 'gain', 'trim', 'delay', 'invert', 'aus', 'hp', 'lp', 'eq', 'schutz'];

/** Boxes of the example library, with their channel in the example preset of the CVR. */
const BOX_CHANNELS = { Top12_95: 0, Sub18_95: 1, Top8_FR: 0, Monitor12: 0 };
const SMALL_BOX = { name: 'Top8_FR', highPass: 70 };

/** Saved by the visitor: path -> content like the answer to /bib/laden. */
const savedFiles = {};
/** Saved by the visitor: name -> { CVR: channel, IPD: channel }. */
const savedBoxes = {};

const cleanName = (name) => name.replace(/[^\p{L}\p{N}_ .+-]/gu, '_').trim() || 'Preset';

function readLibrary(version) {
  const boxes = Object.keys({ ...BOX_CHANNELS, ...savedBoxes });
  const paths = [
    ...boxes.map((name) => `Boxen/${name}.json`),
    'Kombis/Top12 + Sub18',
    ...Object.keys(savedFiles),
    ...Object.keys(backups),
  ];
  return {
    version,
    dateien: paths.sort().map((path) => ({ pfad: path, zeit: 'Beispiel' })),
    sicherungen: [],
  };
}

// ---------- Open ----------

function exampleBox(name, amp) {
  const channel = createPreset(amp, name).kanaele[amp === 'CVR' ? BOX_CHANNELS[name] : 0];
  channel.name = name;
  if (name === SMALL_BOX.name) {
    channel.hp.hz = SMALL_BOX.highPass;
  }
  return channel;
}

function openBox(name, wantedAmp) {
  const versions = savedBoxes[name];
  const amp = !versions || versions[wantedAmp] ? wantedAmp : Object.keys(versions)[0];
  const channel = versions ? copy(versions[amp]) : exampleBox(name, amp);
  return { art: 'daten', teil: 'kanal', amp, name, daten: channel };
}

function loadFromLibrary({ pfad: path, fuer: amp = 'CVR' }) {
  const name = path.split('/').pop().replace('.json', '');
  if (path in backups) {
    return { art: 'amp', inhalt: copy(backups[path]) };
  }
  if (path in savedFiles) {
    return copy(savedFiles[path]);
  }
  return path.startsWith('Boxen/') ? openBox(name, amp) : { preset: createPreset('CVR', name) };
}

/** Of the files only the own format can be read without the program. */
function openUploaded({ daten: data }) {
  try {
    const bytes = Uint8Array.from(atob(data), (character) => character.charCodeAt(0));
    const { format, ...content } = JSON.parse(new TextDecoder().decode(bytes));
    if (format === PRESET_FORMAT) {
      return content.teil ? { art: 'daten', ...content } : { preset: content };
    }
  } catch {
    // Not JSON, so it is a file for the software of the manufacturer
  }
  throw Error(ONLY_IN_PROGRAM);
}

// ---------- Save ----------

/** Content of a file in the own format, a preset or a part of a channel. */
function createContent(request) {
  if (request.teil) {
    const { teil, amp, name, daten } = request;
    return { teil, amp, name, daten };
  }
  return request.preset;
}

function saveToLibrary(request) {
  const name = `${cleanName(request.name)}.${request.art || 'json'}`;
  const path = 'Eigene/' + name;
  if (path in savedFiles && !request.ersetzen) {
    return { vorhanden: name };
  }
  if (!['json', 'sd', 'icpreset'].includes(request.art || 'json')) {
    throw Error(ONLY_IN_PROGRAM);
  }
  const content = copy(createContent(request));
  savedFiles[path] = request.teil ? { art: 'daten', ...content } : { preset: content };
  return { gespeichert: path };
}

function download(request) {
  if (request.art !== 'json') {
    throw Error(ONLY_IN_PROGRAM);
  }
  const content = { format: PRESET_FORMAT, ...createContent(request) };
  const bytes = new TextEncoder().encode(JSON.stringify(content, null, 1));
  const binary = Array.from(bytes, (byte) => String.fromCharCode(byte)).join('');
  return { name: cleanName(request.name) + '.json', daten: btoa(binary) };
}

function saveBox({ name: wantedName, amp, daten: channel, ersetzen: mayReplace }) {
  const name = cleanName(wantedName);
  const existing =
    savedBoxes[name] ||
    (name in BOX_CHANNELS && { CVR: exampleBox(name, 'CVR'), IPD: exampleBox(name, 'IPD') });
  if (existing && !mayReplace) {
    return { vorhanden: name, fassungen: Object.keys(existing).sort() };
  }
  const box = Object.fromEntries(
    BOX_FIELDS.filter((field) => field in channel).map((field) => [field, channel[field]]),
  );
  if (amp === 'IPD') {
    savedBoxes[name] = { ...existing, IPD: copy(box) };
    return { gespeichert: 'Boxen/' + name, hinweis: '' };
  }
  // An IPD version made from the old settings would no longer fit
  savedBoxes[name] = { CVR: copy(box) };
  return { gespeichert: 'Boxen/' + name, hinweis: 'Die IPD-Fassung berechnet nur das Programm' };
}

return { readLibrary, loadFromLibrary, openUploaded, saveToLibrary, download, saveBox };
})();
const module0 = (() => {
// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Example data for the public demo page: answers all requests of the user interface in the
// browser. No amplifier, no server. build.py joins these modules into one script.

const { loadState, runCommand } = module1;
const { currentJob, isJob, startJob } = module4;
const {
  download,
  loadFromLibrary,
  openUploaded,
  readLibrary,
  saveBox,
  saveToLibrary,
} = module13;
const { readLiveDocument, readLiveStatus, startLive, writeLive } = module5;
const { updateReadings } = module6;
const { compareWithNow, copy, describeUndo, findAmp, isCvr, rig, undoCount } = module7;
const { readBypassedBands, TEMPLATES } = module11;

const VERSION = '3.9';
/** Requests to the real web server. */
const REAL_REQUESTS = /^(feedback\.php|index\.html|https?:)/;

// ---------- State ----------

function describeAmp({ sim, ...amp }) {
  return {
    ...amp,
    fehler: sim.isMissing ? 'keine Antwort' : '',
    alter_ms: sim.isMissing ? 60000 : 40,
  };
}

function readRig() {
  updateReadings();
  for (const amp of rig.amps.filter(isCvr)) {
    amp.mess.ein_aus = readBypassedBands(amp);
  }
  return {
    version: `Entwurf ${VERSION}`,
    amps: rig.amps.map(describeAmp),
    regie: {
      gruppen: rig.groups,
      log: rig.log,
      zurueck: undoCount(),
      rueckgaengig: describeUndo(),
      ende_lauter: [],
      staende: Object.keys(rig.savedStates),
      sperre: rig.isLocked,
      alles_stumm: rig.mutedByAll !== null,
    },
    sucht: false,
    fehler: '',
    ohne_ipd: false,
    adresse: [],
    netz: false,
  };
}

function readHistory(query) {
  const amp = findAmp(new URLSearchParams(query).get('amp'));
  return { punkte: amp?.sim.history || [] };
}

// ---------- Requests ----------

const GET_ANSWERS = {
  '/stand': readRig,
  '/verlauf': readHistory,
  '/zugang': () => ({ passwort: false, frei: true, lokal: true }),
  '/auftrag': currentJob,
  '/bib': () => readLibrary(VERSION),
  '/live': readLiveStatus,
  '/dateien': () => [],
};

const POST_ANSWERS = {
  '/stand/vergleich': ({ name }) => ({ zeilen: compareWithNow(rig.savedStates[name]) }),
  '/stand/laden': loadState,
  '/pruefen': () => ({ ok: true }),
  '/neu': ({ amp = 'CVR' }) => ({ preset: copy(TEMPLATES[amp]) }),
  '/bib/laden': loadFromLibrary,
  '/bib/speichern': saveToLibrary,
  '/bib/box': saveBox,
  '/speichern': download,
  '/laden': openUploaded,
  '/live/start': startLive,
  '/live/doc': readLiveDocument,
  '/live/setzen': writeLive,
};

function answerPost(path, request) {
  if (isJob(path)) {
    return startJob(path, request);
  }
  const answer = POST_ANSWERS[path];
  return answer ? answer(request) : runCommand(path, request);
}

function jsonResponse(content, status = 200) {
  const headers = { 'Content-Type': 'application/json' };
  return new Response(JSON.stringify(content), { status, headers });
}

const realFetch = window.fetch.bind(window);

async function demoFetch(url, options) {
  if (REAL_REQUESTS.test(url)) {
    return realFetch(url, options);
  }
  const [path, query] = url.split('?');
  if (options?.method !== 'POST') {
    return jsonResponse(GET_ANSWERS[path]?.(query) ?? {});
  }
  try {
    return jsonResponse(answerPost(path, JSON.parse(options.body || '{}')));
  } catch (error) {
    return jsonResponse({ fehler: error.message }, 400);
  }
}

// The setup page is shown in a frame and must control the same example rig
window.demoFetch = window.parent.demoFetch || demoFetch;
window.fetch = window.demoFetch;

return {  };
})();
}
