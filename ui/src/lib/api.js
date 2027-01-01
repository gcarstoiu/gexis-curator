// SPDX-License-Identifier: GPL-3.0-or-later
// Talking to the service. A call that needs a login while there is none
// sends the screens to log in.
import { go } from './router.svelte.js';
import { session } from './session.svelte.js';
import { answered, isCurators, isProxys, refusal } from './live.svelte.js';

// Sent with every change: the service takes one only from its own pages, and a browser lets no
// other page send this (access.py).
export const OWN = { 'X-Curator': '1' };

/**
 * GET the path, or POST the body as JSON. Status 0 means the service couldn't be reached, or
 * that an answer broke off: callers keep what they had.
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
    answered(false);
    refusal(path, 0, {});
    return { status: 0, data: {} };
  }
  // A proxy in front of a curator that is down answers for it with these, or with a 404 for a
  // container that is gone: only an answer the curator itself gave (its JSON) is a sign of life.
  const maybeProxy = isProxys(response.status);
  if (!maybeProxy) answered(true);
  /** @type {Record<string, any>} */
  let data = {};
  let text = '';
  try {
    text = await response.text();
  } catch {
    // The answer broke off while it was read: it said nothing, which is not that there is none.
    if (maybeProxy) answered(false);
    refusal(path, 0, {});
    return { status: 0, data: {} };
  }
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      // An answer that says it went well and can't be read broke off, or came by a proxy that
      // changed it: as if the service couldn't be reached, and not as an empty one, which the
      // lists would show as none (decision 0094). Another status is what counts.
      if (response.status >= 200 && response.status < 300) {
        refusal(path, 0, {});
        return { status: 0, data: {} };
      }
    }
  }
  if (maybeProxy) answered(isCurators(data));
  refusal(path, response.status, data);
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
