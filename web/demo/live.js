// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The live connection of the setup page to one of the example amplifiers.

import { updateReadings } from './readings.js';
import { copy, findAmpByIp } from './rig.js';
import { describeLouder, LOUDER_ERROR } from './risks.js';
import { readSettings, writeSettings } from './settings.js';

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

// ---------- Changes ----------

export function writeLive({ preset, ja: isConfirmed }) {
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
