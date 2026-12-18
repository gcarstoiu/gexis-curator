// SPDX-License-Identifier: GPL-3.0-or-later
// Talking to the service. A call that needs a login while there is none
// sends the screens to log in.
import { go } from './router.svelte.js';
import { session } from './session.svelte.js';

/**
 * GET the path, or POST the body as JSON. Status 0 means the service couldn't be reached.
 * @param {string} path
 * @param {object} [body]
 * @returns {Promise<{ status: number, data: Record<string, any> }>}
 */
export async function api(path, body) {
  let response;
  try {
    response = await fetch(
      path,
      body === undefined
        ? { credentials: 'same-origin' }
        : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
    );
  } catch {
    // The service couldn't be reached: status 0, which every caller treats as a failure.
    return { status: 0, data: {} };
  }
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

/**
 * Whether the service did what was asked: any 2xx answer. A started job answers 202, a new
 * thing 201; checking for one code showed a queued look-up as refused (rc.13 findings).
 * @param {number} status
 */
export const isOk = (status) => status >= 200 && status < 300;
