// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Undo. All devices share the steps, so the page says what will be taken back.

import { app, post, showMessage } from './app.js';
import { element } from '../shared/dom.js';
import { openDialog } from './widgets.js';

export function riskList(lines) {
  const list = element('ul', 'log');
  list.append(...lines.map((line) => element('li', '', line)));
  return list;
}

/** The program refuses if this is not the newest step any more, or if it became louder. */
async function takeBack({ nr, text, fragen }) {
  if (await post('/undo', { nr, gefragt: fragen })) {
    showMessage('Zurückgenommen: ' + text, true);
  }
}

export function undo() {
  const step = app.state.regie.rueckgaengig;
  if (!step) {
    return;
  }
  if (!step.fragen.length) {
    takeBack(step);
    return;
  }
  openDialog(
    'Rückgängig machen?',
    element('p', '', 'Zuletzt: ' + step.text),
    element('p', 'small', 'Das geht auf oder wird deutlich lauter:'),
    riskList(step.fragen),
    ['Zurücknehmen', () => takeBack(step), 'primary'],
  );
}

export function updateUndoButton(node) {
  const step = app.state.regie.rueckgaengig;
  const title = step ? 'Rückgängig: ' + step.text : 'Nichts zum Zurücknehmen';
  node.disabled = !app.unlocked || !step;
  if (node.title !== title) {
    node.title = title;
  }
}
