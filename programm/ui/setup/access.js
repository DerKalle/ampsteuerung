// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Password prompt and password settings. One password for all technicians.

import { $ } from '../shared/dom.js';
import { connection, get, post } from './server.js';
import {
  build,
  closeDialog,
  fieldGrid,
  guarded,
  labelled,
  note,
  showDialog,
  showMessage,
} from './ui.js';

const PASSWORD_HELP =
  'Ein Passwort für alle Techniker. Damit ist alles erlaubt, ohne ist die Oberfläche gesperrt. ' +
  'Eine Anmeldung gilt 12 Stunden. Vergessen? Datei zugang.json im Programmordner löschen und ' +
  'neu starten.';
const REUSE_WARNING =
  'Bitte keines nehmen, das du anderswo benutzt: Im Netz wird es unverschlüsselt übertragen.';

let hasPassword = false;
let onUnlocked = () => {};

function showPrompt(isLocked) {
  $('#access-prompt').hidden = !isLocked;
  $('header').inert = isLocked;
  $('#workspace').inert = isLocked;
  if (isLocked) {
    closeDialog();
    $('#access-password').value = '';
    $('#access-password').focus();
  }
}

connection.onLocked = () => showPrompt(true);

const checkAccess = guarded(async () => {
  const access = await get('/zugang');
  hasPassword = Boolean(access.passwort);
  $('#access-settings').textContent = hasPassword ? 'Sperren' : 'Zugang …';
  showPrompt(!access.frei);
  if (access.frei) {
    onUnlocked();
  }
});

/** @param action called each time the page is or becomes unlocked */
export function whenUnlocked(action) {
  onUnlocked = action;
  checkAccess();
}

$('#access-form').onsubmit = async (event) => {
  event.preventDefault();
  $('#access-error').textContent = '';
  try {
    await post('/anmelden', { passwort: $('#access-password').value });
    await checkAccess();
  } catch (error) {
    $('#access-error').textContent = error.message;
    $('#access-password').select();
  }
};

async function changePassword(password, message) {
  await post('/passwort', { neu: password });
  closeDialog();
  await checkAccess();
  showMessage(message, true);
}

function openPasswordDialog() {
  const passwordInput = () => build('input', { type: 'password', autocomplete: 'new-password' });
  const password = passwordInput();
  const repeated = passwordInput();
  const setPassword = () => {
    if (!password.value) {
      throw Error('Bitte ein Passwort eintragen');
    }
    if (password.value !== repeated.value) {
      throw Error('Die Passwörter sind verschieden');
    }
    return changePassword(password.value, 'Passwort gesetzt. „Sperren“ sperrt sofort.');
  };
  const removePassword = () => changePassword('', 'Passwort entfernt, alles ist offen');
  showDialog(
    'Zugang',
    note(PASSWORD_HELP),
    fieldGrid(labelled('Neues Passwort', password), labelled('Wiederholen', repeated)),
    note(REUSE_WARNING),
    hasPassword && ['Passwort entfernen', removePassword],
    ['Setzen', setPassword],
  );
}

async function lockNow() {
  await post('/abmelden');
  await checkAccess();
}

$('#access-settings').onclick = () => {
  if (!hasPassword) {
    openPasswordDialog();
    return;
  }
  showDialog(
    'Zugang',
    note('Sperren meldet dieses Gerät ab. Der Stand im Editor bleibt stehen.'),
    ['Passwort ändern …', openPasswordDialog],
    ['Jetzt sperren', lockNow],
  );
};
