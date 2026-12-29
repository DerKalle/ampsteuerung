// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Standby and power-on of the example amplifiers.

import { log } from './rig.js';

export function setPower(amp, isOn) {
  if (isOn === !amp.standby) {
    return;
  }
  const mutes = amp.sub.map((_, i) => 'mute/' + i);
  if (isOn) {
    amp.sim.mutesBeforeStandby.forEach((mute, i) => (amp.ist[mutes[i]] = mute));
    amp.oeffnet = [];
  } else {
    const before = mutes.map((name) => amp.ist[name]);
    amp.sim.mutesBeforeStandby = before;
    amp.oeffnet = before.flatMap((mute, i) => (mute ? [] : [i + 1]));
    for (const name of mutes) {
      amp.ist[name] = 1;
    }
  }
  amp.standby = !isOn;
  log(`${amp.name}: ${isOn ? 'eingeschaltet' : 'Standby'}`);
}

/** Numbers of the channels that are not muted. */
export const openChannels = (amp) =>
  amp.sub.flatMap((_, i) => (amp.ist['mute/' + i] ? [] : [i + 1]));

export function muteAll(amp) {
  amp.sub.forEach((_, i) => (amp.ist['mute/' + i] = 1));
}
