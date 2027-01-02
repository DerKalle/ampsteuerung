// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Limiter settings from the data of a loudspeaker.
// RMS: one third of the RMS power. Peak: four times the RMS power, times after Powersoft TN009.

import { clamp } from '../shared/format.js';
import { LIMITS } from './limits.js';

/** Decay in periods of the lowest frequency, by upper limit of that frequency in Hz. */
const DECAY_PERIODS = [
  [125, 16],
  [500, 8],
  [1000, 4],
  [Infinity, 2],
];
const MAX_ATTACK_MS = { CVR: 2000, IPD: 3000 };
/** Decay time times release rate, so that both amplifiers recover equally fast. */
const RELEASE_PRODUCT = 16000;

/** @returns null if the input is incomplete, otherwise volts and milliseconds */
export function limiterFromRule({ power, impedance, frequency, amp }) {
  if (!(power > 0 && impedance > 0 && frequency >= 10)) {
    return null;
  }
  const period = 1000 / frequency;
  const [, periods] = DECAY_PERIODS.find(([limit]) => frequency < limit);
  return {
    rms: Math.sqrt((power / 3) * impedance),
    peak: 2 * Math.sqrt(power * impedance),
    hold: Math.max(1, Math.round(period)),
    decay: clamp(Math.round(period * periods), 20, 1000),
    attack: Math.min(MAX_ATTACK_MS[amp], Math.round(100 * period)),
  };
}

/** Limits are never rounded up. The tolerance keeps 28.94 from becoming 28.93. */
export const roundDown = (value, digits = 2) =>
  Number((Math.floor(value * 10 ** digits + 1e-6) / 10 ** digits).toFixed(digits));

const toDbv = (volts) => 20 * Math.log10(volts);

export const toCvrLimiter = ({ rms, peak, hold, decay, attack }) => ({
  peak_v: roundDown(Math.min(LIMITS.CVR.peak_v.max, peak)),
  peak_hold: hold,
  peak_decay: decay,
  rms_v: roundDown(Math.min(LIMITS.CVR.rms_v.max, rms)),
  rms_attack: attack,
  rms_release: 3,
});

export const toIpdLimiter = ({ rms, peak, decay, attack }) => ({
  limit_dbv: roundDown(Math.min(LIMITS.IPD.limit_dbv.max, toDbv(peak / Math.SQRT2))),
  limit_release: clamp(Math.round(RELEASE_PRODUCT / decay), 10, 100),
  komp_dbv: roundDown(Math.min(LIMITS.IPD.komp_dbv.max, toDbv(rms))),
  komp_ratio: 25,
  komp_attack: attack,
  komp_hold: Math.round(attack / 2),
  komp_release: Math.round(attack * 2.5),
  // It possibly shifts the limit, which is not measured yet. See replaceLimiter
  komp_gain: 0,
});

/**
 * Puts new limiter settings into a channel. The make-up gain of the IPD is part of them, so its
 * change moves into the gain and the channel stays as loud as it was.
 */
export function replaceLimiter(channel, limiter) {
  const before = channel.schutz;
  channel.schutz = { ...limiter };
  if (limiter.komp_gain === undefined || before.komp_gain === limiter.komp_gain) {
    return;
  }
  const { min, max } = LIMITS.IPD.gain;
  const wanted = channel.gain + before.komp_gain - limiter.komp_gain;
  channel.gain = roundDown(clamp(wanted, min, max));
  if (wanted < min) {
    // No room in the gain. A negative make-up gain can only lower the limit
    channel.schutz.komp_gain = roundDown(limiter.komp_gain + wanted - min);
  }
}
