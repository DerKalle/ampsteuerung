// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// The preset library of the demo. Saved files last until the page is closed.

import { convertChannel } from './conversion.js';
import { ONLY_IN_PROGRAM } from './jobs.js';
import { backups, copy } from './rig.js';
import { createPreset } from './settings.js';

const PRESET_FORMAT = 'tmf-preset/1';
const BOX_FIELDS = ['name', 'gain', 'trim', 'delay', 'invert', 'aus', 'hp', 'lp', 'eq', 'schutz'];
const IPD_NAME_LENGTH = 16;

/** Boxes of the example library, with their channel in the example preset of the CVR. */
const BOX_CHANNELS = { Top12_95: 0, Sub18_95: 1, Top8_FR: 0, Monitor12: 0 };
const SMALL_BOX = { name: 'Top8_FR', highPass: 70 };

/** Saved by the visitor: path -> content like the answer to /bib/laden. */
const savedFiles = {};
/** Saved by the visitor: name -> { CVR: channel, IPD: channel }. */
const savedBoxes = {};

const cleanName = (name) => name.replace(/[^\p{L}\p{N}_ .+-]/gu, '_').trim() || 'Preset';

export function readLibrary(version) {
  const boxes = Object.keys({ ...BOX_CHANNELS, ...savedBoxes });
  const paths = [
    ...boxes.map((name) => `Boxen/${name}.json`),
    'Kombis/Top12 + Sub18',
    ...Object.keys(savedFiles),
    ...Object.keys(backups),
  ];
  return {
    version,
    dateien: paths.sort().map((path) => ({ pfad: path, zeit: 'Beispiel' })),
    sicherungen: [],
  };
}

// ---------- Open ----------

function exampleBox(name, amp) {
  const channel = createPreset(amp, name).kanaele[amp === 'CVR' ? BOX_CHANNELS[name] : 0];
  channel.name = name;
  if (name === SMALL_BOX.name) {
    channel.hp.hz = SMALL_BOX.highPass;
  }
  return channel;
}

function openBox(name, wantedAmp) {
  const versions = savedBoxes[name];
  const amp = !versions || versions[wantedAmp] ? wantedAmp : Object.keys(versions)[0];
  const channel = versions ? copy(versions[amp]) : exampleBox(name, amp);
  return { art: 'daten', teil: 'kanal', amp, name, daten: channel };
}

export function loadFromLibrary({ pfad: path, fuer: amp = 'CVR' }) {
  const name = path.split('/').pop().replace('.json', '');
  if (path in backups) {
    return { art: 'amp', inhalt: copy(backups[path]) };
  }
  if (path in savedFiles) {
    return copy(savedFiles[path]);
  }
  return path.startsWith('Boxen/') ? openBox(name, amp) : { preset: createPreset('CVR', name) };
}

/** Of the files only the own format can be read without the program. */
export function openUploaded({ daten: data }) {
  try {
    const bytes = Uint8Array.from(atob(data), (character) => character.charCodeAt(0));
    const { format, ...content } = JSON.parse(new TextDecoder().decode(bytes));
    if (format === PRESET_FORMAT) {
      return content.teil ? { art: 'daten', ...content } : { preset: content };
    }
  } catch {
    // Not JSON, so it is a file for the software of the manufacturer
  }
  throw Error(ONLY_IN_PROGRAM);
}

// ---------- Save ----------

/** Content of a file in the own format, a preset or a part of a channel. */
function createContent(request) {
  if (request.teil) {
    const { teil, amp, name, daten } = request;
    return { teil, amp, name, daten };
  }
  return request.preset;
}

export function saveToLibrary(request) {
  const name = `${cleanName(request.name)}.${request.art || 'json'}`;
  const path = 'Eigene/' + name;
  if (path in savedFiles && !request.ersetzen) {
    return { vorhanden: name };
  }
  if (!['json', 'sd', 'icpreset'].includes(request.art || 'json')) {
    throw Error(ONLY_IN_PROGRAM);
  }
  const content = copy(createContent(request));
  savedFiles[path] = request.teil ? { art: 'daten', ...content } : { preset: content };
  return { gespeichert: path };
}

export function download(request) {
  if (request.art !== 'json') {
    throw Error(ONLY_IN_PROGRAM);
  }
  const content = { format: PRESET_FORMAT, ...createContent(request) };
  const bytes = new TextEncoder().encode(JSON.stringify(content, null, 1));
  const binary = Array.from(bytes, (byte) => String.fromCharCode(byte)).join('');
  return { name: cleanName(request.name) + '.json', daten: btoa(binary) };
}

export function saveBox({ name: wantedName, amp, daten: channel, ersetzen: mayReplace }) {
  const name = cleanName(wantedName);
  const existing =
    savedBoxes[name] ||
    (name in BOX_CHANNELS && { CVR: exampleBox(name, 'CVR'), IPD: exampleBox(name, 'IPD') });
  if (existing && !mayReplace) {
    return { vorhanden: name, fassungen: Object.keys(existing).sort() };
  }
  const box = Object.fromEntries(
    BOX_FIELDS.filter((field) => field in channel).map((field) => [field, channel[field]]),
  );
  savedBoxes[name] = { ...existing, [amp]: copy(box) };
  if (amp === 'IPD') {
    return { gespeichert: 'Boxen/' + name, hinweis: '' };
  }
  const converted = convertChannel({ kanal: box, von: 'CVR', nach: 'IPD' });
  savedBoxes[name].IPD = { ...converted.kanal, name: name.slice(0, IPD_NAME_LENGTH) };
  const notes = ['IPD-Fassung neu berechnet', ...converted.hinweise];
  return { gespeichert: 'Boxen/' + name, hinweis: notes.join('; ') };
}
