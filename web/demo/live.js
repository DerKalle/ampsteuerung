// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The live connection of the setup page to one of the example amplifiers.

import { decibelsOf } from '../../programm/ui/setup/complex.js';
import {
  channelGain,
  feedingInputs,
  filterResponse,
  inputResponse,
  matrixGain,
} from '../../programm/ui/setup/filters.js';
import { updateReadings } from './readings.js';
import { copy, findAmpByIp } from './rig.js';
import { readSettings, writeSettings } from './settings.js';

const LOUDER_LIMIT_DB = 6.01;
/** Below this difference the change is the same at all frequencies. */
const FLAT_DB = 0.1;
/** From 5 Hz to 20 kHz, 12 per octave. */
const TEST_FREQUENCIES = Array.from({ length: 144 }, (_, i) => 5 * 2 ** (i / 12));
const NOT_CONNECTED = 'Live ist beendet';

/** { amp, revision, sent, original } or null */
let connection = null;

export const isLive = (ip) => connection?.amp.ip === ip;

function requireConnection() {
  if (!connection) {
    throw Error(NOT_CONNECTED);
  }
}

export function readLiveDocument() {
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

export function startLive({ ip }) {
  const amp = findAmpByIp(ip);
  if (amp.standby) {
    throw Error('Die Endstufe ist im Standby');
  }
  const original = copy(readSettings(amp));
  connection = { amp, revision: 1, sent: JSON.stringify(original), original };
  return readLiveDocument();
}

export function endLive() {
  connection = null;
}

// ---------- Question before more than +6 dB ----------

/** Levels for the same signal on all inputs and for each input alone. */
function levelsAt(preset, index, f) {
  const { kanaele: channels } = preset;
  const channel = channels[index];
  const own = channelGain(channel, 'CVR') + decibelsOf(filterResponse(channel, f, 'CVR'));
  const alone = feedingInputs(preset, index).map(
    ({ input, factor }) =>
      decibelsOf(filterResponse(channels[input].ein, f, 'CVR')) + 20 * Math.log10(factor),
  );
  const together = matrixGain(preset, index) + decibelsOf(inputResponse(preset, index, f));
  return [together, ...alone].map((level) => own + level);
}

/** The inputs of an output cannot be changed live, so both lists belong to the same inputs. */
function increaseAt(before, after, index, f) {
  const old = levelsAt(before, index, f);
  return Math.max(...levelsAt(after, index, f).map((level, i) => level - old[i]));
}

function describeFrequency(f) {
  return f < 1000 ? Math.round(f) + ' Hz' : (f / 1000).toFixed(1).replace('.', ',') + ' kHz';
}

/** Sentence about a channel that would get much louder, or ''. */
function describeLouder(before, after, index) {
  const changes = TEST_FREQUENCIES.map((f) => increaseAt(before, after, index, f));
  const largest = Math.max(...changes);
  if (largest <= LOUDER_LIMIT_DB) {
    return '';
  }
  const isFlat = largest - Math.min(...changes) < FLAT_DB;
  const frequency = describeFrequency(TEST_FREQUENCIES[changes.indexOf(largest)]);
  const where = isFlat ? '' : ` (bei ${frequency})`;
  return `Kanal ${index + 1} wird ${Math.round(largest)} dB lauter${where}`;
}

export function writeLive({ preset, ja: isConfirmed }) {
  requireConnection();
  const { amp } = connection;
  if (!isConfirmed) {
    const before = readSettings(amp);
    const louder = preset.kanaele.map((_, i) => describeLouder(before, preset, i)).filter(Boolean);
    if (louder.length) {
      throw Error('LAUTER|' + louder.join('\n'));
    }
  }
  writeSettings(amp, preset, { withMutes: true });
  connection.sent = JSON.stringify(readSettings(amp));
  connection.revision += 1;
  return { nr: connection.revision };
}

// ---------- Regular poll ----------

export function readLiveStatus() {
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
