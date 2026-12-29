// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Files of the preset library.

import { get, post } from './server.js';
import { confirmedByButton, guarded, showMessage } from './ui.js';

export const library = {
  files: [],
  backups: [],
  /** Set by library-list.js. */
  onChange: () => {},
};

export const fetchLibrary = guarded(async () => {
  const answer = await get('/bib');
  library.files = answer.dateien;
  library.backups = answer.sicherungen;
  library.onChange();
});

/** Saves from an open dialog. Returns false while waiting for the confirmation to replace. */
export async function saveToLibrary(data) {
  let answer = await post('/bib/speichern', data);
  if (answer.vorhanden) {
    if (!confirmedByButton(`„${data.name}“ ersetzen`)) {
      return false;
    }
    answer = await post('/bib/speichern', { ...data, ersetzen: true });
  }
  await fetchLibrary();
  showMessage('Gespeichert: ' + answer.gespeichert, true);
  return true;
}
