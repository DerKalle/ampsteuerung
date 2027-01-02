// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Overview: one card per group and per amplifier.

import { ampName, app, findAmp, groups, isCvr, phoneLayout, post, setUnlocked } from './app.js';
import {
  $,
  button,
  element,
  rebuildIfChanged,
  row,
  setClass,
  setText,
  spacer,
} from '../shared/dom.js';
import { decibels, oneDecimal } from '../shared/format.js';
import { askPower } from './power.js';
import { undo as takeBack, updateUndoButton } from './undo.js';
import { meter, openDialog, slider, updateMuteButton } from './widgets.js';

/** The program refuses to remove an amplifier that was there so recently. */
const REMOVABLE_AFTER_MS = 5000;

let ampCards = {};
let groupCards = {};
/** Phones only: the open sheet of one group. */
let groupSheet = null;
let openEqualizer = () => {};

/** main.js connects the EQ buttons with the groups page. */
export const onOpenEqualizer = (callback) => (openEqualizer = callback);

export function toggleMute(ampId, index) {
  const amp = findAmp(ampId);
  const key = 'mute/' + index;
  // What was wanted last counts: in standby the amplifier takes it only after power-on
  const muted = (amp?.soll[key] ?? amp?.ist[key]) === 1;
  return post('/setzen', { amp: ampId, p: 'mute/' + index, wert: muted ? 0 : 1 });
}

/** Class of the status dot. */
export function ampStatusClass(amp) {
  if (amp.leih) {
    return 'dot warning';
  }
  if (amp.alerts.length) {
    return 'dot error';
  }
  if (amp.standby) {
    return 'dot off';
  }
  return amp.notices.length || Object.keys(amp.warten).length ? 'dot warning' : 'dot';
}

export const channelTitle = (amp, channel) =>
  (isCvr(amp) ? channel.index + 1 + ' ' : '') + channel.name;

/** Name of a channel for screen readers. */
export const fullChannelName = (amp, channel) =>
  `${ampName(amp)}, ${isCvr(amp) ? 'Kanal ' : ''}${channelTitle(amp, channel)}`;

// ---------- Amplifiers ----------

function askRemove(amp) {
  openDialog(
    '„' + ampName(amp) + '“ entfernen?',
    element(
      'p',
      'small',
      'Sie verschwindet aus der Übersicht und aus den Gruppen. ' +
        'Taucht sie wieder auf, findet das Programm sie neu.',
    ),
    ['Entfernen', () => post('/anlage/weg', { amp: amp.id }), 'primary'],
  );
}

function createChannelRow(ampId, index) {
  const root = element('div', 'channel-row');
  const labels = element('div');
  const meters = element('div');
  const name = element('div', 'channel-name');
  const status = element('div', 'channel-status');
  const output = meter();
  const input = meter('input');
  const mute = button('Mute', () => toggleMute(ampId, index), 'mute');
  labels.append(name, status);
  meters.append(output, input);
  root.append(labels, meters, mute);
  return { root, name, status, output, input, mute };
}

function createAmpCard(amp) {
  const root = element('div', 'amp');
  const header = element('header');
  const dot = element('span', 'dot');
  const name = element('a');
  const preset = element('span', 'small');
  const temperature = element('span', 'small');
  const messages = element('div', 'small');
  const remove = button('Entfernen', () => askRemove(amp));
  const powerOn = button('Einschalten', () => askPower(amp.id), 'primary');
  name.href = '#amp/' + amp.id;
  preset.style.cssText = 'flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
  messages.style.cssText = 'padding:7px 14px';
  remove.style.cssText = powerOn.style.cssText = 'min-height:34px;font-size:13px';
  header.append(dot, name, preset, temperature, remove, powerOn);

  const channelList = element('div', 'channel-list');
  const channels = Array.from({ length: amp.kanaele }, (_, i) => createChannelRow(amp.id, i));
  channelList.append(...channels.map((channel) => channel.root));
  root.append(header, messages, channelList);
  return { root, dot, name, preset, temperature, messages, remove, powerOn, channels };
}

function updateChannelRow(view, amp, channel) {
  view.root.hidden = !amp.online && !amp.leih && !amp.isPreparingStandby;
  setText(view.name, channelTitle(amp, channel));
  setText(view.status, channel.statusText || '–');
  const quietClass = channel.muted ? 'muted-text' : 'idle';
  setClass(view.status, 'channel-status ' + (channel.statusClass || quietClass));
  view.output.classList.toggle('limiting', channel.limiting);
  view.output.update(channel.outputLevel, channel.limiterMark, channel.averageMark);
  view.input.update(channel.inputLevel);
  updateMuteButton(view.mute, {
    target: fullChannelName(amp, channel),
    muted: channel.muted,
    pending: channel.pending,
  });
  view.mute.disabled = !app.unlocked || !amp.online;
}

function isRemovable(amp) {
  const isMissing = amp.alter_ms === null || amp.alter_ms > REMOVABLE_AFTER_MS;
  return isMissing && !amp.leih && !amp.isPreparingStandby;
}

function updateAmpCard(view, amp) {
  setClass(view.dot, ampStatusClass(amp));
  setText(view.name, ampName(amp));
  const preset = amp.standby ? 'Standby' : amp.presetName;
  setText(view.preset, amp.online ? preset : '');
  const showTemperature = amp.online && amp.hottest;
  setText(view.temperature, showTemperature ? Math.round(amp.hottest) + ' °C' : '');
  view.root.classList.toggle('has-alerts', amp.alerts.length > 0);
  view.remove.hidden = !app.unlocked || !isRemovable(amp);
  view.powerOn.hidden = !amp.online || !amp.standby || amp.vorb !== null;
  view.messages.hidden = !(amp.alerts.length || amp.notices.length);
  setClass(view.messages, amp.alerts.length ? 'small danger' : 'small caution');
  setText(view.messages, [...amp.alerts, ...amp.notices].join(' · '));
  amp.channels.forEach((channel, i) => updateChannelRow(view.channels[i], amp, channel));
}

function renderAmps() {
  const { amps } = app.state;
  rebuildIfChanged($('#amps'), amps.map((amp) => amp.id).join(), () => {
    ampCards = Object.fromEntries(amps.map((amp) => [amp.id, createAmpCard(amp)]));
    $('#amps').replaceChildren(...Object.values(ampCards).map((card) => card.root));
  });
  for (const amp of amps) {
    updateAmpCard(ampCards[amp.id], amp);
  }
}

// ---------- Groups ----------

function resolveChannel(key) {
  const [, ampId, index] = key.match(/^(.*)\/(\d+)$/);
  const amp = findAmp(ampId);
  return amp ? { amp, channel: amp.channels[Number(index)] } : null;
}

const isSending = ({ amp, channel }) =>
  Object.keys(amp.warten).some((parameter) => parameter.split('/')[1] === String(channel.index));

export function summarizeGroup(group) {
  const members = group.kanaele.map(resolveChannel);
  const present = members.filter((member) => member?.amp.online);
  return {
    total: members.length,
    present,
    missing: members.length - present.length,
    muted: present.filter((member) => member.channel.muted).length,
    sending: present.filter(isSending).length,
    hasTops: present.some((member) => !member.channel.isSub),
    hasSubs: present.some((member) => member.channel.isSub),
  };
}

function balanceText(value) {
  if (!value) {
    return 'Top/Sub: wie im Preset';
  }
  const quieter = value > 0 ? 'Tops' : 'Subs';
  return `Top/Sub: ${quieter} ${oneDecimal(Math.abs(value))} dB leiser`;
}

function createGroupCard(name) {
  const root = element('section', 'group-card');
  const dot = element('span', 'dot');
  const status = element('span', 'small');
  const level = meter();
  const gainText = element('span', 'gain-value');
  const mutedText = element('span', 'muted-text');
  const equalizer = button('EQ', () => openEqualizer(name), 'eq-button');
  const mute = button(
    'Mute',
    () => post('/gruppe/mute', { gruppe: name, an: !mute.classList.contains('active') }),
    'mute',
  );
  const gain = slider(
    { key: 'gain ' + name, label: 'Pegel ' + name, min: -40, max: 12, step: 0.5 },
    (value) => post('/gruppe/gain', { gruppe: name, wert: value }),
  );
  const balanceLabel = element('div', 'small balance-label');
  const balance = slider(
    {
      key: 'balance ' + name,
      label: 'Verhältnis Top zu Sub ' + name,
      min: -12,
      max: 12,
      step: 0.5,
    },
    (value) => post('/gruppe/balance', { gruppe: name, wert: value }),
  );
  gain.show = (value) => setText(gainText, decibels(value));
  balance.show = (value) => setText(balanceLabel, balanceText(value));
  balance.title =
    'Links weniger Bass (Subs leiser), rechts mehr Bass (Tops leiser). ' +
    'Lauter wird dabei nichts.';
  root.append(
    row(element('h2', '', name), spacer(), dot, status),
    level,
    row(gainText, spacer(), mutedText, equalizer, mute),
    gain,
    balanceLabel,
    balance,
  );
  root.onclick = () => {
    if (phoneLayout.matches) {
      openGroupSheet(name);
    }
  };
  return {
    root,
    dot,
    status,
    level,
    gainText,
    mutedText,
    equalizer,
    mute,
    gain,
    balanceLabel,
    balance,
  };
}

export const countChannels = (count) => count + (count === 1 ? ' Kanal' : ' Kanäle');

function groupStatusText(summary) {
  if (summary.missing) {
    return `${summary.present.length} von ${summary.total} Kanälen da`;
  }
  if (summary.sending) {
    return 'sendet';
  }
  return phoneLayout.matches ? '' : countChannels(summary.total);
}

function groupDotClass(summary) {
  if (!summary.present.length) {
    return 'dot off';
  }
  return summary.missing || summary.sending ? 'dot warning' : 'dot';
}

function updateGroupMute(view, summary, name) {
  const count = summary.present.length;
  const allMuted = count > 0 && summary.muted === count;
  const label = summary.muted ? `Mute (${summary.muted}/${count})` : 'Mute';
  const partly = summary.muted && !allMuted ? `, ${summary.muted} von ${count} stumm` : '';
  updateMuteButton(view.mute, { target: 'Gruppe ' + name + partly, muted: allMuted, label });
  view.mute.disabled = !app.unlocked || !count;
  let mutedText = '';
  if (phoneLayout.matches && summary.muted) {
    mutedText = allMuted ? 'Stumm' : `${summary.muted} von ${count} stumm`;
  }
  setText(view.mutedText, mutedText);
}

function updateGroupCard(view, group, name) {
  const summary = summarizeGroup(group);
  const channels = summary.present.map((member) => member.channel);
  setClass(view.dot, groupDotClass(summary));
  setText(view.status, groupStatusText(summary));
  view.level.classList.toggle(
    'limiting',
    channels.some((channel) => channel.limiting),
  );
  view.level.update(Math.max(0, ...channels.map((channel) => channel.outputLevel)));
  updateGroupMute(view, summary, name);
  view.gain.setValue(group.gain);
  view.gain.setDisabled(!app.unlocked || !channels.length);
  view.balance.setValue(group.balance || 0);
  view.balance.setDisabled(!app.unlocked);
  const balanceUseful = (summary.hasTops && summary.hasSubs) || group.balance;
  view.balance.hidden = view.balanceLabel.hidden = !balanceUseful;
  const equalizerActive = group.ein && group[group.seite].some((band) => band.db);
  view.equalizer.classList.toggle('primary', equalizerActive);
}

function renderGroups() {
  const all = groups();
  const names = Object.keys(all).filter((name) => all[name].kanaele.length);
  rebuildIfChanged($('#groups'), names.join('|'), () => {
    groupCards = Object.fromEntries(names.map((name) => [name, createGroupCard(name)]));
    $('#groups').replaceChildren(...Object.values(groupCards).map((card) => card.root));
  });
  for (const name of names) {
    updateGroupCard(groupCards[name], all[name], name);
  }
}

/** On a phone the overview only displays. Changes are made in this sheet. */
function openGroupSheet(name) {
  const dialog = $('#group-sheet');
  const card = createGroupCard(name);
  const undo = button('↶ Rückgängig', takeBack);
  const lockNotice = row(
    button('Bedienen', () => setUnlocked(true), 'primary'),
    element('span', 'small', 'Gesperrt gegen versehentliches Verstellen'),
  );
  setText(card.equalizer, 'EQ …');
  card.equalizer.onclick = () => {
    dialog.close();
    openEqualizer(name);
  };
  dialog.replaceChildren(
    row(
      element('h2', '', name),
      spacer(),
      button('Fertig', () => dialog.close()),
    ),
    lockNotice,
    // At the top, so that it can be reached without scrolling on every phone
    row(card.gainText, spacer(), card.mute),
    card.level,
    card.gain,
    card.balanceLabel,
    card.balance,
    row(undo, spacer(), card.equalizer),
  );
  groupSheet = { name, card, undo, lockNotice };
  dialog.showModal();
  app.render();
}

export function renderGroupSheet() {
  if (!groupSheet || !$('#group-sheet').open) {
    return;
  }
  const group = groups()[groupSheet.name];
  if (!group) {
    $('#group-sheet').close();
    return;
  }
  updateGroupCard(groupSheet.card, group, groupSheet.name);
  groupSheet.lockNotice.hidden = app.unlocked;
  updateUndoButton(groupSheet.undo);
}

// ---------- Page ----------

const SEARCH_HELP =
  'Ich suche alle paar Sekunden nach CVR und IPD. Ist der Rechner im selben Netz, sind ' +
  'CVR-Software und IntelliDrive geschlossen, und lässt die Firewall das Programm zu?';

export function renderOverview() {
  const { amps, fehler } = app.state;
  const alerts = amps
    .filter((amp) => amp.alerts.length)
    .map((amp) => ampName(amp) + ': ' + amp.alerts.join(' · '));
  const alertBox = $('#alerts');
  alertBox.hidden = !alerts.length;
  rebuildIfChanged(alertBox, alerts.join(), () =>
    alertBox.replaceChildren(...alerts.map((text) => element('div', '', text))),
  );
  $('#no-amps').hidden = amps.length > 0;
  if (!amps.length) {
    setText($('#no-amps'), fehler || SEARCH_HELP);
  }
  $('#meter-legend').hidden = !amps.some(isCvr);
  renderGroups();
  renderAmps();
}
