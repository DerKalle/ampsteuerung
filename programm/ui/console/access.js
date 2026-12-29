// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Password prompt and password settings. One password for all technicians.

import { app, post, showMessage } from './app.js';
import { $, element } from '../shared/dom.js';
import { openDialog } from './widgets.js';

const ACCESS_HELP =
  'Ein Passwort für alle Techniker: Mit ihm ist alles erlaubt, ohne ist die ganze Oberfläche ' +
  'gesperrt. Vergessen? Datei daten/zugang.json löschen und neu starten. Bitte keins nehmen, ' +
  'das du anderswo benutzt.';

export async function checkAccess() {
  let access;
  try {
    access = await (await fetch('/zugang')).json();
  } catch {
    return; // Connection problems are already shown by the regular poll
  }
  const settings = $('#access-settings');
  settings.textContent = access.passwort ? 'Sperren oder Passwort …' : 'Passwort einrichten …';
  settings.dataset.password = access.passwort ? 'yes' : '';
  const promptWasHidden = $('#access-prompt').hidden;
  $('#access-prompt').hidden = access.frei;
  $('#app').inert = !access.frei;
  if (!access.frei && promptWasHidden) {
    $('#dialog').close();
    $('#access-password').value = '';
    $('#access-password').focus();
  }
}

app.checkAccess = checkAccess;

$('#access-form').onsubmit = async (event) => {
  event.preventDefault();
  const response = await fetch('/anmelden', {
    method: 'POST',
    headers: { 'X-Amp': '1' },
    body: JSON.stringify({ passwort: $('#access-password').value }),
  });
  const answer = await response.json();
  $('#access-error').textContent = answer.fehler || '';
  if (answer.fehler) {
    return;
  }
  await checkAccess();
  if ($('#setup').src) {
    $('#setup').contentWindow.location.reload();
  }
};

function passwordInput(label) {
  const input = element('input');
  Object.assign(input, {
    type: 'password',
    autocomplete: 'new-password',
    placeholder: label,
  });
  input.setAttribute('aria-label', label);
  input.style.width = '100%';
  return input;
}

async function lockNow() {
  await post('/abmelden');
  checkAccess();
}

async function removePassword() {
  await post('/passwort', { neu: '' });
  checkAccess();
}

/** Returns false to keep the dialog open. */
async function setPassword(password, repeated) {
  if (password !== repeated || !password) {
    showMessage('Beide Eingaben müssen gleich sein');
    return false;
  }
  if (!(await post('/passwort', { neu: password }))) {
    return false;
  }
  checkAccess();
  showMessage('Passwort gesetzt', true);
  return true;
}

$('#access-settings').onclick = () => {
  const password = passwordInput('Neues Passwort');
  const repeated = passwordInput('Wiederholen');
  const existingActions = [
    ['Jetzt sperren', lockNow],
    ['Passwort entfernen', removePassword],
  ];
  openDialog(
    'Zugang',
    element('p', 'small', ACCESS_HELP),
    password,
    repeated,
    ...($('#access-settings').dataset.password ? existingActions : []),
    ['Setzen', () => setPassword(password.value, repeated.value), 'primary'],
  );
};
