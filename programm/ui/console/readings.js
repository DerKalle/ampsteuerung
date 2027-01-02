// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Turns the raw readings of an amplifier into what the pages show. Runs once per poll.

import { app, channelKey, groups, isCvr, loadOf } from './app.js';
import { oneDecimal, toDecibels, watts } from '../shared/format.js';

const FRESH_READING_MS = 1500;
const FAULT_VISIBLE_MS = 3000;
const DBU_REFERENCE_VOLTS = 0.775;
const NO_SIGNAL_DB = -99;
/** Anything above this is a sensor that is not fitted. */
const MAX_PLAUSIBLE_TEMPERATURE = 200;
const LIMITER_VISIBLE_DB = 0.3;
const LOW_HEADROOM_DB = 3;
/** Without a peak limiter value: peaks may exceed the RMS limiter by about this much. */
const PEAK_ABOVE_RMS_DB = 8;
const CVR_METER_RANGE_DB = 60;
const INPUT_METER_RANGE_DB = 84;
const INPUT_FLOOR_DB = -60;
const METER_FALL_DB_PER_SECOND = 60;

const holdHistory = {};
const fallingLevels = {};
/** Last fault of every channel: { text, time } */
const lastFaults = {};

/** Highest value of the last `duration` ms, so numbers stay readable. Meters run in real time. */
export function holdMaximum(key, value, duration) {
  const now = performance.now();
  const history = holdHistory[key] || (holdHistory[key] = []);
  while (history.length && history[history.length - 1].value <= value) {
    history.pop();
  }
  history.push({ value, time: now });
  while (now - history[0].time > duration) {
    history.shift();
  }
  return history[0].value;
}

function fallingMaximum(key, value) {
  const now = performance.now();
  const last = fallingLevels[key] || { value: NO_SIGNAL_DB, time: 0 };
  const seconds = Math.min(1, (now - last.time) / 1000);
  const level = Math.max(value, last.value - METER_FALL_DB_PER_SECOND * seconds);
  fallingLevels[key] = { value: level, time: now };
  return level;
}

/** A short fault stays a moment, so that it can be read. */
function faultOf(key, reported) {
  const now = performance.now();
  if (reported) {
    lastFaults[key] = { text: reported, time: now };
  }
  const last = lastFaults[key];
  return last && now - last.time < FAULT_VISIBLE_MS ? last.text : '';
}

const inputPosition = (level) => (level - INPUT_FLOOR_DB) / INPUT_METER_RANGE_DB;

/** The CVR reports the input after its sensitivity stage. 43 dB: gain at which both are equal. */
function cvrInputVolts(readings, input) {
  const reported = (readings.ein || [])[input] || 0;
  const gain = (readings.amp_gain || [])[input] ?? 37;
  return reported * 10 ** ((43 - gain) / 20);
}

function inputOf(readings, [index, , mixerLevel], online) {
  const volts = online ? cvrInputVolts(readings, index) : 0;
  const level = volts > 0.0008 ? toDecibels(volts / DBU_REFERENCE_VOLTS) : NO_SIGNAL_DB;
  const clipping = online && (readings.clip || [])[index] === 'Clip';
  return { index, mixerLevel, level, clipping };
}

/** Several inputs on one output: sum of the powers after the mixer. */
function sumOfInputs(inputs) {
  let power = 0;
  for (const input of inputs) {
    if (input.level > NO_SIGNAL_DB) {
      const mixer = inputs.length > 1 ? input.mixerLevel : 0;
      power += 10 ** ((input.level + mixer) / 10);
    }
  }
  return power > 0 ? 10 * Math.log10(power) : NO_SIGNAL_DB;
}

function readIpdChannel(amp, channel) {
  const readings = amp.mess;
  const { index, inactive, key } = channel;
  const input = amp.online ? ((readings.ein || [])[index] ?? -100) : -100;
  const output = inactive ? -100 : ((readings.aus || [])[index] ?? -100);
  const inputHeld = holdMaximum(key + ' input', input, 1000);
  const outputHeld = holdMaximum(key + ' output', output, 1000);
  channel.name = 'Ausgang ' + 'AB'[index];
  channel.inputLevel = inputPosition(input);
  channel.inputText = inputHeld > -100 ? inputHeld + ' dB' : '–';
  channel.outputLevel = inactive ? 0 : (output + 48) / 68;
  channel.peakText = outputHeld > -100 ? outputHeld + ' dB' : '–';
  channel.signalText = inactive ? '' : channel.peakText;
}

function formatOutput(volts, channelName) {
  return app.showWatts ? watts(volts ** 2 / loadOf(channelName)) : oneDecimal(volts) + ' V';
}

function readHeadroom(channel, { rmsLimit, average, peak, meterTop }) {
  const untilRms = average > 0 ? toDecibels(rmsLimit) - toDecibels(average) : 99;
  const headroom = Math.max(0, Math.min(untilRms, meterTop - toDecibels(peak)));
  channel.overRms = average > rmsLimit;
  channel.lowHeadroom = headroom < LOW_HEADROOM_DB;
  if (peak > 0.5) {
    channel.headroomText = (headroom > 30 ? '> 30' : Math.round(headroom)) + ' dB';
  }
}

function meterTopOf(rmsLimit, peakLimit) {
  if (peakLimit) {
    return toDecibels(peakLimit / Math.SQRT2);
  }
  return rmsLimit ? toDecibels(rmsLimit) + PEAK_ABOVE_RMS_DB : 0;
}

function cvrSignalText({ inactive, peakText, averageText }) {
  if (inactive) {
    return '';
  }
  if (peakText === '–') {
    return 'kein Signal';
  }
  return (averageText === '–' ? '' : 'Ø ' + averageText + ' · ') + 'Spitze ' + peakText;
}

function readCvrOutput(readings, channel, inputLevel) {
  const { index, inactive, key, name } = channel;
  const output = inactive ? 0 : (readings.aus || [])[index] || 0;
  const average = inactive ? 0 : (readings.dauer || [])[index] || 0;
  const rmsLimit = (readings.limit || [])[index];
  const peak = holdMaximum(key + ' peak', output, 3000);
  const peak30s = holdMaximum(key + ' peak 30 s', output, 30000);
  const meterTop = meterTopOf(rmsLimit, (readings.peak || [])[index]);
  const position = (level) => 1 + (level - meterTop) / CVR_METER_RANGE_DB;
  const level = fallingMaximum(key, toDecibels(output));
  channel.outputLevel = !inactive && level > -6 ? position(level) : 0;
  channel.limiterMark = rmsLimit && !inactive ? position(toDecibels(rmsLimit)) : null;
  channel.averageMark = average > 0.5 ? position(toDecibels(average)) : 0;
  if (inactive) {
    return;
  }
  if (peak30s > 0.5) {
    channel.peakText = formatOutput(peak30s, name);
  } else if (inputLevel > -60) {
    channel.peakText = app.showWatts ? 'unter 1 W' : 'unter 2 V';
  }
  if (average > 0.5) {
    channel.averageText = formatOutput(average, name);
  }
  if (rmsLimit) {
    readHeadroom(channel, { rmsLimit, average, peak, meterTop });
  }
}

function readCvrChannel(amp, channel) {
  const readings = amp.mess;
  const { index } = channel;
  const route = (readings.weg || [])[index] || { q: [] };
  channel.name = (readings.kanalname || [])[index] || 'Kanal ' + (index + 1);
  channel.inputs = route.q.map((source) => inputOf(readings, source, amp.online));
  const inputLevel = sumOfInputs(channel.inputs);
  channel.inputLevel = inputLevel > INPUT_FLOOR_DB ? inputPosition(inputLevel) : 0;
  readCvrOutput(readings, channel, inputLevel);
  channel.signalText = cvrSignalText(channel);
}

function statusOf(amp, channel) {
  if (!amp.online) {
    return '';
  }
  if (channel.fault) {
    return channel.fault;
  }
  if (amp.standby) {
    return 'Standby';
  }
  if (channel.muted) {
    return 'stumm';
  }
  if (channel.limiting) {
    return 'Limiter −' + oneDecimal(channel.reduction) + ' dB';
  }
  return channel.overRms ? 'über RMS-Limiter' : channel.signalText;
}

function readChannel(amp, index) {
  const key = channelKey(amp, index);
  const muted = amp.ist['mute/' + index] === 1;
  const inactive = !amp.online || muted || amp.standby;
  const reduction = inactive ? 0 : Math.abs((amp.mess.red || [])[index] || 0);
  const channel = {
    key,
    index,
    muted,
    inactive,
    pending: Boolean(amp.warten['mute/' + index]),
    fault: amp.online ? faultOf(key, (amp.mess.stoerung || [])[index]) : '',
    isSub: (amp.sub || [])[index],
    inputs: [],
    inputLevel: 0,
    inputText: '–',
    outputLevel: 0,
    limiterMark: null,
    averageMark: 0,
    peakText: '–',
    averageText: '–',
    headroomText: '–',
    lowHeadroom: false,
    overRms: false,
    reduction: holdMaximum(key + ' reduction', reduction, 1000),
  };
  channel.limiting = channel.reduction >= LIMITER_VISIBLE_DB && !inactive;
  if (isCvr(amp)) {
    readCvrChannel(amp, channel);
  } else {
    readIpdChannel(amp, channel);
  }
  channel.statusText = statusOf(amp, channel);
  channel.statusClass = '';
  if (channel.fault) {
    channel.statusClass = 'danger';
  } else if (channel.limiting) {
    channel.statusClass = 'limiter-text';
  } else if (channel.overRms) {
    channel.statusClass = 'caution';
  }
  return channel;
}

/** Inputs that clipped last, because the message stays a moment longer. */
const lastClipping = {};

function clippingText(amp) {
  const clipping = amp.channels.flatMap((channel) =>
    channel.inputs.filter((input) => input.clipping).map((input) => input.index + 1),
  );
  const inputs = [...new Set(clipping)];
  if (inputs.length) {
    lastClipping[amp.id] = inputs;
  }
  if (!holdMaximum(amp.id + ' clip', inputs.length, 2000)) {
    return '';
  }
  return 'Eingang ' + lastClipping[amp.id].join(', ') + ' übersteuert';
}

function offlineText(amp) {
  if (amp.fehler && amp.fehler !== 'verbinde ...') {
    return amp.fehler;
  }
  return amp.alter_ms === null ? 'noch keine Verbindung' : 'keine Daten';
}

/** The CVR reports them per channel, for example "Kanal 1, 2: Überlast". */
function channelFaultTexts(amp) {
  const faults = [...new Set(amp.channels.map((channel) => channel.fault))].filter(Boolean);
  return faults.map((fault) => {
    const affected = amp.channels.filter((channel) => channel.fault === fault);
    return `Kanal ${affected.map((channel) => channel.index + 1).join(', ')}: ${fault}`;
  });
}

/** Problems that need the technician now. */
function collectAlerts(amp) {
  if (!amp.online) {
    return amp.leih || amp.isPreparingStandby ? [] : [offlineText(amp)];
  }
  const reopened = amp.wieder_offen || [];
  return [
    amp.mess.schutz && 'Schutzschaltung aktiv',
    ...channelFaultTexts(amp),
    reopened.length > 0 &&
      `Preset gewechselt: Ausgang ${reopened.join(', ')} war stumm und ist jetzt offen`,
    clippingText(amp),
    amp.offen_s &&
      !amp.dicht &&
      `Frisch eingeschaltet: Ausgang kann trotz Mute noch ${amp.offen_s} s offen sein, ` +
        'kein Signal anlegen',
  ].filter(Boolean);
}

const usesGroupEq = (amp) =>
  Object.values(groups()).some(
    (group) =>
      group.ein &&
      group[group.seite].some((band) => band.db) &&
      group.kanaele.some((channel) => channel.startsWith(amp.id + '/')),
  );

function pendingTexts(amp) {
  return Object.entries(amp.warten)
    .filter(([, text]) => !text.startsWith('wird gesendet'))
    .map(([parameter, text]) => {
      const label = parameter
        .replace('gain/', 'Pegel Kanal ')
        .replace('mute/', 'Mute Kanal ')
        .replace(/\d+$/, (index) => Number(index) + 1);
      return label + ': ' + text;
    });
}

function collectNotices(amp) {
  if (amp.leih) {
    return ['Setup arbeitet gerade mit dieser Endstufe'];
  }
  const standbyText = amp.vorb ? `Standby in ${amp.vorb} s` : 'Geht in den Standby';
  if (!amp.online) {
    return amp.isPreparingStandby ? [standbyText] : [];
  }
  return [
    amp.fehler,
    amp.isPreparingStandby && standbyText,
    amp.eq_neu && 'Der Gruppen-EQ fehlt hier oder ist noch der alte',
    amp.eq_fremd && 'Eingangs-EQ weicht vom Gruppen-EQ ab',
    amp.eq_aus && usesGroupEq(amp) && amp.eq_aus,
    amp.fremd,
    ...amp.hinweis,
    ...pendingTexts(amp),
  ].filter(Boolean);
}

/** Removes the markers the amplifiers put in front of a preset name. */
const cleanPresetName = (name) =>
  String(name)
    .replace(/^\(M\)/, '')
    .replace(/^#\d+\./, '')
    .replace(/^PC Recall$/, 'vom PC geladen');

/** Adds the display values to an amplifier of the last poll. */
export function evaluateAmp(amp) {
  const fresh = amp.alter_ms !== null && amp.alter_ms < FRESH_READING_MS;
  const temperatures = (amp.mess.temp || []).filter((t) => t < MAX_PLAUSIBLE_TEMPERATURE);
  amp.online = fresh && !amp.leih;
  // The program leaves the IPD alone for 12 s before standby. No readings then is no fault
  amp.isPreparingStandby = amp.vorb !== null;
  amp.hottest = Math.max(0, ...temperatures);
  amp.presetName = cleanPresetName(amp.preset);
  amp.channels = Array.from({ length: amp.kanaele }, (_, index) => readChannel(amp, index));
  amp.alerts = collectAlerts(amp);
  amp.notices = collectNotices(amp);
}
