// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Program page: end of the event, network access, search, snapshots, library, recordings, log.

import { ampName, app, post, showMessage, SITE } from './app.js';
import { $, element, rebuildIfChanged, remember, setText } from '../shared/dom.js';
import { riskList } from './undo.js';
import { openDialog } from './widgets.js';

const MAX_LIBRARY_BYTES = 2.8e6;
const MAX_LISTED_FILES = 30;
const NO_IPD_HELP =
  'Keine IPD meldet sich. Falls eine eingeschaltet im Netz ist: Die Windows-Firewall blockiert ' +
  'vermutlich pythonw.exe. In der Firewall zulassen oder die Adresse der IPD hier eintragen.';

// ---------- End of the event ----------

function renderMuteAll() {
  const online = app.state.amps.filter((amp) => amp.online);
  const allMuted =
    online.length > 0 && online.every((amp) => amp.channels.every((channel) => channel.muted));
  const canRestore = app.state.regie.alles_stumm;
  const node = $('#mute-all');
  node.dataset.restore = allMuted && canRestore ? 'yes' : '';
  setText(node, allMuted && canRestore ? 'Wieder an …' : 'Alles stumm …');
  node.disabled = !app.unlocked || !online.length || (allMuted && !canRestore);
}

function askMuteAll() {
  const { amps } = app.state;
  // During a job of the setup the program reaches the amplifier, too
  const isReachable = (amp) => amp.online || amp.leih;
  const names = amps.filter(isReachable).map(ampName);
  const missing = amps.filter((amp) => !isReachable(amp)).map(ampName);
  const result = missing.length
    ? element('p', 'danger', 'Nicht erreichbar, spielen vielleicht weiter: ' + missing.join(', '))
    : element('p', 'small', 'Die ganze Anlage ist danach sofort still.');
  openDialog(
    'Alle Ausgänge stumm schalten?',
    element('p', '', 'Betroffen: ' + names.join(', ')),
    result,
    ['Alles stumm', () => post('/alles/stumm', { an: true }), 'mute active'],
  );
}

function askRestoreAll() {
  openDialog(
    'Wieder öffnen?',
    element('p', 'small', 'Es gehen die Ausgänge auf, die beim letzten „Alles stumm“ offen waren.'),
    ['Öffnen', () => post('/alles/stumm', { an: false }), 'primary'],
  );
}

$('#mute-all').onclick = () => ($('#mute-all').dataset.restore ? askRestoreAll() : askMuteAll());

function quitResultText(result, restored) {
  const unsaved = result.nicht_gespeichert;
  const warning = unsaved ? ` Die letzten Änderungen sind nicht gespeichert: ${unsaved}.` : '';
  if (result.offen.length) {
    return `Nicht zurückgestellt: ${result.offen.join(', ')}. Bitte am Gerät prüfen.${warning}`;
  }
  const state = restored
    ? 'Alle Amps stehen wieder wie beim Programmstart. Stumme Ausgänge sind stumm geblieben.'
    : 'Alle Amps behalten ihren jetzigen Stand.';
  return state + warning;
}

async function quit(restore) {
  showMessage('Beende …', true);
  const result = await post('/ende', { zurueck: restore });
  if (!result) {
    return;
  }
  app.terminated = true;
  const panel = element('div', 'panel');
  panel.style = 'max-width:560px;margin:12vh auto';
  panel.append(
    element('h1', '', 'Programm beendet'),
    element('p', '', quitResultText(result, restore)),
    element('p', 'small', 'Dieses Fenster kannst du schließen.'),
  );
  document.body.replaceChildren(panel);
}

/** What "Stand vom Programmstart" means for the outputs. */
function restoreNotes() {
  const louder = app.state.regie.ende_lauter;
  const notes = [
    element('p', 'small', 'Beim Stand vom Programmstart bleiben stumme Ausgänge stumm.'),
  ];
  if (louder.length) {
    notes.push(element('p', 'danger', 'Dabei werden offene Ausgänge lauter:'), riskList(louder));
  }
  return notes;
}

$('#quit').onclick = () => {
  if (SITE.quitNote) {
    showMessage(SITE.quitNote, true);
    return;
  }
  openDialog(
    'Programm beenden?',
    element('p', '', 'Die Amps spielen weiter. Beobachtung und Aufzeichnung hören auf.'),
    ...restoreNotes(),
    ['Alles auf den Stand vom Programmstart', () => quit(true)],
    ['Beenden, Stand behalten', () => quit(false), 'primary'],
  );
};

// ---------- Network and search ----------

function networkText() {
  const { netz, adresse } = app.state;
  if (!netz) {
    return 'Aus: Nur dieser Rechner kann bedienen.';
  }
  const addresses = adresse.join(' oder ') || 'keine Netzadresse gefunden';
  const warning = $('#access-settings').dataset.password
    ? ''
    : '. Achtung: Ohne Passwort kann jeder in diesem Netz alles bedienen.';
  return 'Im selben Netz im Browser öffnen: ' + addresses + warning;
}

function searchText() {
  const { fehler, sucht, ohne_ipd: noIpd } = app.state;
  const status = fehler || (sucht ? 'Suche läuft …' : '');
  return [status, noIpd ? NO_IPD_HELP : ''].filter(Boolean).join(' ');
}

$('#network-access').onchange = (event) => post('/netz', { an: event.target.checked });

$('#search-amps').onclick = async () => {
  showMessage('Suche …', true);
  const result = await post('/anlage/suchen');
  if (result) {
    const count = app.state.amps.filter((amp) => amp.online).length;
    showMessage(result.fehler_suche || count + ' Amps verbunden', !result.fehler_suche);
  }
};

$('#add-amp').onclick = async () => {
  const address = $('#add-amp-ip').value.trim();
  if (await post('/anlage/ip', { amp: $('#add-amp-type').value, ip: address })) {
    $('#add-amp-ip').value = '';
    showMessage('Hinzugefügt, ich verbinde', true);
  }
};

$('#unit-toggle').onclick = () => {
  app.showWatts = !app.showWatts;
  remember('einheit', app.showWatts ? 'W' : 'V');
};

// ---------- Snapshots ----------

function clearComparison() {
  $('#load-snapshot').hidden = true;
  $('#snapshot-diff').textContent = '';
}

function renderSnapshots() {
  const names = app.state.regie.staende;
  const list = $('#snapshot-list');
  const selected = list.value;
  rebuildIfChanged(list, names.join('\n'), () => {
    list.replaceChildren(...names.map((name) => new Option(name, name)));
    if (names.includes(selected)) {
      list.value = selected;
    } else {
      clearComparison();
    }
  });
  list.hidden = $('#compare-snapshot').hidden = !names.length;
}

/** Lines of the list on the page. The program only loads what is listed. */
let shownDifferences = [];

function showDifferences(lines) {
  shownDifferences = lines;
  const texts = lines.length ? lines : ['Kein Unterschied zu jetzt'];
  $('#snapshot-diff').replaceChildren(...texts.map((line) => element('li', '', line)));
  $('#load-snapshot').hidden = !lines.length;
}

$('#save-snapshot').onclick = async () => {
  if (await post('/stand/speichern', { name: $('#snapshot-name').value })) {
    $('#snapshot-name').value = '';
    showMessage('Gemerkt', true);
  }
};

$('#snapshot-list').onchange = clearComparison;

$('#compare-snapshot').onclick = async () => {
  const name = $('#snapshot-list').value;
  const result = await post('/stand/vergleich', { name });
  if (result && name === $('#snapshot-list').value) {
    showDifferences(result.zeilen);
  }
};

$('#load-snapshot').onclick = async () => {
  const request = { name: $('#snapshot-list').value, zeilen: shownDifferences };
  const result = await post('/stand/laden', request);
  if (result?.zeilen) {
    showDifferences(result.zeilen);
    showMessage('Nicht geladen: Inzwischen hat sich etwas geändert. Bitte die neue Liste ansehen');
    return;
  }
  if (result) {
    showMessage('Geladen', true);
  }
  clearComparison();
};

// ---------- Preset library ----------

$('#export-library').onclick = () => {
  const link = element('a');
  link.href = '/bibliothek.zip';
  link.download = 'Ampsteuerung_Bibliothek.zip';
  link.click();
};

$('#import-library').onclick = () => $('#library-file').click();

function readAsBase64(file) {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1] || '');
    reader.readAsDataURL(file);
  });
}

function importResultText(result) {
  const counts = `${result.neu} neu, ${result.ersetzt} ersetzt, ` + `${result.gleich} unverändert`;
  const skipped = result.uebergangen;
  return skipped.length ? `${counts}, nicht lesbar: ${skipped.join(', ')}` : counts;
}

$('#library-file').onchange = async (event) => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file) {
    return;
  }
  if (file.size > MAX_LIBRARY_BYTES) {
    showMessage('Die Datei ist zu groß');
    return;
  }
  const result = await post('/bib/einlesen', { daten: await readAsBase64(file) });
  if (result) {
    showMessage(importResultText(result), !result.uebergangen.length);
    const setup = $('#setup');
    if (setup.src) {
      setup.contentWindow.setupPage?.fetchLibrary();
    }
  }
};

// ---------- Recordings and log ----------

function recordingLink(file) {
  const link = element('a', '', `${file.name} (${file.kb} KB)`);
  link.href = '/datei/' + encodeURIComponent(file.name);
  link.download = file.name;
  link.style.cssText = 'display:block;color:var(--ac);padding:8px 0';
  return link;
}

export async function loadRecordings() {
  try {
    const files = await (await fetch('/dateien')).json();
    $('#recordings').replaceChildren(...files.slice(0, MAX_LISTED_FILES).map(recordingLink));
  } catch {
    // Connection problems are already shown by the regular poll
  }
}

function renderLog() {
  const lines = app.state.regie.log.map((entry) => entry.join('  ')).reverse();
  const list = $('#log');
  rebuildIfChanged(list, lines[0] + lines.length, () =>
    list.replaceChildren(...lines.map((line) => element('li', '', line))),
  );
}

$('#write-back').onchange = (event) => post('/sperre', { an: event.target.checked });

export function renderProgramPage() {
  renderMuteAll();
  renderSnapshots();
  renderLog();
  $('#write-back').checked = Boolean(app.state.regie.sperre);
  $('#network-access').checked = app.state.netz;
  for (const selector of [
    '#save-snapshot',
    '#load-snapshot',
    '#write-back',
    '#quit',
    '#network-access',
  ]) {
    $(selector).disabled = !app.unlocked;
  }
  setText($('#search-status'), searchText());
  setText($('#network-address'), networkText());
  setText($('#unit-toggle'), app.showWatts ? 'Anzeige: Watt' : 'Anzeige: Volt');
}
