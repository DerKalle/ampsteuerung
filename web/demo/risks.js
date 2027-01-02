// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Questions before something gets louder, like in programm/ampcontrol/protocol/transfer_risks.py.

import {
  conjugate,
  decibelsOf,
  magnitude,
  multiply,
  rotation,
  scale,
} from '../../programm/ui/setup/complex.js';
import { channelGain, feedingInputs, filterResponse } from '../../programm/ui/setup/filters.js';
import { copy } from './rig.js';
import { TEMPLATES } from './settings.js';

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
export const LOUDER_ERROR = 'LAUTER|';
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
export function describeLouder(before, after, index) {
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
export function findRisks(before, after, opened) {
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
