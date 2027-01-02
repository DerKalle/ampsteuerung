// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Page of a single amplifier.

import { ampName, app, findAmp, isCvr, loadOf, post, setLoad, showMessage } from './app.js';
import {
  $,
  button,
  element,
  rebuildIfChanged,
  recall,
  remember,
  row,
  setClass,
  setText,
  spacer,
} from '../shared/dom.js';
import { decibels, formatDecimal, oneDecimal, parseDecimal } from '../shared/format.js';
import { drawHistory } from './history.js';
import { ampStatusClass, channelTitle, fullChannelName, toggleMute } from './overview.js';
import { askPower } from './power.js';
import { holdMaximum } from './readings.js';
import { meter, slider, updateMuteButton } from './widgets.js';

const HISTORY_REFRESH_MS = 5000;
const PERIODS = [
  [10, '10 Minuten'],
  [30, '30 Minuten'],
  [120, '2 Stunden'],
  [360, '6 Stunden'],
];
const SUB_LIMITER_NOTE =
  ' · An Sub-Kanälen meldet die CVR ihren Limiter nach einer Pause oft erst nach rund 20 s. ' +
  'Bis dahin zählt die Dauerleistung.';

let view = null;
let openSetup = () => {};

export const onOpenSetup = (callback) => (openSetup = callback);
export const closeAmpPage = () => (view = null);

function createLoadField() {
  const label = element('label', 'row small', 'Last je Kanal');
  const input = element('input');
  Object.assign(input, { inputMode: 'decimal', maxLength: 5 });
  input.style.cssText = 'width:70px;min-height:36px';
  input.title = 'Nur für die Wattanzeige, an der Endstufe ändert sich nichts';
  input.onfocus = () => input.select();
  input.onchange = () => {
    const ohms = parseDecimal(input.value);
    if (ohms >= 1 && ohms <= 100) {
      setLoad(input.dataset.channel, ohms);
    } else {
      showMessage('Last: 1 bis 100 Ω');
    }
    input.blur();
    input.value = formatDecimal(loadOf(input.dataset.channel));
  };
  input.onkeydown = (event) => {
    if (event.key === 'Enter') {
      input.blur();
    }
  };
  label.append(input, 'Ω');
  return { label, input };
}

function createNumbers(cvr) {
  const root = element('div', 'numbers');
  const values = {};
  for (const [key, title] of [
    ['average', 'Ø 30 s'],
    ['peak', 'Spitze'],
    ['headroom', 'Reserve'],
  ]) {
    const cell = element('div');
    values[key] = element('span');
    cell.append(element('small', '', title), values[key]);
    cell.hidden = !cvr && key !== 'peak'; // The IPD reports nothing for the other two
    root.append(cell);
  }
  return { root, values };
}

function createGainRow(amp, index) {
  const cvr = isCvr(amp);
  const value = element('span');
  const gain = slider(
    {
      key: `${amp.id} gain ${index}`,
      label: 'Pegel Kanal ' + (index + 1),
      min: cvr ? -60 : -48,
      max: 0,
      step: 0.5,
    },
    (level) => post('/setzen', { amp: amp.id, p: 'gain/' + index, wert: level }),
  );
  gain.show = (level) => setText(value, oneDecimal(level) + ' dB');
  const root = element('div', 'value-line wide');
  root.append(element('span', '', cvr ? 'Volume' : 'Gain'), gain, value);
  return { root, gain };
}

function createChannel(amp, index) {
  const cvr = isCvr(amp);
  const root = element('div', 'channel-panel collapsed');
  const title = element('h2');
  const mute = button('Mute', () => toggleMute(amp.id, index), 'mute');
  const header = row(title, spacer(), mute);
  header.classList.add('channel-header');
  header.onclick = (event) => {
    if (!event.target.closest('button')) {
      root.classList.toggle('collapsed');
    }
  };
  const output = meter();
  const status = element('div', 'small');
  const details = element('div', 'channel-details');
  const numbers = createNumbers(cvr);
  const inputs = element('div');
  inputs.style.cssText = 'display:grid;gap:6px';
  const gainRow = createGainRow(amp, index);
  details.append(numbers.root, inputs, gainRow.root);
  const load = cvr ? createLoadField() : null;
  if (load) {
    details.append(load.label);
  }
  root.append(header, output, status, details);
  return {
    root,
    title,
    mute,
    output,
    status,
    inputs,
    numbers: numbers.values,
    gain: gainRow.gain,
    loadInput: load?.input,
  };
}

function createHistoryPanel() {
  const panel = element('div', 'panel');
  const charts = element('div');
  const period = element('select');
  period.setAttribute('aria-label', 'Zeitraum');
  period.append(...PERIODS.map(([minutes, label]) => new Option(label, minutes)));
  period.value = recall('zeit') || '30';
  period.onchange = () => {
    remember('zeit', period.value);
    refreshHistory();
  };
  panel.append(row(element('h2', '', 'Verlauf'), spacer(), period), charts);
  return { panel, charts, period };
}

function createPage(amp) {
  const dot = element('span', 'dot');
  const title = element('h1');
  const preset = element('span', 'small');
  const setup = button('Im Setup bearbeiten', () => openSetup(findAmp(amp.id)));
  const power = button('', () => askPower(amp.id));
  const messages = element('div', 'alarm');
  const channelGrid = element('div', 'channel-grid');
  const channels = Array.from({ length: amp.kanaele }, (_, index) => createChannel(amp, index));
  channelGrid.append(...channels.map((channel) => channel.root));
  const history = createHistoryPanel();
  const info = element('p', 'small');
  $('#page-amp').replaceChildren(
    row(dot, title, preset, spacer(), setup, power),
    messages,
    channelGrid,
    history.panel,
    info,
  );
  return { id: amp.id, dot, title, preset, setup, power, messages, channels, history, info };
}

function inputLines(amp, channel) {
  if (!isCvr(amp)) {
    return [{ label: 'Eingang', level: channel.inputLevel, text: channel.inputText }];
  }
  if (!channel.inputs.length) {
    return [{ label: 'kein Eingang', level: 0, text: '–' }];
  }
  return channel.inputs.map((input) => {
    const held = holdMaximum(`${channel.key} input ${input.index}`, input.level, 1000);
    let text = held > -60 ? Math.round(held) + ' dBu' : '–';
    if (input.clipping) {
      text = 'Clip';
    }
    return {
      label: 'Eingang ' + (input.index + 1),
      level: input.level > -60 ? (input.level + 60) / 84 : 0,
      text,
      mixerLevel: input.mixerLevel,
    };
  });
}

function createInputLine({ label, mixerLevel }) {
  const root = element('div', 'value-line');
  root.meter = meter('input');
  root.append(element('span', '', label), root.meter, element('span'));
  if (mixerLevel) {
    root.title = 'Mixer ' + decibels(mixerLevel);
  }
  return root;
}

function updateInputs(container, lines) {
  const signature = lines.map((line) => line.label + (line.mixerLevel || '')).join();
  rebuildIfChanged(container, signature, () =>
    container.replaceChildren(...lines.map(createInputLine)),
  );
  lines.forEach((line, i) => {
    const node = container.children[i];
    node.meter.update(line.level);
    setText(node.lastChild, line.text);
    setClass(node.lastChild, line.text === 'Clip' ? 'danger' : '');
  });
}

function updateChannel(parts, amp, channel) {
  setText(parts.title, channelTitle(amp, channel));
  updateMuteButton(parts.mute, {
    target: fullChannelName(amp, channel),
    muted: channel.muted,
    pending: channel.pending,
  });
  parts.mute.disabled = !app.unlocked || !amp.online;
  parts.output.classList.toggle('limiting', channel.limiting);
  parts.output.update(channel.outputLevel, channel.limiterMark, channel.averageMark);
  const showStatus = channel.fault || channel.limiting || channel.overRms || channel.inactive;
  setText(parts.status, showStatus ? channel.statusText || '–' : 'Kein Limiter aktiv');
  setClass(parts.status, 'small ' + channel.statusClass);
  setText(parts.numbers.average, channel.averageText);
  setText(parts.numbers.peak, channel.peakText);
  setText(parts.numbers.headroom, channel.headroomText);
  setClass(parts.numbers.headroom, channel.lowHeadroom && !channel.inactive ? 'caution' : '');
  updateInputs(parts.inputs, inputLines(amp, channel));
  const gain = amp.ist['gain/' + channel.index];
  if (gain !== undefined) {
    parts.gain.setValue(gain);
  }
  parts.gain.setDisabled(!app.unlocked || !amp.online);
  if (parts.loadInput && document.activeElement !== parts.loadInput) {
    parts.loadInput.dataset.channel = channel.name;
    parts.loadInput.value = formatDecimal(loadOf(channel.name));
  }
}

function presetText(amp) {
  if (!amp.online) {
    return '';
  }
  const temperature = amp.hottest ? ' · ' + Math.round(amp.hottest) + ' °C' : '';
  return (amp.standby ? 'Standby' : 'Preset ' + amp.presetName) + temperature;
}

function powerLabel(amp) {
  if (amp.isPreparingStandby) {
    return 'Standby abbrechen';
  }
  return amp.standby ? 'Einschalten' : 'In den Standby';
}

function infoText(amp) {
  const rate = amp.online ? ` · ${Math.round(amp.rate)} Messwerte je Sekunde` : '';
  const writeTime = amp.ms ? ` · Schreiben ${amp.ms} ms` : '';
  const hasSub = isCvr(amp) && amp.channels.some((channel) => channel.isSub);
  return `${amp.typ} · ${amp.ip}${rate}${writeTime}${hasSub ? SUB_LIMITER_NOTE : ''}`;
}

export function renderAmpPage(ampId) {
  const amp = findAmp(ampId);
  if (!amp) {
    view = null;
    const gone = 'Diese Endstufe gibt es nicht mehr';
    if ($('#page-amp').textContent !== gone) {
      $('#page-amp').replaceChildren(element('h1', '', gone));
    }
    return;
  }
  if (view?.id !== ampId) {
    view = createPage(amp);
    refreshHistory();
  }
  setText(view.title, ampName(amp));
  setClass(view.dot, ampStatusClass(amp));
  setText(view.preset, presetText(amp));
  setText(view.power, powerLabel(amp));
  const canSwitch = amp.online || amp.isPreparingStandby;
  view.power.disabled = !canSwitch || !(app.unlocked || amp.standby);
  view.setup.disabled = !amp.online;
  const messages = [...amp.alerts, ...amp.notices].join(' · ');
  view.messages.hidden = !messages;
  setClass(view.messages, amp.alerts.length ? 'alarm' : 'notice');
  setText(view.messages, messages);
  setText(view.info, infoText(amp));
  amp.channels.forEach((channel, i) => updateChannel(view.channels[i], amp, channel));
}

async function refreshHistory() {
  const requestedView = view;
  if (!requestedView) {
    return;
  }
  let points;
  try {
    const response = await fetch('/verlauf?amp=' + encodeURIComponent(requestedView.id));
    points = (await response.json()).punkte || [];
  } catch {
    return; // Connection problems are already shown by the regular poll
  }
  const amp = findAmp(requestedView.id);
  if (amp && view === requestedView) {
    const { charts, period } = view.history;
    drawHistory(charts, amp, points, Number(period.value));
  }
}

setInterval(() => {
  // The section is gone once the program was ended from this page
  if ($('#page-amp')?.hidden === false && app.state && !document.hidden) {
    refreshHistory();
  }
}, HISTORY_REFRESH_MS);
