// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// CVR: the input EQ sits before the matrix. Everything fed by the same input gets the same EQ.

import { ampName, app, channelKey, groups, isCvr } from './app.js';

/** Inputs of one amplifier that feed the group. */
function inputsOfGroup(amp, group) {
  const inputs = amp.mess.weg.flatMap((route, index) =>
    group.kanaele.includes(channelKey(amp, index)) ? route.q.map(([input]) => input) : [],
  );
  return [...new Set(inputs)].sort();
}

const routedAmps = () => app.state.amps.filter((amp) => isCvr(amp) && amp.mess?.weg);

function describeChannel(amp, index) {
  const key = channelKey(amp, index);
  const group = Object.keys(groups()).find((name) => groups()[name].kanaele.includes(key));
  const channelName = amp.mess.kanalname?.[index] || '';
  return `${ampName(amp)} ${index + 1} ${channelName}${group ? ` (Gruppe ${group})` : ''}`;
}

/** Channels outside the group that its EQ changes as well. */
export function alsoAffectedChannels(group) {
  return routedAmps().flatMap((amp) => {
    const inputs = inputsOfGroup(amp, group);
    return amp.mess.weg.flatMap((route, index) => {
      const inGroup = group.kanaele.includes(channelKey(amp, index));
      const shared = route.q.some(([input]) => inputs.includes(input));
      return !inGroup && shared ? [describeChannel(amp, index)] : [];
    });
  });
}

/**
 * Inputs of the group whose EQ is bypassed in the preset, so the group EQ has no effect.
 * `oldFilters` would start to work as soon as the EQ is switched on.
 */
export function bypassedInputs(group) {
  return routedAmps().flatMap((amp) => {
    const bypassed = amp.mess.ein_aus || [];
    return inputsOfGroup(amp, group)
      .filter((input) => bypassed[input])
      .map((input) => ({
        label: `${ampName(amp)} Eingang ${input + 1}`,
        oldFilters: bypassed[input],
      }));
  });
}
