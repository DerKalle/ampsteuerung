// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Simulated music: meters, limiters, temperatures and the history of every amplifier.

import { isCvr, rig } from './rig.js';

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

export function updateReadings() {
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
