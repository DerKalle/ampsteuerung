// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// What can be set, by amplifier. The program (formats/cvr.py and ipd.py) accepts a little more,
// because old presets hold such values. test/t_setup.py checks that it never accepts less.

const range = (min, max) => ({ min, max });

export const LIMITS = {
  CVR: {
    gain: range(31, 49),
    level: range(-80, 18),
    mixer: range(-80, 18),
    delay: range(0, 20),
    frequency: range(20, 20000),
    crossover: range(19, 20000),
    eqLevel: range(-40, 18),
    quality: range(0, 29),
    peak_v: range(1, 204.1),
    peak_hold: range(1, 2000),
    peak_decay: range(2, 1000),
    rms_v: range(1, 144.5),
    rms_attack: range(1, 10000),
    rms_release: range(2, 64),
  },
  IPD: {
    gain: range(-48, 12),
    mixer: range(-48, 12),
    delay: range(0, 2000),
    frequency: range(20, 20000),
    // 20001 Hz means "off"
    crossover: range(19, 20001),
    eqLevel: range(-12, 12),
    quality: range(0.1, 25),
    limit_dbv: range(-60, 36.82),
    limit_release: range(10, 100),
    komp_dbv: range(-60, 39.78),
    komp_ratio: range(1.2, 25.1),
    komp_attack: range(0, 10000),
    komp_hold: range(0, 10000),
    komp_release: range(0, 10000),
  },
};
