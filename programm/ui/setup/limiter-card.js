// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Card with the limiter settings and the dialog to calculate them.

import {
  affectedChannels,
  currentChannel,
  editor,
  isCvr,
  isLocked,
  recordUndoStep,
  redraw,
  shownChannel,
} from './editor.js';
import { numberField } from './fields.js';
import {
  limiterFromRule,
  replaceLimiter,
  roundDown,
  toCvrLimiter,
  toIpdLimiter,
} from './limiter-rule.js';
import { LIMITS } from './limits.js';
import { formatNumber, parseNumber } from './numbers.js';
import { partCard } from './part-card.js';
import { build, closeDialog, fieldGrid, labelled, note, showDialog } from './ui.js';

/** label, field, step, digits */
const FIELDS = {
  CVR: [
    ['Peak V (Spitze)', 'peak_v', 1, 1],
    ['Peak Hold ms', 'peak_hold', 1, 0],
    ['Peak Decay ms', 'peak_decay', 10, 0],
    ['RMS V (eff)', 'rms_v', 0.5, 2],
    ['RMS Attack ms', 'rms_attack', 10, 0],
    ['RMS Release ×Attack', 'rms_release', 1, 0],
  ],
  IPD: [
    ['Peak dBV', 'limit_dbv', 0.1, 2],
    ['Peak Release dB/s', 'limit_release', 1, 0],
    ['Kompressor dBV', 'komp_dbv', 0.1, 2],
    ['Ratio', 'komp_ratio', 0.1, 1],
    ['Attack ms', 'komp_attack', 10, 0],
    ['Hold ms', 'komp_hold', 10, 0],
    ['Release ms', 'komp_release', 10, 0],
  ],
};

const RULE_HELP =
  'RMS = ein Drittel der RMS-Leistung, Peak = vierfache RMS-Leistung. Peak-Zeiten nach Powersoft ' +
  'TN009, RMS-Attack = 100 Perioden der unteren Frequenz. Bei Hochtönern und kleinen ' +
  'Mitteltönern die Werte bitte selbst prüfen.';

const voltsOf = (dbv) => 10 ** (dbv / 20);

/** There is no field for it, but it possibly shifts the RMS limit. */
function describeMakeUpGain({ komp_gain: gain, komp_dbv: threshold }) {
  if (!gain) {
    return '';
  }
  const text = `. Aufholverstärkung ${formatNumber(gain, 1)} dB`;
  return gain > 0
    ? `${text}: RMS vielleicht erst bei ${formatNumber(voltsOf(threshold + gain), 1)} V`
    : text;
}

/** The IPD works in dBV, the technician thinks in volts. */
function describeInVolts(limiter) {
  const peak = formatNumber(voltsOf(limiter.limit_dbv) * Math.SQRT2, 1);
  const rms = formatNumber(voltsOf(limiter.komp_dbv), 1);
  return `Entspricht Peak ${peak} V, RMS ${rms} V${describeMakeUpGain(limiter)}`;
}

function describeRule(values) {
  if (!values) {
    return 'Bitte Zahlen eintragen';
  }
  const { rms, peak, hold, decay, attack } = values;
  return (
    `RMS ${formatNumber(roundDown(rms, 1))} V, Peak ${formatNumber(roundDown(peak, 1))} V, ` +
    `Hold ${hold} ms, Decay ${decay} ms, RMS-Attack ${attack} ms`
  );
}

function applyRule(values) {
  const limiter = isCvr() ? toCvrLimiter(values) : toIpdLimiter(values);
  recordUndoStep();
  for (const channel of affectedChannels('schutz')) {
    replaceLimiter(channel, limiter);
  }
  closeDialog();
  redraw();
}

function openRuleDialog() {
  const { hp: highPass } = currentChannel();
  const lowest = highPass.an ? highPass.hz : 30;
  const result = build('div', { class: 'small', style: 'margin:10px 0' });
  const numeric = (value) => build('input', { inputMode: 'decimal', value, oninput: update });
  const power = numeric('500');
  const impedance = numeric('8');
  const frequency = numeric(formatNumber(lowest, 1));
  const calculate = () =>
    limiterFromRule({
      power: parseNumber(power.value),
      impedance: parseNumber(impedance.value),
      frequency: parseNumber(frequency.value),
      amp: editor.preset.amp,
    });
  function update() {
    result.textContent = describeRule(calculate());
  }
  update();
  showDialog(
    'Limiter nach Regel',
    note(RULE_HELP),
    fieldGrid(
      labelled('RMS-Leistung der Box, W', power),
      labelled('Impedanz, Ω', impedance),
      labelled('Untere Frequenz, Hz', frequency),
    ),
    result,
    [
      'Übernehmen',
      () => {
        const values = calculate();
        if (values) {
          applyRule(values);
        }
      },
    ],
  );
}

export function limiterCard() {
  const limits = LIMITS[editor.preset.amp];
  const fields = FIELDS[editor.preset.amp].map(([label, name, step, digits]) =>
    numberField({ label, path: 'schutz.' + name, ...limits[name], step, digits }),
  );
  const inVolts = isCvr() ? '' : describeInVolts(shownChannel().schutz);
  return partCard(
    'Limiter',
    'limiter',
    fieldGrid(...fields),
    build(
      'div',
      { class: 'row', style: 'margin-top:10px' },
      build('span', { class: 'small' }, inVolts),
      build(
        'button',
        { disabled: isLocked('schutz'), onclick: openRuleDialog },
        'Nach Regel setzen …',
      ),
    ),
  );
}
