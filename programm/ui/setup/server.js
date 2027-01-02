// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Connection to the program. All functions throw an Error with a German text for the user.

import { askPatiently } from '../shared/requests.js';

const JOB_POLL_MS = 150;
/** Start of the error text if something would get louder or lose its high pass. */
export const LOUDER_ERROR = 'LAUTER|';

export const connection = {
  /** Set by main.js. Called if the program asks for the password again. */
  onLocked: () => {},
};

export async function post(path, data = {}) {
  let response;
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Amp': '1' },
      body: JSON.stringify(data),
    });
  } catch {
    throw Error('Das Programm antwortet nicht. Läuft es noch?');
  }
  const answer = await response.json();
  if (response.status === 401) {
    connection.onLocked();
  }
  if (answer.fehler) {
    throw Error(answer.fehler);
  }
  return answer;
}

export async function get(path) {
  const response = await fetch(path);
  if (response.status === 401) {
    connection.onLocked();
    throw Error('Gesperrt. Bitte als Techniker anmelden.');
  }
  return response.json();
}

/** Starts a job that takes several seconds and waits for its result. */
export async function runJob(path, data, onProgress = () => {}) {
  const started = await post(path, data);
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS));
    const job = await askPatiently('/auftrag').catch(() => {
      throw Error('Das Programm antwortet nicht. Der Auftrag läuft vielleicht noch.');
    });
    if (job.nr !== started.nr) {
      throw Error('Auftrag wurde ersetzt');
    }
    onProgress(job);
    if (job.fertig) {
      if (job.fehler) {
        throw Error(job.fehler);
      }
      return job.ergebnis;
    }
  }
}
