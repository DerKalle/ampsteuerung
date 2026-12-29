// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Example data for the public demo page: answers all requests of the user interface in the
// browser. No amplifier, no server. build.py joins these modules into one script.

import { runCommand } from './commands.js';
import { currentJob, isJob, startJob } from './jobs.js';
import { readLiveDocument, readLiveStatus, startLive, writeLive } from './live.js';
import { updateReadings } from './readings.js';
import { copy, findAmp, isCvr, readState, redoCount, rig, undoCount } from './rig.js';
import { createPreset, readBypassedBands, TEMPLATES } from './settings.js';

const VERSION = '__VERSION__';
/** Requests to the real web server. */
const REAL_REQUESTS = /^(feedback\.php|index\.html|https?:)/;
const DIFFERENT_STATE = 'Pegel, Mute oder EQ weichen vom gemerkten Stand ab';

/** Boxes of the example library, with their channel in the example preset of the CVR. */
const BOX_CHANNELS = { Top12_95: 0, Sub18_95: 1, Top8_FR: 0, Monitor12: 0 };
const SMALL_BOX = { name: 'Top8_FR', highPass: 70 };

// ---------- Library ----------

function readLibrary() {
  const boxes = Object.keys(BOX_CHANNELS).map((name) => `Boxen/${name}.json`);
  const paths = [...boxes, 'Kombis/Top12 + Sub18'];
  return {
    version: VERSION,
    dateien: paths.map((path) => ({ pfad: path, zeit: 'Beispiel' })),
    sicherungen: [],
  };
}

function loadFromLibrary({ pfad: path, fuer: amp = 'CVR' }) {
  const name = path.split('/').pop().replace('.json', '');
  if (!path.startsWith('Boxen/')) {
    return { preset: createPreset('CVR', name) };
  }
  const channel = createPreset(amp, name).kanaele[amp === 'CVR' ? BOX_CHANNELS[name] : 0];
  channel.name = name;
  if (name === SMALL_BOX.name) {
    channel.hp.hz = SMALL_BOX.highPass;
  }
  return { art: 'daten', teil: 'kanal', amp, name, daten: channel };
}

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
      vor: redoCount(),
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
  '/zugang': () => ({ passwort: false, frei: true }),
  '/auftrag': currentJob,
  '/bib': readLibrary,
  '/live': readLiveStatus,
  '/dateien': () => [],
};

const POST_ANSWERS = {
  '/stand/vergleich': ({ name }) => ({
    zeilen: rig.savedStates[name] === readState() ? [] : [DIFFERENT_STATE],
  }),
  '/pruefen': () => ({ ok: true }),
  '/neu': ({ amp = 'CVR' }) => ({ preset: copy(TEMPLATES[amp]) }),
  '/bib/laden': loadFromLibrary,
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
