// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Start of the user interface: navigation, header, lock and the regular poll.

import { checkAccess } from './access.js';
import { closeAmpPage, onOpenSetup, renderAmpPage } from './amp-page.js';
import { ampName, app, isTouchDevice, post, setUnlocked, showMessage, SITE } from './app.js';
import { noteAnswer } from './connection.js';
import { $, element, rebuildIfChanged, setClass, setText } from '../shared/dom.js';
import { closeGroupsPage, renderGroupsPage, selectGroup } from './groups-page.js';
import { ampStatusClass, onOpenEqualizer, renderGroupSheet, renderOverview } from './overview.js';
import { loadRecordings, renderProgramPage } from './program-page.js';
import { evaluateAmp } from './readings.js';

const AUTO_LOCK_MS = 2 * 60 * 1000;
const LOCKED_MESSAGE_MS = 2500;
/** More movement than this is scrolling, not tapping. */
const TAP_TOLERANCE_PX = 8;
const POLL_TIMEOUT_MS = 2500;
const POLL_INTERVALS_MS = { amp: 60, setup: 500, hidden: 1000, default: 120 };
/** Location hash (German, users have bookmarks) and the section it shows. */
const PAGE_SECTIONS = {
  uebersicht: '#page-overview',
  amp: '#page-amp',
  gruppen: '#page-groups',
  programm: '#page-program',
};

// ---------- Navigation ----------

function currentLocation() {
  try {
    const hash = decodeURIComponent(location.hash.slice(1));
    return /^(uebersicht|gruppen|setup|programm|amp\/.+)$/.test(hash) ? hash : 'uebersicht';
  } catch {
    return 'uebersicht'; // Damaged address, for example "#%"
  }
}

export const currentPage = () => currentLocation().split('/')[0];

function markCurrentLink() {
  for (const link of document.querySelectorAll('#nav a')) {
    if (decodeURIComponent(link.getAttribute('href').slice(1)) === currentLocation()) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  }
}

function showPage() {
  const page = currentPage();
  const inSetup = page === 'setup';
  for (const [name, selector] of Object.entries(PAGE_SECTIONS)) {
    $(selector).hidden = name !== page;
  }
  const setup = $('#setup');
  setup.hidden = !inSetup;
  $('#main').hidden = $('#undo').hidden = $('#lock-toggle').hidden = inSetup;
  if (inSetup && !setup.src) {
    setup.src = SITE.setupUrl || '/setup';
  }
  markCurrentLink();
  if (page === 'programm') {
    loadRecordings();
  }
  if (page !== 'gruppen') {
    closeGroupsPage();
  }
  if (page !== 'amp') {
    closeAmpPage();
  }
}

/** Returns false if none was open. */
function closeDialogs() {
  const dialogs = [...document.querySelectorAll('dialog[open]')];
  dialogs.forEach((dialog) => dialog.close());
  return dialogs.length > 0;
}

onhashchange = (event) => {
  // Behind a dialog the page can only change by the back button, which is meant for the dialog
  if (closeDialogs()) {
    history.pushState(null, '', event.oldURL);
    return;
  }
  showPage();
  $('#main').scrollTop = 0;
  if (app.state) {
    render();
  }
};

onOpenEqualizer((groupName) => {
  selectGroup(groupName);
  location.hash = 'gruppen';
});

/** Opens the setup page with this amplifier, once the page is loaded. */
onOpenSetup((amp) => {
  const target = { amp: amp.typ, ip: amp.ip, name: amp.name };
  location.hash = 'setup';
  let attempts = 0;
  const timer = setInterval(() => {
    const page = $('#setup').contentWindow?.setupPage;
    attempts += 1;
    if (page?.isReady()) {
      clearInterval(timer);
      page.editAmp(target);
    } else if (attempts > 60) {
      clearInterval(timer);
    }
  }, 100);
});

$('#status').onclick = () => (location.hash = 'uebersicht');
$('#open-setup').onclick = () => (location.hash = 'setup');

// ---------- Header ----------

function statusText({ amps, alarmed, noticed, limiting }) {
  if (!amps.length) {
    return app.state.sucht ? 'Suche Amps …' : 'Noch keine Endstufe gefunden';
  }
  if (alarmed.length === 1) {
    return ampName(alarmed[0]) + ': ' + alarmed[0].alerts[0];
  }
  if (alarmed.length) {
    return alarmed.length + ' Amps brauchen dich';
  }
  if (noticed.length) {
    return noticed.length + (noticed.length > 1 ? ' Hinweise' : ' Hinweis');
  }
  if (limiting.length) {
    return 'Limiter arbeitet: ' + limiting.map(ampName).join(', ');
  }
  return amps.length > 1 ? `Alle ${amps.length} Amps in Ordnung` : 'Alles in Ordnung';
}

function statusDotClass({ amps, alarmed, noticed }) {
  if (alarmed.length) {
    return 'dot error';
  }
  return noticed.length || !amps.length ? 'dot warning' : 'dot';
}

function renderStatus() {
  const { amps } = app.state;
  const status = {
    amps,
    alarmed: amps.filter((amp) => amp.alerts.length),
    noticed: amps.filter((amp) => !amp.alerts.length && amp.notices.length),
    limiting: amps.filter((amp) => amp.channels.some((channel) => channel.limiting)),
  };
  const node = $('#status');
  const text = statusText(status);
  const dotClass = statusDotClass(status);
  rebuildIfChanged(node, dotClass + text, () => {
    node.replaceChildren(element('span', dotClass), element('span', '', text));
    node.classList.toggle('danger', status.alarmed.length > 0);
  });
}

function renderAmpLinks() {
  const { amps } = app.state;
  const list = $('#nav-amps');
  rebuildIfChanged(list, amps.map((amp) => amp.id).join(), () => {
    list.replaceChildren(
      ...amps.map((amp) => {
        const link = element('a');
        link.href = '#amp/' + amp.id;
        link.append(element('span', 'dot'), element('span'));
        return link;
      }),
    );
    markCurrentLink();
  });
  amps.forEach((amp, i) => {
    const link = list.children[i];
    setClass(link.firstChild, ampStatusClass(amp));
    setText(link.lastChild, ampName(amp));
  });
}

function renderHeader() {
  renderStatus();
  renderAmpLinks();
  $('#undo').disabled = !app.unlocked || !app.state.regie.zurueck;
  const lock = $('#lock-toggle');
  setText(lock, app.unlocked ? 'Sperren' : 'Bedienen');
  lock.classList.toggle('primary', !app.unlocked);
  lock.title = app.unlocked
    ? 'Schützt vor versehentlichem Verstellen an diesem Gerät'
    : 'Regler und Mute freigeben';
}

const renderers = {
  uebersicht: renderOverview,
  amp: () => renderAmpPage(currentLocation().slice('amp/'.length)),
  gruppen: renderGroupsPage,
  programm: renderProgramPage,
};

function render() {
  for (const amp of app.state.amps) {
    if (!amp.channels) {
      evaluateAmp(amp);
    }
  }
  renderHeader();
  renderGroupSheet();
  renderers[currentPage()]?.();
  const { version } = app.state;
  setText(
    $('#version'),
    SITE.versionNote ? version + ' ' + SITE.versionNote : 'Version ' + version,
  );
}

app.render = render;

// ---------- Lock against accidental changes ----------

let pointerStart = null;
let lastActivity = Date.now();

function hintLocked() {
  showMessage('Gesperrt: erst oben auf „Bedienen“ drücken', false, LOCKED_MESSAGE_MS);
  const lock = $('#lock-toggle');
  lock.classList.remove('attention');
  void lock.offsetWidth; // Forces a layout, otherwise the animation does not start again
  lock.classList.add('attention');
}

const isTap = (event, start) =>
  start &&
  Math.hypot(event.clientX - start.clientX, event.clientY - start.clientY) <= TAP_TOLERANCE_PX;

addEventListener(
  'pointerdown',
  (event) => {
    pointerStart = event;
    lastActivity = Date.now();
  },
  true,
);

// Disabled controls get no click events, so look for them below the pointer
addEventListener(
  'pointerup',
  (event) => {
    const start = pointerStart;
    pointerStart = null;
    if (app.unlocked || !app.state || !isTap(event, start)) {
      return;
    }
    const control = document
      .elementsFromPoint(event.clientX, event.clientY)
      .find((node) => node.matches('button:disabled,input:disabled'));
    if (control?.closest('#main')) {
      hintLocked();
    }
  },
  true,
);

if (isTouchDevice) {
  setInterval(() => {
    if (app.unlocked && Date.now() - lastActivity > AUTO_LOCK_MS) {
      setUnlocked(false);
    }
  }, 5000);
}

$('#undo').onclick = () => post('/undo');
$('#lock-toggle').onclick = () => setUnlocked(!app.unlocked);

// ---------- Regular poll ----------

async function poll() {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), POLL_TIMEOUT_MS);
  try {
    const response = await fetch('/stand', { signal: abort.signal });
    if (response.status === 401) {
      noteAnswer();
      await checkAccess();
      return;
    }
    app.state = await response.json();
    app.clockOffset = app.state.zeit - Date.now();
  } catch {
    return; // connection.js warns if this goes on
  } finally {
    clearTimeout(timer);
  }
  noteAnswer();
  render();
}

async function pollForever() {
  while (!app.terminated) {
    try {
      await poll();
    } catch (error) {
      console.error(error); // A faulty display must not stop the monitoring
    }
    const interval = document.hidden ? 'hidden' : currentPage();
    const wait = POLL_INTERVALS_MS[interval] ?? POLL_INTERVALS_MS.default;
    await new Promise((resolve) => setTimeout(resolve, wait));
  }
}

showPage();
checkAccess();
pollForever();
