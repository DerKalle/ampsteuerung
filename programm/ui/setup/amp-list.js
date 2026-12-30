// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// List of amplifiers on the left, with the actions for each of them.

import { $ } from '../shared/dom.js';
import { openSettingsDialog } from './amp-settings.js';
import { addAmp, amps, selectAmp } from './amps.js';
import { openBackupDialog } from './backup.js';
import { editor } from './editor.js';
import { openLiveDialog, startLive } from './live.js';
import { openSlotDialog, readAmp } from './read-amp.js';
import { build, closeDialog, guarded, showDialog } from './ui.js';

function ampEntry(amp) {
  const isTarget = amp.ip === amps.target;
  const action = (label, open, className = '') =>
    build('button', { class: className, onclick: guarded(() => open(amp)) }, label);
  return build(
    'div',
    { style: 'margin-top:10px' },
    build(
      'button',
      {
        class: isTarget ? 'active' : '',
        style: 'width:100%;text-align:left',
        title: 'Aktuellen Stand dieses Amps im Editor zeigen',
        onclick: guarded(() => readAmp(amp)),
      },
      build('b', {}, amp.name || amp.amp),
      ' ',
      build(
        'span',
        { class: 'small', style: isTarget ? 'color:inherit' : '' },
        `${amp.amp} ${amp.ip}`,
      ),
    ),
    build(
      'div',
      { class: 'row', style: 'margin-top:5px' },
      amp.amp === 'CVR' ? action('Live …', openLiveDialog, 'primary') : null,
      action('Preset laden …', openSlotDialog),
      action('Alle Presets sichern …', openBackupDialog),
      action('Einstellungen …', openSettingsDialog),
    ),
  );
}

amps.onChange = () =>
  $('#amps').replaceChildren(
    ...amps.errors.map((text) => build('p', {}, text)),
    ...amps.list.map(ampEntry),
  );

const explanation = (title, text) =>
  build('p', { style: 'margin-top:8px' }, build('b', {}, title), text);

/** Called from the overview. The CVR offers live or a copy, the IPD only a copy. */
export function editAmp(amp) {
  addAmp(amp);
  selectAmp(amp.ip);
  if (editor.live?.ip === amp.ip) {
    return;
  }
  if (amp.amp !== 'CVR') {
    guarded(readAmp)(amp);
    return;
  }
  showDialog(
    amp.name || amp.ip,
    explanation(
      'Live: ',
      'EQ, Delay, Trim und Mute gehen sofort in die Endstufe. Gain, Weichen und Limiter sind gesperrt.',
    ),
    explanation('In Ruhe: ', 'Du änderst eine Kopie und überträgst sie am Schluss.'),
    [
      'Stand in Ruhe bearbeiten',
      () => {
        closeDialog();
        return readAmp(amp);
      },
    ],
    ['Live an der Anlage', () => startLive(amp)],
  );
}
