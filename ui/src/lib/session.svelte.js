// SPDX-License-Identifier: GPL-3.0-or-later
// Whether a password is set and this browser is logged in (decisions 0019, 0027).
import { api, isOk } from './api.js';
import { sentence } from './toast.svelte.js';

/** @typedef {'loading' | 'setup' | 'login' | 'in'} SessionState */

// home: let in at home without a login (decision 0033); askAtHome: the setting; otherName: only
// the name the page was opened under makes the curator ask; first: no library was ever added.
/** @type {{ state: SessionState, wait: number, home: boolean, askAtHome: boolean, otherName: boolean, first: boolean }} */
export const session = $state({ state: 'loading', wait: 0, home: false, askAtHome: true, otherName: false, first: false });

/** What the service says of this browser. @param {Record<string, any>} data */
export function told(data) {
  Object.assign(session, { state: data.state, wait: data.wait ?? 0, home: data.home ?? false, askAtHome: data.askAtHome ?? true, otherName: data.otherName ?? false, first: data.first ?? false });
}

/** Logged in: what else there is to say is told only from now on. */
export async function entered() {
  const { status, data } = await api('/api/session');
  if (isOk(status)) told(data);
  session.state = 'in';
}

/**
 * Why a password was neither taken nor refused, in words: without them a curator that had
 * stopped looked like a password that wasn't right.
 * @param {{ status: number, data: Record<string, any> }} result
 */
export const unanswered = (result) => (result.status === 0 ? 'The curator can’t be reached. Check that its container is running.' : sentence(result, 'Something went wrong in the curator. Try again.'));
