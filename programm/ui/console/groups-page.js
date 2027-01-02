// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Groups page: input EQ per group, and assignment of channels to groups.

import { ampName, app, groups, post, showMessage } from './app.js';
import { $, button, element, row, setClass, setText, spacer } from '../shared/dom.js';
import { eqChartSvg, frequencyAt, MAX_GAIN_DB, pointInChart, xOfFrequency } from './eq-chart.js';
import { decibels, frequency, oneDecimal } from '../shared/format.js';
import { alsoAffectedChannels, bypassedInputs } from './input-routing.js';
import { channelTitle, countChannels, summarizeGroup } from './overview.js';
import { forgetTouch, openDialog, recentlyTouched, slider, throttle, touch } from './widgets.js';

const BAND_COUNT = 4;
const LOWEST_Q = 0.4;
const Q_RATIO = 62.5; // 0.4 to 25
const EQ_KEY = 'eq';
const MAX_NAME_LENGTH = 24;

let view = null;
let selectedGroup = null;
const selectedBands = {};
/** Changes of the assignment, not sent yet. They survive a change of the page. */
let assignment = createDraft();
let assignmentOpen = false;
let moreOpen = false;

const currentGroup = () => groups()[selectedGroup];
const currentBand = () => selectedBands[selectedGroup] || 0;
const sendEq = (change) => post('/gruppe/eq', { gruppe: selectedGroup, ...change });
const sendBand = throttle((band, change) => sendEq({ band, ...change }));

export function selectGroup(name) {
  selectedGroup = name;
  forgetTouch(EQ_KEY);
}

/** The sliders must show the new band at once: plus and minus start from what they show. */
function selectBand(band) {
  if (band !== currentBand()) {
    selectedBands[selectedGroup] = band;
    forgetTouch(EQ_KEY);
  }
}

export function closeGroupsPage() {
  view = null;
}

/** groupOf: { channel: group } */
function createDraft() {
  return { newNames: [], groupOf: {}, typedName: '' };
}

// ---------- Equalizer ----------

const qAt = (position) => Math.round(LOWEST_Q * 10 * Q_RATIO ** (position / 100)) / 10;
const positionOfQ = (q) => (100 * Math.log(q / LOWEST_Q)) / Math.log(Q_RATIO);

const BAND_CONTROLS = [
  {
    field: 'hz',
    label: 'Frequenz',
    range: { min: 0, max: 1000, step: 4 },
    fromSlider: (position) => frequencyAt(position / 1000),
    toSlider: xOfFrequency,
    format: frequency,
  },
  {
    field: 'db',
    label: 'Anhebung',
    range: { min: -MAX_GAIN_DB, max: MAX_GAIN_DB, step: 0.5 },
    fromSlider: Number,
    toSlider: (gain) => gain,
    format: decibels,
  },
  {
    field: 'q',
    label: 'Güte',
    range: { min: 0, max: 100, step: 2 },
    fromSlider: qAt,
    toSlider: positionOfQ,
    format: oneDecimal,
  },
];

function createBandControl({ field, label, range, fromSlider, format }) {
  const root = element('div', 'value-line band-control');
  const value = element('span');
  const control = slider({ key: EQ_KEY, label, ...range }, (position) =>
    sendBand(currentBand(), { [field]: fromSlider(position) }),
  );
  control.show = (position) => setText(value, format(fromSlider(position)));
  root.append(element('span', '', label), control, value);
  return { root, control };
}

function createChart(controls) {
  const chart = element('div');
  chart.style.touchAction = 'pan-y';
  let draggedBand = null;
  chart.onpointerdown = (event) => {
    const band = event.target.dataset?.band;
    if (band === undefined || !app.unlocked) {
      return;
    }
    const alreadySelected = Number(band) === currentBand();
    selectBand(Number(band));
    // By touch the first tap only selects, so a swipe cannot move a band by accident
    if (event.pointerType === 'mouse' || alreadySelected) {
      draggedBand = Number(band);
      chart.setPointerCapture(event.pointerId);
    }
    renderGroupsPage();
  };
  chart.onpointermove = (event) => {
    if (draggedBand === null) {
      return;
    }
    const point = pointInChart(chart, event);
    touch(EQ_KEY);
    for (const { field, toSlider } of BAND_CONTROLS) {
      if (field in point) {
        const { control } = controls[field];
        control.input.value = toSlider(point[field]);
        control.show(control.input.value);
      }
    }
    sendBand(draggedBand, point);
  };
  chart.onpointerup = chart.onpointercancel = () => (draggedBand = null);
  return chart;
}

function createNameInput(label) {
  const input = element('input');
  input.maxLength = MAX_NAME_LENGTH;
  input.setAttribute('aria-label', label);
  return input;
}

function askRename() {
  const oldName = selectedGroup;
  const input = createNameInput('Neuer Name');
  input.value = oldName;
  input.style.width = '100%';
  const rename = async () => {
    const newName = input.value.trim();
    if (newName === oldName) {
      return true;
    }
    if (
      !isUsableName(newName) ||
      !(await post('/gruppe/name', { gruppe: oldName, neu: newName }))
    ) {
      return false;
    }
    followRename(oldName, newName);
    return true;
  };
  openDialog('Gruppe umbenennen', input, ['Umbenennen', rename, 'primary']);
  input.select();
}

function followRename(oldName, newName) {
  selectGroup(newName);
  selectedBands[newName] = selectedBands[oldName];
  for (const [channel, name] of Object.entries(assignment.groupOf)) {
    if (name === oldName) {
      assignment.groupOf[channel] = newName;
    }
  }
}

function createMorePanel(copy, flat) {
  const root = element('details');
  const rename = button('Umbenennen …', askRename);
  const buttons = row(copy, flat, rename);
  buttons.style.margin = '8px 0';
  root.append(
    element('summary', 'small', 'Mehr'),
    buttons,
    element(
      'p',
      'small',
      'Wirkt auf die Eingänge, die diese Gruppe speisen. Das Boxen-Setup in den Ausgängen ' +
        'bleibt unberührt, Tops und Subs bleiben also aufeinander abgestimmt.',
    ),
  );
  root.open = moreOpen;
  root.ontoggle = () => (moreOpen = root.open);
  return { root, rename };
}

function createBandButtons() {
  return Array.from({ length: BAND_COUNT }, (_, band) =>
    button('', () => {
      selectBand(band);
      renderGroupsPage();
    }),
  );
}

function createEqualizer() {
  const versionA = button('Alt (A)', () => sendEq({ seite: 'A' }));
  const versionB = button('Neu (B)', () => sendEq({ seite: 'B' }));
  const versions = element('span', 'segmented');
  versions.append(versionA, versionB);
  const enabled = button('', () => sendEq({ ein: !currentGroup().ein }));
  const copy = button('', () => sendEq({ kopie: true }));
  const flat = button('Flach', () => sendEq({ flach: true }));
  const status = element('span', 'small');
  const bands = createBandButtons();
  const bandRow = element('div', 'band-buttons');
  bandRow.append(...bands);

  const controls = Object.fromEntries(
    BAND_CONTROLS.map((definition) => [definition.field, createBandControl(definition)]),
  );
  const controlRows = element('div');
  controlRows.style.cssText = 'display:grid;gap:2px';
  controlRows.append(...Object.values(controls).map((control) => control.root));

  const alsoAffected = element('p', 'notice small');
  const bypassed = element('div', 'notice row');
  const bypassedText = element('span', 'spacer');
  const enableInputs = button('Eingangs-EQ einschalten …', askEnableInputs, 'primary');
  bypassed.append(bypassedText, enableInputs);
  const resend = button('Gruppen-EQ neu senden', () => post('/nachsenden'), 'primary');
  const chart = createChart(controls);
  const more = createMorePanel(copy, flat);
  const panel = element('div', 'panel');
  panel.append(
    row(versions, enabled, spacer(), status),
    chart,
    bandRow,
    controlRows,
    alsoAffected,
    bypassed,
    more.root,
    resend,
  );
  return {
    panel,
    versionA,
    versionB,
    enabled,
    copy,
    flat,
    rename: more.rename,
    status,
    bands,
    controls,
    chart,
    alsoAffected,
    bypassed,
    bypassedText,
    enableInputs,
    resend,
  };
}

const describeFilter = (filter) =>
  filter.art
    ? `${filter.art} ${frequency(Math.round(filter.hz))}`
    : `${frequency(Math.round(filter.hz))} ${decibels(filter.db)}`;

/** Lists the old filters first: they start to work together with the group EQ. */
function askEnableInputs() {
  const inputs = bypassedInputs(currentGroup());
  const withFilters = inputs.filter((input) => input.oldFilters.length);
  const list = element('ul', 'log');
  list.append(
    ...withFilters.map(({ label, oldFilters }) =>
      element('li', '', `${label}: ${oldFilters.map(describeFilter).join(', ')}`),
    ),
  );
  const names = element('p', '', inputs.map((input) => input.label).join(', '));
  const undoNote = '„Rückgängig“ schaltet wieder aus.';
  const explanation = withFilters.length
    ? [
        element('p', '', 'Diese Filter stehen noch im Preset und wirken dann sofort mit:'),
        list,
        element(
          'p',
          'small',
          'Ändern oder löschen kannst du sie im Setup unter „Eingangs-EQ“. ' + undoNote,
        ),
      ]
    : [
        element(
          'p',
          'small',
          'Im Preset stehen dort keine weiteren Filter. Es wirkt nur der Gruppen-EQ.',
        ),
        element('p', 'small', undoNote),
      ];
  openDialog('Eingangs-EQ einschalten?', names, ...explanation, [
    'Einschalten',
    () => post('/gruppe/eingang', { gruppe: selectedGroup }),
    'primary',
  ]);
}

function eqStatusText(group) {
  const summary = summarizeGroup(group);
  if (summary.missing) {
    return countChannels(summary.missing) + ' nicht da';
  }
  return summary.sending ? 'sendet …' : 'bestätigt';
}

function updateNotices(equalizer, group) {
  const affected = alsoAffectedChannels(group);
  equalizer.alsoAffected.hidden = !affected.length;
  setText(
    equalizer.alsoAffected,
    `Dieser EQ gilt auch für: ${affected.join(', ')}. Sie kommen aus denselben Eingängen.`,
  );
  const bypassed = bypassedInputs(group);
  equalizer.bypassed.hidden = !bypassed.length;
  setText(
    equalizer.bypassedText,
    'Der Eingangs-EQ ist im Preset ausgeschaltet, der Gruppen-EQ wirkt dort nicht: ' +
      bypassed.map((input) => input.label).join(', '),
  );
  equalizer.resend.hidden = !app.state.amps.some((amp) => amp.eq_neu || amp.eq_fremd);
}

function updateBands(equalizer, bands) {
  const selected = currentBand();
  equalizer.bands.forEach((node, i) => {
    const { hz, db } = bands[i];
    setText(node, `${i + 1}\n${db ? frequency(hz) + '\n' + decibels(db) : 'frei'}`);
    setClass(node, i === selected ? 'selected' : '');
  });
  if (!recentlyTouched(EQ_KEY)) {
    for (const { field, toSlider } of BAND_CONTROLS) {
      equalizer.controls[field].control.setValue(toSlider(bands[selected][field]));
    }
  }
}

function updateEqualizer(equalizer, group) {
  const usesA = group.seite === 'A';
  const active = group[group.seite];
  const other = group[usesA ? 'B' : 'A'];
  setClass(equalizer.versionA, usesA ? 'selected' : '');
  setClass(equalizer.versionB, usesA ? '' : 'selected');
  setText(equalizer.copy, usesA ? 'A nach B kopieren' : 'B nach A kopieren');
  setText(equalizer.enabled, group.ein ? 'EQ ist ein' : 'EQ ist aus');
  setClass(equalizer.enabled, group.ein ? '' : 'mute active');
  setText(equalizer.status, eqStatusText(group));
  updateNotices(equalizer, group);
  updateBands(equalizer, active);

  const { versionA, versionB, copy, enabled, flat, rename, resend, enableInputs } = equalizer;
  for (const node of [versionA, versionB, copy, enabled, flat, rename, resend, enableInputs]) {
    node.disabled = !app.unlocked;
  }
  for (const { control } of Object.values(equalizer.controls)) {
    control.setDisabled(!app.unlocked);
  }
  const hasCvr = group.kanaele.some((key) => key.startsWith('CVR'));
  const data = { active, other, enabled: group.ein, selected: currentBand(), hasCvr };
  const signature = JSON.stringify(data);
  if (equalizer.drawn !== signature) {
    equalizer.drawn = signature;
    equalizer.chart.innerHTML = eqChartSvg(data);
  }
}

// ---------- Assignment of channels ----------

const assignmentNames = () => [...new Set([...Object.keys(groups()), ...assignment.newNames])];

/** Only what was changed here counts. Another device can change the groups meanwhile. */
function assignedGroup(key) {
  const current = Object.entries(groups()).find(([, group]) => group.kanaele.includes(key));
  const chosen = assignment.groupOf[key];
  // The chosen group can be gone by now
  const isPossible = chosen === '' || assignmentNames().includes(chosen);
  return (isPossible ? chosen : current?.[0]) ?? '';
}

/** Explains what is wrong with the name of a new group. */
function isUsableName(name) {
  let problem = '';
  if (!name) {
    problem = 'Bitte einen Namen eingeben';
  } else if (/[<>&"]/.test(name)) {
    problem = 'Diese Zeichen gehen im Namen nicht: < > & "';
  } else if (assignmentNames().includes(name)) {
    problem = `„${name}“ gibt es schon`;
  }
  if (problem) {
    showMessage(problem);
  }
  return !problem;
}

function createAssignmentRow(amp, channel) {
  const label = element(
    'label',
    'assignment-row',
    `${ampName(amp)} · ${channelTitle(amp, channel)}`,
  );
  const select = element('select');
  select.append(
    new Option('keine Gruppe', ''),
    ...assignmentNames().map((name) => new Option(name, name)),
  );
  select.value = assignedGroup(channel.key);
  select.onchange = () => {
    assignment.groupOf[channel.key] = select.value;
    updateDraftNote();
  };
  label.append(select);
  return label;
}

async function applyAssignment() {
  const newGroups = {};
  const keys = app.state.amps.flatMap((amp) => amp.channels.map((channel) => channel.key));
  for (const name of assignmentNames()) {
    const channels = keys.filter((key) => assignedGroup(key) === name);
    if (channels.length) {
      newGroups[name] = channels;
    }
  }
  const empty = assignment.newNames.find((name) => !newGroups[name]);
  if (empty) {
    showMessage(`„${empty}“ hat noch keinen Kanal. Bitte oben einen zuordnen.`);
    return;
  }
  if (!Object.keys(newGroups).length) {
    showMessage('Mindestens eine Gruppe braucht Kanäle');
    return;
  }
  if (await post('/gruppen', { gruppen: newGroups })) {
    discardAssignment();
    showMessage('Gruppen übernommen', true);
  }
}

const hasDraft = () => assignment.newNames.length > 0 || Object.keys(assignment.groupOf).length > 0;

function updateDraftNote() {
  view.assignment.draftNote.hidden = !hasDraft();
}

function discardAssignment() {
  assignment = createDraft();
  closeGroupsPage();
  app.render();
}

function createNewGroupField(onAdded) {
  const input = createNameInput('Name der neuen Gruppe');
  input.placeholder = 'Neue Gruppe, z. B. Subs';
  input.value = assignment.typedName;
  input.oninput = () => (assignment.typedName = input.value);
  const add = () => {
    const name = input.value.trim();
    if (isUsableName(name)) {
      assignment.newNames.push(name);
      input.value = assignment.typedName = '';
      onAdded();
    }
  };
  input.onkeydown = (event) => {
    if (event.key === 'Enter') {
      add();
    }
  };
  return { input, add: button('Anlegen', add) };
}

function createAssignment() {
  const list = element('div');
  const drawList = () =>
    list.replaceChildren(
      ...app.state.amps.flatMap((amp) =>
        amp.channels.map((channel) => createAssignmentRow(amp, channel)),
      ),
    );
  const newGroup = createNewGroupField(() => {
    drawList();
    updateDraftNote();
  });
  const apply = button('Einteilung übernehmen', applyAssignment, 'primary');
  const draftNote = row(
    element('span', 'caution', 'Noch nicht übernommen'),
    button('Verwerfen', discardAssignment),
  );
  draftNote.hidden = !hasDraft();
  const root = element('details', 'panel');
  root.append(
    element('summary', '', 'Kanäle auf Gruppen verteilen'),
    element(
      'p',
      'small',
      'Ein Kanal gehört zu höchstens einer Gruppe. Leere Gruppen verschwinden.',
    ),
    list,
    row(newGroup.input, newGroup.add, apply, draftNote),
  );
  root.open = assignmentOpen;
  root.ontoggle = () => (assignmentOpen = root.open);
  drawList();
  return { root, apply, draftNote, nameInput: newGroup.input };
}

// ---------- Page ----------

function createPage(names, signature) {
  const tabs = element('div', 'row tabs');
  tabs.append(
    ...names.map((name) =>
      button(
        name,
        () => {
          selectGroup(name);
          renderGroupsPage();
        },
        name === selectedGroup ? 'selected' : '',
      ),
    ),
  );
  const equalizer = createEqualizer();
  const isTypingName = view && document.activeElement === view.assignment.nameInput;
  const assignmentPanel = createAssignment();
  $('#page-groups').replaceChildren(
    element('h1', '', 'Gruppen'),
    tabs,
    equalizer.panel,
    assignmentPanel.root,
  );
  if (isTypingName) {
    assignmentPanel.nameInput.focus(); // Another device has changed the groups meanwhile
  }
  return { signature, equalizer, assignment: assignmentPanel };
}

export function renderGroupsPage() {
  const names = Object.keys(groups());
  if (!names.includes(selectedGroup)) {
    selectedGroup = names[0];
  }
  const amps = app.state.amps.map((amp) => [amp.id, amp.name, amp.mess.kanalname]);
  const members = names.map((name) => groups()[name].kanaele);
  const signature = JSON.stringify([names, selectedGroup, amps, members]);
  if (view?.signature !== signature) {
    view = createPage(names, signature);
  }
  view.assignment.apply.disabled = !app.unlocked;
  const group = currentGroup();
  if (group) {
    updateEqualizer(view.equalizer, group);
  }
}
