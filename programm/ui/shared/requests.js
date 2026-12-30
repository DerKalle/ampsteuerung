// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
// Requests used by the console and by the setup.

const RETRIES = 20;
const RETRY_MS = 500;

/** A phone can lose the WLAN for a moment. A running job must not count as failed then. */
export async function askPatiently(path) {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(path);
      return await response.json();
    } catch (error) {
      if (attempt === RETRIES) {
        throw error;
      }
      await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
    }
  }
}
