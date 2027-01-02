// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Dialog "In die Endstufe": sends the preset, optionally to a preset slot.

import { $ } from '../shared/dom.js';
import { ampChoices, amps } from './amps.js';
import { channelLabel, findDifferences } from './differences.js';
import { copy, editor } from './editor.js';
import { differenceList } from './header.js';
import { fetchLibrary } from './library-data.js';
import { LOUDER_ERROR, post, runJob } from './server.js';
import {
  build,
  bulletList,
  closeDialog,
  fieldGrid,
  guarded,
  labelled,
  mainDialogButton,
  note,
  options,
  progressBar,
  showDialog,
  showMessage,
  warning,
  withLockedDialog,
} from './ui.js';

const MAX_SLOT_NAME_LENGTH = { CVR: 24, IPD: 16 };
const SEND_WARNING =
  'Während der Übertragung sind alle Ausgänge stumm. Der bisherige Stand der Endstufe wird vorher ' +
  'gesichert.';
const SAVE_WARNING =
  'Beim Speichern lädt die Endstufe Presets und kann dabei einige Sekunden offen sein. Bitte ' +
  'Lautsprecher abziehen oder das Signal wegnehmen. Danach sind alle Ausgänge stumm.';
const LOCKED_SLOT_WARNING =
  ' Ein gesperrtes Preset lässt sich nicht überschreiben. Das zeigt sich erst beim Laden, und die ' +
  'Endstufe bleibt dann offen, wenn es offen gespeichert ist.';
const MUTE_CHOICES = [
  ['vorher', 'Mute wie vorher an der Endstufe'],
  ['stumm', 'Stumm lassen'],
  ['preset', 'Wie im Preset'],
];

const fullWidth = { style: 'width:100%' };

/** Radio buttons; the first one is selected. */
const radioGroup = (name, choices, onChoose) =>
  choices.map(([value, text], i) =>
    build(
      'label',
      { class: 'choice' },
      build('input', { type: 'radio', name, checked: i === 0, onchange: () => onChoose(value) }),
      build('span', {}, text),
    ),
  );

// ---------- Result ----------

function openChannels(result, isOpen) {
  return result.offen
    .map((open, i) => (open === isOpen ? channelLabel(i, editor.preset.amp) : ''))
    .filter(Boolean)
    .join(', ');
}

function showSuccess(result, slotText) {
  const open = openChannels(result, true);
  const muted = openChannels(result, false);
  const mutedText = open && muted ? ', stumm: ' + muted : '';
  const outputs = open ? 'Offen: ' + open + mutedText : 'Alle Ausgänge stumm';
  closeDialog();
  showMessage(
    `In der Endstufe angekommen${slotText}, ${result.geprueft} Werte geprüft. ${outputs}`,
    true,
  );
}

function showWarnings(result) {
  const { amp } = editor.preset;
  const saved = result.platz ? `Gespeichert auf Platz ${result.platz} als „${result.name}“. ` : '';
  const outputs = result.offen
    .map((open, i) => `${channelLabel(i, amp)} ${open ? 'offen' : 'stumm'}`)
    .join(', ');
  showDialog(
    'In der Endstufe angekommen',
    build(
      'p',
      {},
      `${saved}${result.geprueft} Werte zurückgelesen, alle richtig. ` +
        `${result.geschrieben} davon waren neu.`,
    ),
    build('p', { class: result.offen.some(Boolean) ? 'warning' : 'small' }, 'Ausgänge: ' + outputs),
    result.sicherung ? note('Vorheriger Stand: links unter „Automatische Sicherungen“.') : null,
    bulletList(result.warnungen),
  );
}

// ---------- Dialog ----------

class TransferDialog {
  constructor(targets) {
    const { amp, name } = editor.preset;
    const maxLength = MAX_SLOT_NAME_LENGTH[amp];
    this.toSlot = false;
    /** Names of the preset slots, null until they are read. */
    this.slotNames = null;
    this.mute = MUTE_CHOICES[0][0];
    this.progress = progressBar();
    this.target = build('select', fullWidth, ...options(ampChoices(targets), amps.target));
    this.slot = build('select', { ...fullWidth, onchange: () => this.updateButton() });
    this.slotName = build('input', { maxLength, value: name.slice(0, maxLength) });
    this.differences = build('div');
    this.warning = warning(SEND_WARNING);
    /** What the user has seen and agrees to with the next press of the button. */
    this.shownRisks = [];
    this.risks = warning();
    this.risks.hidden = true;
    this.target.onchange = guarded(() => this.changeTarget());
  }

  address() {
    return { amp: editor.preset.amp, ip: this.target.value };
  }

  /** Name of the preset that would be overwritten, '' if the slot is empty. */
  occupiedBy() {
    return this.slotNames?.[this.slot.value - 1] || '';
  }

  /** The program refuses a risky transfer until it gets back the same list of risks. */
  showRisks(risks) {
    this.shownRisks = risks;
    this.risks.hidden = !risks.length;
    this.risks.replaceChildren(
      build('b', {}, 'Bitte prüfen, noch ist nichts übertragen:'),
      bulletList(risks),
    );
    this.updateButton();
  }

  updateButton() {
    const occupied = this.occupiedBy();
    let label = this.shownRisks.length ? 'Trotzdem übertragen' : 'Übertragen';
    if (this.toSlot && this.slotNames) {
      label = occupied
        ? `Platz ${this.slot.value} „${occupied}“ überschreiben`
        : `Auf Platz ${this.slot.value} speichern`;
    }
    mainDialogButton().textContent = label;
  }

  async readSlots() {
    this.slotNames = null;
    this.slot.replaceChildren(build('option', {}, 'Lese Plätze …'));
    const answer = await runJob('/amp/namen', this.address(), this.progress.update);
    this.slotNames = answer.namen;
    this.progress.hide();
    const choices = this.slotNames.map((name, i) => [i + 1, `${i + 1}  ${name || '(leer)'}`]);
    const firstEmpty = this.slotNames.findIndex((name) => !name);
    this.slot.replaceChildren(...options(choices, firstEmpty >= 0 ? firstEmpty + 1 : 1));
    this.updateButton();
  }

  async changeTarget() {
    this.differences.replaceChildren();
    this.showRisks([]);
    if (this.toSlot) {
      await this.readSlots();
    }
  }

  async chooseDestination(destination) {
    this.toSlot = destination === 'slot';
    this.slotFields.hidden = !this.toSlot;
    this.muteChoice.hidden = this.toSlot;
    const lockedWarning = editor.preset.amp === 'IPD' ? LOCKED_SLOT_WARNING : '';
    this.warning.textContent = this.toSlot ? SAVE_WARNING + lockedWarning : SEND_WARNING;
    this.showRisks([]);
    if (this.toSlot) {
      await this.readSlots();
    }
  }

  /** The preset with the mutes that the chosen option leaves behind. */
  expectedResult(before) {
    const after = copy(editor.preset);
    if (!this.toSlot && this.mute !== 'preset') {
      after.kanaele.forEach((channel, i) => {
        channel.offen = this.mute === 'vorher' && before.kanaele[i].offen;
      });
    }
    return after;
  }

  async showDifferences() {
    const answer = await runJob('/amp/lesen', this.address(), this.progress.update);
    this.progress.hide();
    const differences = findDifferences(answer.preset, this.expectedResult(answer.preset));
    const summary = differences.length
      ? `${differences.length} Werte ändern sich (Endstufe → Preset)`
      : 'In der Endstufe steht schon genau dieses Preset';
    this.differences.replaceChildren(build('b', {}, summary), differenceList(differences));
  }

  request() {
    const request = {
      ...this.address(),
      preset: editor.preset,
      mute: this.mute,
      ja: this.shownRisks,
    };
    if (!this.toSlot) {
      return request;
    }
    return {
      ...request,
      platz: Number(this.slot.value),
      name: this.slotName.value.trim(),
      // The program refuses if the slot meanwhile contains something else
      ueberschreiben: this.occupiedBy() || null,
    };
  }

  async transfer() {
    if (this.toSlot && !this.slotNames) {
      throw Error('Die Plätze sind noch nicht gelesen');
    }
    amps.target = this.target.value;
    const path = this.toSlot ? '/amp/speichern' : '/amp/senden';
    let result;
    try {
      result = await withLockedDialog(() => runJob(path, this.request(), this.progress.update));
    } catch (error) {
      if (!error.message.startsWith(LOUDER_ERROR)) {
        throw error;
      }
      this.showRisks(error.message.slice(LOUDER_ERROR.length).split('\n'));
      mainDialogButton().scrollIntoView({ block: 'nearest' }); // Below the edge on a phone
      return;
    } finally {
      this.progress.hide();
      fetchLibrary();
    }
    if (result.warnungen?.length) {
      showWarnings(result);
    } else {
      showSuccess(result, this.toSlot ? `, Platz ${result.platz} „${result.name}“` : '');
    }
  }

  open() {
    const destinations = [
      ['now', 'Nur übertragen (gilt, bis an der Endstufe ein anderes Preset geladen wird)'],
      ['slot', 'Auf einem Presetplatz in der Endstufe speichern'],
    ];
    const choose = guarded((destination) => this.chooseDestination(destination));
    this.slotFields = fieldGrid(
      labelled('Platz', this.slot),
      labelled('Name in der Endstufe', this.slotName),
    );
    this.slotFields.hidden = true;
    this.muteChoice = build(
      'div',
      {},
      build('b', {}, 'Ausgänge danach'),
      ...radioGroup('mute', MUTE_CHOICES, (value) => {
        this.mute = value;
        this.showRisks([]);
      }),
    );
    showDialog(
      `„${editor.preset.name}“ in die Endstufe`,
      labelled('Amp', this.target),
      build('div', {}, ...radioGroup('destination', destinations, choose)),
      this.slotFields,
      this.muteChoice,
      this.warning,
      this.differences,
      this.risks,
      this.progress.node,
      ['Unterschiede zeigen', () => this.showDifferences()],
      ['Übertragen', () => this.transfer()],
    );
  }
}

$('#send').onclick = guarded(async () => {
  const { preset } = editor;
  await post('/pruefen', { preset });
  const targets = amps.list.filter((amp) => amp.amp === preset.amp);
  if (targets.length) {
    new TransferDialog(targets).open();
    return;
  }
  showMessage(
    amps.list.length
      ? `Keine ${preset.amp} gefunden. Preset vorher umrechnen oder neu suchen.`
      : 'Bitte links erst nach Amps suchen.',
  );
});
