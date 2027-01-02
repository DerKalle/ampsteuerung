// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Switching amplifiers on and into standby. Always asks first.

import { app, findAmp, isCvr, post, runJob, setUnlocked, showMessage } from './app.js';
import { element } from '../shared/dom.js';
import { openDialog } from './widgets.js';

const CVR_ON = 'Nach etwa 5 Sekunden gilt wieder der Stand von vor dem Ausschalten.';
const CVR_STANDBY =
  'Alle Ausgänge werden sofort stumm. Das Netzwerk bleibt an, du kannst sie hier wieder wecken.';
const IPD_ON =
  'Sie startet stumm und stellt nach etwa 10 Sekunden den Zustand von vorher wieder her. ' +
  'Beim Einschalten knackt sie hörbar.';
// Measured: without our preparation the output opens for about 2 s, even with mute stored
const IPD_ON_UNPREPARED =
  'Sie wurde nicht hier in den Standby geschickt: Nach 5 bis 7 Sekunden kann der Ausgang trotz ' +
  'Mute rund 2 Sekunden offen sein. Bitte vorher das Signal wegnehmen.';
const IPD_STANDBY = 'Sie wird sofort stumm, der Standby folgt nach etwa 12 Sekunden.';

function outputLabel(amp, number) {
  if (!isCvr(amp)) {
    return 'AB'[number - 1];
  }
  const name = amp.channels?.[number - 1]?.name;
  return name ? number + ' ' + name : String(number);
}

function outputsAfterPowerOn(amp) {
  if (!amp.oeffnet.length) {
    return 'Alle Ausgänge waren stumm und bleiben es.';
  }
  const outputs = amp.oeffnet.map((number) => outputLabel(amp, number));
  return 'Danach offen: ' + outputs.join(', ');
}

function cvrResultText(on, result) {
  if (!on) {
    return 'Im Standby';
  }
  return result.auf?.length
    ? 'Eingeschaltet, offen: ' + result.auf.join(', ')
    : 'Eingeschaltet, alle Ausgänge stumm';
}

async function switchCvr(amp, on) {
  const result = await runJob('/amp/strom', { amp: 'CVR', ip: amp.ip, an: on });
  if (result) {
    showMessage(cvrResultText(on, result), true);
  }
}

function explanation(amp, on) {
  if (isCvr(amp)) {
    return on ? CVR_ON : CVR_STANDBY;
  }
  if (!on) {
    return IPD_STANDBY;
  }
  return amp.dicht ? IPD_ON : IPD_ON_UNPREPARED;
}

export function askPower(ampId) {
  const amp = findAmp(ampId);
  if (amp.isPreparingStandby) {
    post('/power', { amp: ampId, an: true }); // Standby is counting down: cancel it
    return;
  }
  const on = Boolean(amp.standby);
  const run = () => {
    if (!app.unlocked) {
      setUnlocked(true);
    }
    // Do not wait: the dialog closes at once, progress appears as a message
    if (isCvr(amp)) {
      switchCvr(amp, on);
    } else {
      post('/power', { amp: ampId, an: on });
    }
  };
  openDialog(
    on ? `${amp.typ} einschalten?` : `${amp.typ} in den Standby?`,
    element('p', 'small', explanation(amp, on)),
    on ? element('p', '', outputsAfterPowerOn(amp)) : '',
    [on ? 'Einschalten' : 'In den Standby', run, 'primary'],
  );
}
