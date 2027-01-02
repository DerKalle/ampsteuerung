// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Converts a channel between CVR and IPD like programm/ampcontrol/formats/conversion.py.
// test/t_demo.py compares both, so change them together.

import { clamp } from '../../programm/ui/shared/format.js';
import { decibelsOf } from '../../programm/ui/setup/complex.js';
import { filterResponse } from '../../programm/ui/setup/filters.js';
import { copy } from './rig.js';

const EQ_BANDS = { CVR: 8, IPD: 10 };
const CROSSOVER_TYPES = {
  CVR: ['BW12', 'Bes12', 'LR12', 'BW18', 'BW24', 'Bes24', 'LR24', 'BW36', 'BW48', 'Bes48', 'LR48'],
  IPD: ['BW6', 'Bes6', 'BW12', 'Bes12', 'LR12', 'BW18', 'Bes18', 'BW24', 'Bes24', 'LR24'],
};
const OFF_FREQUENCIES = {
  CVR: { Hochpass: 20, Tiefpass: 19900 },
  IPD: { Hochpass: 20, Tiefpass: 20000 },
};
const TYPES_WITHOUT_LEVEL = ['Allpass', 'Allpass 1', 'Notch'];
const SHELVES = ['Low Shelf', 'High Shelf'];
const NO_FILTER = { an: false };

const IPD_FIXED_GAIN = 32.6;
const IPD_MAX_BAND_DB = 12;
const IPD_MAX_PEAK_DBV = 36.82;
const IPD_MAX_RMS_DBV = 39.78;
const CVR_MAX_DELAY_MS = 20;
const CVR_GAIN = 33;
const CVR_MAX_TRIM = 18;
const RELEASE_PRODUCT = 16000;
const DEFAULT_LOWEST_HZ = 30;

const round = (value, digits = 0) => Number(value.toFixed(digits));
const signed = (value) => (value < 0 ? '' : '+') + value.toFixed(1);

// ---------- EQ ----------

function bandLevel(f, band, amp) {
  const part = { hp: NO_FILTER, lp: NO_FILTER, eq: [{ ...band, an: true }] };
  return decibelsOf(filterResponse(part, f, amp));
}

const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i);

/** Replaces a band above 12 dB by two equal ones. `error` is the largest one in dB. */
function splitBand(band) {
  const frequencies = range(-18, 18)
    .map((i) => band.hz * 2 ** (i / 6))
    .filter((f) => f > 15 && f < 20000);
  const wanted = frequencies.map((f) => bandLevel(f, band, 'CVR'));
  const half = { ...band, db: band.db / 2 };
  const largestError = (q) =>
    Math.max(
      ...frequencies.map((f, i) => Math.abs(2 * bandLevel(f, { ...half, q }, 'IPD') - wanted[i])),
    );
  const best = range(20, 100)
    .map((step) => (band.q * step) / 50)
    .map((q) => ({ q, error: largestError(q) }))
    .reduce((a, b) => (b.error < a.error ? b : a));
  const part = { ...band, db: round(band.db / 2, 2), q: round(clamp(best.q, 0.1, 25), 1) };
  return { bands: [part, { ...part }], error: best.error };
}

const withIpdQuality = (band) => ({ ...band, q: round(clamp(band.q, 0.1, 25), 1) });

function convertShelf(band, target) {
  const { typ: type, hz, db, q } = band;
  if (!SHELVES.includes(type)) {
    return { bands: [], notes: [`${type} bei ${hz} Hz geht nicht, weggelassen`] };
  }
  if (target === 'CVR') {
    const slope = Math.max(0.25, ((clamp(q, 3, 25) - 6) * 5) / 48);
    return { bands: [{ ...band, q: round(slope, 3) }], notes: [] };
  }
  const result = withIpdQuality({ ...band, q: clamp(6 + 9.6 * q, 8.4, 25) });
  if (Math.abs(db) <= IPD_MAX_BAND_DB) {
    return { bands: [result], notes: [] };
  }
  result.db = Math.sign(db) * IPD_MAX_BAND_DB;
  return { bands: [result], notes: [`${type} ${hz} Hz: die IPD kann nur 12 dB`] };
}

function convertPeaking(band, target) {
  const { hz, db } = band;
  if (target === 'CVR') {
    return { bands: [{ ...band }], notes: [] };
  }
  if (Math.abs(db) > 2 * IPD_MAX_BAND_DB) {
    const limited = { ...band, db: Math.sign(db) * 2 * IPD_MAX_BAND_DB };
    const note = `${hz} Hz: ${db.toFixed(1)} dB gehen auf der IPD nicht, auf 24 dB begrenzt`;
    return { bands: splitBand(limited).bands, notes: [note] };
  }
  if (Math.abs(db) > IPD_MAX_BAND_DB) {
    const { bands, error } = splitBand(band);
    const deviation = `(Abweichung höchstens ${error.toFixed(1)} dB)`;
    return { bands, notes: [`${hz} Hz: ${db.toFixed(1)} dB auf zwei Bänder geteilt ${deviation}`] };
  }
  return { bands: [withIpdQuality(band)], notes: [] };
}

function convertBand(band, target) {
  if (band.typ.includes('Shelf')) {
    return convertShelf(band, target);
  }
  if (band.typ === 'Glocke') {
    return convertPeaking(band, target);
  }
  if (band.typ !== 'Allpass') {
    const text = 'gibt es dort nicht, weggelassen (Phase ändert sich)';
    return { bands: [], notes: [`${band.typ} bei ${band.hz} Hz ${text}`] };
  }
  const converted =
    target === 'CVR'
      ? { ...band, q: round(band.q / 2, 2) }
      : withIpdQuality({ ...band, q: band.q * 2 });
  return { bands: [converted], notes: [] };
}

/** Leaves out the bands with the smallest effect. */
function dropSurplusBands(bands, limit) {
  if (bands.length <= limit) {
    return { bands, notes: [] };
  }
  const dropped = bands
    .filter((band) => band.typ === 'Glocke' || SHELVES.includes(band.typ))
    .sort((a, b) => Math.abs(a.db) - Math.abs(b.db))
    .slice(0, bands.length - limit);
  const names = dropped.map((band) => `${band.hz} Hz ${signed(band.db)} dB`).join(', ');
  return {
    bands: bands.filter((band) => !dropped.includes(band)),
    notes: ['Zu viele Bänder: weggelassen wurde ' + names],
  };
}

const hasEffect = (band) => Math.abs(band.db) > 0.01 || TYPES_WITHOUT_LEVEL.includes(band.typ);

function convertEq(bands, target) {
  const converted = bands
    .filter((band) => band.an && hasEffect(band))
    .map((band) => convertBand(band, target));
  const limit = EQ_BANDS[target];
  const kept = dropSurplusBands(
    converted.flatMap((result) => result.bands),
    limit,
  );
  const empty = range(1, limit - kept.bands.length).map(() => ({
    an: false,
    typ: 'Glocke',
    hz: 1000,
    db: 0,
    q: 1,
  }));
  return {
    eq: [...kept.bands, ...empty],
    notes: [...converted.flatMap((result) => result.notes), ...kept.notes],
  };
}

// ---------- Crossovers ----------

const slopeOf = (type) => Number(type.replace(/\D/g, ''));

/** Closest slope, preferably of the same family. */
function nearestType(type, target) {
  const distance = (other) =>
    Math.abs(slopeOf(other) - slopeOf(type)) + (other.slice(0, 2) === type.slice(0, 2) ? 0 : 0.5);
  return CROSSOVER_TYPES[target].reduce((a, b) => (distance(b) < distance(a) ? b : a));
}

function convertCrossover(crossover, target, name) {
  const result = { ...crossover };
  const notes = [];
  const { typ: type, an: isOn } = crossover;
  if (type === 'Bes24' && isOn) {
    notes.push(`${name} Bessel 24 klingt auf CVR und IPD nicht gleich`);
  }
  if (!CROSSOVER_TYPES[target].includes(type)) {
    result.typ = nearestType(type, target);
    if (isOn) {
      notes.push(`${name} ${type} gibt es dort nicht, ersetzt durch ${result.typ}`);
    }
  }
  if (!isOn) {
    result.hz = OFF_FREQUENCIES[target][name];
  }
  return { result, notes };
}

// ---------- Limiter ----------

function toIpdLimiter(limiter, lowestHz) {
  const peak = 20 * Math.log10(limiter.peak_v / Math.SQRT2);
  const rms = 20 * Math.log10(limiter.rms_v);
  const attack = Math.min(3000, round(100000 / lowestHz));
  const isTooHigh = peak > IPD_MAX_PEAK_DBV;
  return {
    limiter: {
      limit_dbv: round(Math.min(IPD_MAX_PEAK_DBV, peak), 2),
      limit_release: clamp(round(RELEASE_PRODUCT / limiter.peak_decay), 10, 100),
      komp_dbv: round(Math.min(IPD_MAX_RMS_DBV, rms), 2),
      komp_ratio: 25,
      komp_attack: attack,
      komp_hold: round(attack / 2),
      komp_release: round(attack * 2.5),
      komp_gain: 0,
    },
    notes: isTooHigh ? [`Peak ${limiter.peak_v.toFixed(0)} V: die IPD kann höchstens 98 V`] : [],
  };
}

function toCvrLimiter(limiter, lowestHz) {
  const peak = 10 ** (limiter.limit_dbv / 20);
  const rms = 10 ** (limiter.komp_dbv / 20);
  return {
    limiter: {
      peak_v: round(peak * Math.SQRT2, 1),
      peak_hold: Math.max(1, round(1000 / lowestHz)),
      peak_decay: clamp(round(RELEASE_PRODUCT / Math.max(10, limiter.limit_release)), 20, 1000),
      rms_v: round(Math.min(rms, peak), 1),
      rms_attack: Math.trunc(clamp(limiter.komp_attack, 1, 2000)),
      rms_release: 3,
    },
    notes: [],
  };
}

// ---------- Channel ----------

function limitLevel(wanted, min, max, describe) {
  const level = round(clamp(wanted, min, max), 1);
  const isLimited = Math.abs(wanted - level) > 0.05;
  return { level, notes: isLimited ? [describe(signed(wanted))] : [] };
}

function convertLevel(channel, target) {
  if (!('gain' in channel) || (target === 'IPD' && !('trim' in channel))) {
    return { values: {}, notes: [] };
  }
  if (target === 'CVR') {
    const makeUpGain = (channel.ein?.gain ?? 0) + (channel.schutz.komp_gain ?? 0);
    const wanted = IPD_FIXED_GAIN + channel.gain + makeUpGain - CVR_GAIN;
    const describe = (text) => `Trim ${text} dB geht auf der CVR nicht`;
    const { level, notes } = limitLevel(wanted, -80, CVR_MAX_TRIM, describe);
    return { values: { gain: CVR_GAIN, trim: level }, notes };
  }
  const wanted = channel.gain + channel.trim + (channel.volume ?? 0) - IPD_FIXED_GAIN;
  const describe = (text) => `Gain ${text} dB geht auf der IPD nicht`;
  const { level, notes } = limitLevel(wanted, -48, 12, describe);
  return { values: { gain: level }, notes };
}

/** The IPD cannot bypass its EQ, so the bands are switched off instead. */
function removeBypass(channel) {
  if (!channel.aus) {
    return [];
  }
  channel.aus = false;
  channel.eq = channel.eq.map((band) => ({ ...band, an: false }));
  return ['Der EQ war umgangen; die IPD kennt das nicht, die Bänder sind jetzt aus'];
}

function limitDelay(channel) {
  const { delay } = channel;
  if (delay <= CVR_MAX_DELAY_MS) {
    return [];
  }
  channel.delay = CVR_MAX_DELAY_MS;
  return [`Delay ${delay.toFixed(1)} ms: die CVR kann höchstens 20 ms`];
}

function describeLostInput({ ein: input = {} }) {
  const notes = [];
  if (input.offen === false) {
    notes.push('Der Eingang war stumm, deshalb ist jetzt der Ausgang stumm');
  }
  if (input.delay) {
    notes.push(`Eingangs-Delay ${input.delay} ms kommt nicht mit`);
  }
  return notes;
}

function convertBetween(channel, target) {
  const eq = convertEq(channel.eq, target);
  const highPass = convertCrossover(channel.hp, target, 'Hochpass');
  const lowPass = convertCrossover(channel.lp, target, 'Tiefpass');
  const lowestHz = channel.hp.an ? channel.hp.hz : DEFAULT_LOWEST_HZ;
  const convertLimiter = target === 'IPD' ? toIpdLimiter : toCvrLimiter;
  const limiter = convertLimiter(channel.schutz, lowestHz);
  const { name, delay, invert, aus } = channel;
  const result = { name, delay, invert, aus, hp: highPass.result, lp: lowPass.result };
  Object.assign(result, { eq: eq.eq, schutz: limiter.limiter });
  const notes = [...eq.notes, ...highPass.notes, ...lowPass.notes, ...limiter.notes];
  if (target === 'IPD') {
    notes.push(...removeBypass(result));
  }
  const level = convertLevel(channel, target);
  Object.assign(result, level.values);
  notes.push(...level.notes, ...describeLostInput(channel));
  if (target === 'CVR') {
    notes.push(...limitDelay(result));
  }
  return { kanal: result, hinweise: notes };
}

/** Answer to /wandeln. */
export const convertChannel = ({ kanal: channel, von: source, nach: target }) =>
  source === target
    ? { kanal: copy(channel), hinweise: [] }
    : convertBetween(copy(channel), target);
