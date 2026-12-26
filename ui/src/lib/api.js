// SPDX-License-Identifier: GPL-3.0-or-later
// Talking to the service. A call that needs a login while there is none
// sends the screens to log in.
import { go } from './router.svelte.js';
import { session } from './session.svelte.js';

// Sent with every change: the service takes one only from its own pages, and a browser lets no
// other page send this (access.py).
export const OWN = { 'X-Curator': '1' };

/**
 * GET the path, or POST the body as JSON. Status 0 means the service couldn't be reached.
 * With the tag of an answer held already, 304 says it is still the same (decision 0094).
 * @param {string} path
 * @param {object} [body]
 * @param {string} [tag]
 * @returns {Promise<{ status: number, data: Record<string, any>, tag?: string }>}
 */
export async function api(path, body, tag) {
  let response;
  try {
    response = await fetch(
      path,
      body === undefined
        ? { credentials: 'same-origin', ...(tag ? { headers: { 'If-None-Match': tag } } : {}) }
        : { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', ...OWN }, body: JSON.stringify(body) },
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
  return { status: response.status, data, tag: response.headers.get('ETag') ?? '' };
}

/**
 * Whether the service did what was asked: any 2xx answer. A started job answers 202, a new
 * thing 201; checking for one code showed a queued look-up as refused (rc.13 findings).
 * @param {number} status
 */
export const isOk = (status) => status >= 200 && status < 300;

/**
 * Asks for a long list by the tag of the one its store holds, which is then neither sent nor
 * read again while it is the same (decision 0094).
 * @returns {(path: string, holds: boolean) => Promise<{ status: number, data: Record<string, any>, same: boolean }>}
 *   holds: whether the store still has what this path gave last
 */
export function tagged() {
  let held = { path: '', tag: '' };
  return async (path, holds) => {
    const { status, data, tag } = await api(path, undefined, holds && held.path === path ? held.tag : undefined);
    if (isOk(status)) held = { path, tag: tag ?? '' };
    return { status, data, same: status === 304 };
  };
}
