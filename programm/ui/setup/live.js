// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Live connection to a CVR: changes go to the amplifier at once.

import { $ } from '../shared/dom.js';
import { selectAmp } from './amps.js';
import {
  copy,
  editor,
  parkUnsavedPreset,
  recordUndoStep,
  redraw,
  shownPreset,
  showPreset,
} from './editor.js';
import { showLiveReadings } from './live-readings.js';
import { get, LOUDER_ERROR, post } from './server.js';
import { build, closeDialog, note, showDialog, showMessage } from './ui.js';

const POLL_MS = 300;

/** Older readings mean that the amplifier does not answer. */
const MAX_ANSWER_AGE_S = 2;

const isMessageAboutLevel = (error) => error.message.startsWith(LOUDER_ERROR);

/** What the amplifier shall play. Comparing with the original leaves the mutes alone. */
function wantedPreset() {
  const preset = copy(shownPreset());
  preset.kanaele.forEach((channel, i) => {
    channel.offen = editor.preset.kanaele[i].offen;
  });
  return preset;
}

// ---------- Sending changes ----------

async function send(live, preset) {
  const request = (confirmed) => post('/live/setzen', { preset, nr: live.revision, ja: confirmed });
  try {
    return await request(false);
  } catch (error) {
    if (!isMessageAboutLevel(error)) {
      throw error;
    }
    const text = error.message.slice(LOUDER_ERROR.length);
    if (!confirm(text + '\n\nTrotzdem übernehmen?')) {
      throw Error('Nicht übernommen, ich zeige den Stand in der Endstufe');
    }
    return request(true);
  }
}

function warnAboutBypassedEq() {
  if (editor.side === 'input' && editor.preset.kanaele[editor.channel].ein.aus) {
    showMessage('Eingangs-EQ ist umgangen und wirkt nicht: „EQ eingeschaltet“ anhaken');
  }
}

/** Sends until the amplifier has the latest state, also if it changed meanwhile. */
async function sendUntilCurrent(live) {
  while (editor.live === live) {
    const preset = wantedPreset();
    const state = JSON.stringify(preset.kanaele);
    if (state === live.sentState) {
      return;
    }
    const answer = await send(live, preset);
    live.revision = answer.nr;
    live.sentState = state;
    warnAboutBypassedEq();
  }
}

async function pushChanges() {
  const { live } = editor;
  if (live.isBusy) {
    return; // The running transfer picks up the new state
  }
  live.isBusy = true;
  live.hasArrived = false;
  try {
    await sendUntilCurrent(live);
    live.hasArrived = true;
  } catch (error) {
    showMessage(error.message);
    if (editor.live === live) {
      await adoptAmpState(live).catch(() => {
        // Without a connection the regular poll shows the reason. It takes over the state of the
        // amplifier when the connection is back, so that no old change stays on the page
        live.revision = null;
      });
    }
  } finally {
    live.isBusy = false;
  }
}

// ---------- Following the amplifier ----------

/** Takes over what was changed at the amplifier or by another device. */
async function adoptAmpState(live) {
  const answer = await post('/live/doc');
  if (editor.live !== live) {
    return;
  }
  const hasUnsentChanges = JSON.stringify(editor.preset.kanaele) !== live.sentState;
  live.revision = answer.nr;
  live.sentState = JSON.stringify(answer.doc.kanaele);
  if (answer.preset !== live.presetName) {
    showLive(answer);
    showMessage('An der Endstufe wurde ein anderes Preset geladen', true);
    return;
  }
  if (hasUnsentChanges) {
    recordUndoStep(); // „Rückgängig“ brings them back
  }
  editor.preset.kanaele = copy(answer.doc.kanaele);
  editor.showOriginal = false;
  redraw();
}

async function followChange(live) {
  live.isBusy = true;
  try {
    await adoptAmpState(live);
    if (editor.live === live) {
      showMessage('An der Endstufe geändert, Anzeige übernommen', true);
    }
  } finally {
    live.isBusy = false;
  }
}

/** Without this, a change would look as if it had arrived. */
function warnAboutSilence(live, { fehler: error, alter: age }) {
  if (live.isBusy && (error || age > MAX_ANSWER_AGE_S)) {
    live.wasWaiting = true;
    showMessage('Noch nicht in der Endstufe, sie antwortet nicht');
  } else if (live.wasWaiting && !live.isBusy) {
    live.wasWaiting = false;
    if (live.hasArrived) {
      showMessage('Die Änderung ist jetzt in der Endstufe', true);
    }
  }
}

function forgetConnection() {
  editor.live = null;
  $('#live').hidden = true;
  redraw();
}

/** Returns false when this connection is over. */
async function pollOnce(live) {
  const state = await get('/live');
  if (editor.live !== live) {
    return false;
  }
  if (!state.aktiv) {
    forgetConnection();
    showMessage('Live wurde beendet. Die Endstufe behält ihren Stand.');
    return false;
  }
  if (state.nr !== live.revision && !live.isBusy && !editor.drag) {
    await followChange(live);
  }
  showLiveReadings(state);
  warnAboutSilence(live, state);
  return editor.live === live;
}

async function follow(live) {
  while (editor.live === live) {
    try {
      if (!(await pollOnce(live))) {
        return;
      }
    } catch {
      $('#live-status').textContent = 'Keine Verbindung zum Programm';
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

// ---------- Start and end ----------

function endConnection() {
  forgetConnection();
  post('/live/ende').catch(() => {
    // The program ends the connection by itself when nobody asks any more
  });
}

/** @param answer of /live/start or /live/doc */
export function showLive(answer) {
  const live = {
    ip: answer.ip,
    revision: answer.nr,
    presetName: answer.preset,
    sentState: JSON.stringify(answer.doc.kanaele),
    isBusy: false,
    hasArrived: true,
    wasWaiting: false,
    push: pushChanges,
    end: endConnection,
  };
  showPreset(copy(answer.doc), { channel: editor.channel, original: answer.anfang });
  editor.live = live;
  editor.showAcoustic = false;
  const wasModified = answer.vorher_geaendert ? ' (schon vor Live verändert)' : '';
  $('#live').hidden = false;
  $('#live-title').textContent =
    `Live: ${answer.name || 'CVR ' + answer.ip} · Preset „${editor.preset.name}“${wasModified}`;
  $('#live-channels').replaceChildren();
  selectAmp(answer.ip);
  redraw();
  follow(live);
}

export async function startLive(amp) {
  const answer = await post('/live/start', { ip: amp.ip });
  closeDialog();
  parkUnsavedPreset();
  showLive(answer);
  showMessage(
    'Live: Änderungen gehen sofort in die Endstufe. Der Stand davor ist gesichert.',
    true,
  );
}

export function openLiveDialog(amp) {
  showDialog(
    'Live an ' + amp.ip,
    build(
      'p',
      {},
      'Der Editor zeigt den Stand in der Endstufe. Änderungen an EQ, Delay, Trim und Mute gehen ohne ' +
        'Stummschalten sofort hinein.',
    ),
    note(
      'Gain, Weichen, Limiter und Eingangswahl sind dabei gesperrt. Wird es in einem Schritt ' +
        'mehr als 6 dB lauter, fragt das Programm nach. Der jetzige Stand wird vorher ' +
        'gesichert; auf einen Presetplatz wird nichts gespeichert.',
    ),
    ['Live starten', () => startLive(amp)],
  );
}

$('#live-end').onclick = () => {
  endConnection();
  showMessage('Live beendet. Die Endstufe behält ihren jetzigen Stand.', true);
};

$('#live-revert').onclick = () => {
  editor.showOriginal = false;
  recordUndoStep();
  const wasOpen = editor.preset.kanaele.map((channel) => channel.offen);
  editor.preset.kanaele = copy(editor.original.kanaele);
  editor.preset.kanaele.forEach((channel, i) => {
    channel.offen = wasOpen[i];
  });
  redraw();
};
