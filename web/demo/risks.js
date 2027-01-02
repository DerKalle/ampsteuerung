// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Questions before something gets louder, like in programm/ampcontrol/protocol/transfer_risks.py.

import { decibelsOf, multiply } from '../../programm/ui/setup/complex.js';
import {
  filterResponse,
  FREQUENCIES,
  inputResponse,
  totalGain,
} from '../../programm/ui/setup/filters.js';
import { copy } from './rig.js';
import { TEMPLATES } from './settings.js';

const LOUDER_LIMIT_DB = 6.01;
/** Below this difference the change is the same at all frequencies. */
const FLAT_DB = 0.1;
const SAME_FREQUENCY = 1.01;
const QUARTER_OCTAVE = 2 ** 0.25;
const LABELS = { CVR: '1234', IPD: 'AB' };
export const LOUDER_ERROR = 'LAUTER|';
const EMPTY_PRESET =
  'Das Preset ist leer: kein Hochpass, keine Trennung, Limiter nicht eingestellt';

const describeHertz = (f) =>
  f < 1000 ? Math.round(f) + ' Hz' : (f / 1000).toFixed(1).replace('.', ',') + ' kHz';

// ---------- Level ----------

/** Crossovers are compared on their own. */
function withoutCrossovers(preset) {
  const result = copy(preset);
  for (const channel of result.kanaele) {
    for (const side of [channel, channel.ein]) {
      side.hp.an = side.lp.an = false;
    }
  }
  return result;
}

function levelAt(preset, index, f) {
  const own = filterResponse(preset.kanaele[index], f, preset.amp);
  const response = multiply(own, inputResponse(preset, index, f));
  return totalGain(preset, index) + decibelsOf(response);
}

/** For example "wird 9 dB lauter (bei 80 Hz)", or ''. */
export function describeLouder(before, after, index) {
  const [old, current] = [before, after].map(withoutCrossovers);
  const changes = FREQUENCIES.map((f) => levelAt(current, index, f) - levelAt(old, index, f));
  const largest = Math.max(...changes);
  if (largest <= LOUDER_LIMIT_DB) {
    return '';
  }
  const isFlat = largest - Math.min(...changes) < FLAT_DB;
  const frequency = describeHertz(FREQUENCIES[changes.indexOf(largest)]);
  return `wird ${Math.round(largest)} dB lauter` + (isFlat ? '' : ` (bei ${frequency})`);
}

// ---------- Crossovers ----------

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
    const describe = [describeLouder, describeHighPass, describeLowPass];
    const texts = describe.map((text) => text(before, after, i)).filter(Boolean);
    if (isOpen && texts.length) {
      risks.push(`Kanal ${LABELS[after.amp][i]}: ${texts.join(', ')}`);
    }
  });
  return risks;
}
