// SPDX-License-Identifier: GPL-3.0-or-later
// Talking to the service. A call that needs a login while there is none
// sends the screens to log in.
import { go } from './router.svelte.js';
import { session } from './session.svelte.js';

/**
 * GET the path, or POST the body as JSON.
 * @param {string} path
 * @param {object} [body]
 * @returns {Promise<{ status: number, data: Record<string, any> }>}
 */
export async function api(path, body) {
  const response = await fetch(
    path,
    body === undefined
      ? { credentials: 'same-origin' }
      : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
  );
  /** @type {Record<string, any>} */
  let data = {};
  try {
    data = await response.json();
  } catch {
    // Not JSON: only the status counts.
  }
  if (response.status === 401 && data.error === 'login') {
    session.state = 'login';
    go('login');
  }
  return { status: response.status, data };
}
