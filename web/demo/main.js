// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Example data for the public demo page: answers all requests of the user interface in the
// browser. No amplifier, no server. build.py joins these modules into one script.

import { loadState, runCommand } from './commands.js';
import { convertChannel } from './conversion.js';
import { currentJob, isJob, startJob } from './jobs.js';
import {
  download,
  loadFromLibrary,
  openUploaded,
  readLibrary,
  saveBox,
  saveToLibrary,
} from './library.js';
import { readLiveDocument, readLiveStatus, startLive, writeLive } from './live.js';
import { updateReadings } from './readings.js';
import { compareWithNow, copy, describeUndo, findAmp, isCvr, rig, undoCount } from './rig.js';
import { readBypassedBands, TEMPLATES } from './settings.js';

const VERSION = '__VERSION__';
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
  '/wandeln': convertChannel,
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
