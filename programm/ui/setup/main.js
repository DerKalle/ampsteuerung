// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Start of the setup page, and its interface to the overview, which shows it in a frame.

import { $ } from '../shared/dom.js';
import { whenUnlocked } from './access.js';
import './alignment-dialog.js';
import { editAmp } from './amp-list.js';
import { followOverview } from './amps.js';
import './assemble.js';
import './cards.js';
import './chart-pointer.js';
import './chart.js';
import { createPreset } from './conversion.js';
import {
  changeValue,
  copy,
  editor,
  hasUnsavedChanges,
  markSaved,
  openPreset,
  redraw,
  selectChannel,
} from './editor.js';
import './header.js';
import { fetchLibrary } from './library-data.js';
import './library-list.js';
import { showLive } from './live.js';
import { updateMeasurements } from './measurement-dialog.js';
import { get, post } from './server.js';
import './transfer.js';
import { guarded } from './ui.js';

let isStarted = false;

const openFirstPreset = guarded(async () => {
  openPreset(await createPreset('CVR'));
  // A live connection survives a reload of the page
  const { aktiv: isLive } = await get('/live');
  if (isLive) {
    showLive(await post('/live/doc'));
  }
});

whenUnlocked(() => {
  fetchLibrary();
  updateMeasurements();
  if (!isStarted) {
    isStarted = true;
    openFirstPreset();
  }
});
followOverview();

window.setupPage = {
  isReady: () => editor.preset !== null && $('#access-prompt').hidden && !editor.live?.isBusy,
  /** @param amp { amp: 'CVR' or 'IPD', ip, name } */
  editAmp,
  fetchLibrary,
  // The rest is for the tests
  changeValue,
  copy,
  editor,
  hasUnsavedChanges,
  markSaved,
  openPreset,
  redraw,
  selectChannel,
};
