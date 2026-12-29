// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// List of library files on the left, with search.

import { $ } from '../shared/dom.js';
import { editor } from './editor.js';
import { openContent } from './files.js';
import { library } from './library-data.js';
import { post } from './server.js';
import { build, guarded } from './ui.js';

/** Boxes are listed without file extension, they are read as names. */
const BOX_FOLDER = 'Boxen';

function splitPath(path) {
  const end = path.lastIndexOf('/');
  return { folder: path.slice(0, Math.max(0, end)), name: path.slice(end + 1) };
}

async function openFromLibrary(path, isBackup) {
  const request = { pfad: path, sicherung: isBackup, fuer: editor.preset?.amp };
  await openContent(await post('/bib/laden', request), path);
}

function fileEntry({ pfad: path, zeit: time }, isBackup) {
  const { folder, name } = splitPath(path);
  const label = folder === BOX_FOLDER ? name.replace(/\.json$/, '') : name;
  const open = guarded(() => openFromLibrary(path, isBackup));
  return build('li', {}, build('button', { title: time, onclick: open }, label));
}

function matchingFiles(files) {
  const words = $('#library-search').value.toLowerCase().split(/\s+/).filter(Boolean);
  return files.filter((file) => {
    const path = file.pfad.toLowerCase();
    return words.every((word) => path.includes(word));
  });
}

function renderLibrary() {
  const isBackup = $('#library-source').value === 'backups';
  const entries = [];
  let currentFolder = '';
  for (const file of matchingFiles(isBackup ? library.backups : library.files)) {
    const { folder } = splitPath(file.pfad);
    if (folder && folder !== currentFolder) {
      currentFolder = folder;
      entries.push(build('li', { class: 'folder' }, folder));
    }
    entries.push(fileEntry(file, isBackup));
  }
  if (!entries.length) {
    const text = isBackup ? 'Noch keine Sicherungen' : 'Nichts gefunden';
    entries.push(build('li', { class: 'small' }, text));
  }
  $('#library').replaceChildren(...entries);
}

library.onChange = renderLibrary;
$('#library-source').onchange = renderLibrary;
$('#library-search').oninput = renderLibrary;
