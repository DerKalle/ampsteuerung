// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Limiter settings from the data of a loudspeaker.
// RMS: one third of the RMS power. Peak: four times the RMS power. Times: Powersoft TN009.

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

const toDbv = (volts) => 20 * Math.log10(volts);

export const toCvrLimiter = ({ rms, peak, hold, decay, attack }) => ({
  peak_v: Number(Math.min(LIMITS.CVR.peak_v.max, peak).toFixed(1)),
  peak_hold: hold,
  peak_decay: decay,
  rms_v: Number(Math.min(LIMITS.CVR.rms_v.max, rms).toFixed(1)),
  rms_attack: attack,
  rms_release: 3,
});

export const toIpdLimiter = ({ rms, peak, decay, attack }, makeUpGain) => ({
  limit_dbv: Number(Math.min(LIMITS.IPD.limit_dbv.max, toDbv(peak / Math.SQRT2)).toFixed(2)),
  limit_release: clamp(Math.round(RELEASE_PRODUCT / decay), 10, 100),
  komp_dbv: Number(Math.min(LIMITS.IPD.komp_dbv.max, toDbv(rms)).toFixed(2)),
  komp_ratio: 25,
  komp_attack: attack,
  komp_hold: Math.round(attack / 2),
  komp_release: Math.round(attack * 2.5),
  komp_gain: makeUpGain,
});
