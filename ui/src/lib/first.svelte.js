// SPDX-License-Identifier: GPL-3.0-or-later
// First start after the password (decision 0123): which step it is at and what was chosen for
// the first library. The service keeps it until that library is added, so a refresh, another
// browser and the way back from acoustid.org carry on there.
import { api, isOk } from './api.js';

/** @typedef {'library' | 'profile' | 'identify' | 'sources' | 'load'} Step */
/** What is asked about the library. @typedef {{ folder: string, writable: boolean, mode: string, copy_to: string | null }} Chosen */

/** id, name on its chip. Password is over before the others begin. @type {['password' | Step, string][]} */
export const STEPS = [
  ['password', 'Password'],
  ['library', 'Library'],
  ['profile', 'Profile'],
  ['identify', 'Identify'],
  ['sources', 'Sources'],
  ['load', 'Load'],
];

export const first = $state({
  read: false,
  /** It couldn't be read, the last time it was asked for. */
  failed: false,
  /** @type {Step} */
  step: 'library',
  /** @type {Chosen} */
  chosen: { folder: '', writable: true, mode: 'inplace', copy_to: null },
  /** The profile the library gets, once its folder is chosen. @type {number | null} */
  profile: null,
});

export async function loadFirst() {
  const { status, data } = await api('/api/first');
  if (isOk(status)) {
    const { step, profile, folder, writable, mode, copy_to } = data;
    Object.assign(first, { read: true, step, profile, chosen: { folder, writable, mode, copy_to } });
  }
  first.failed = !isOk(status);
}

/** Keep what changed of it. @param {Partial<Chosen> & { step?: Step }} what @returns {Promise<{ status: number, data: Record<string, any> }>} */
export async function keepFirst(what) {
  const result = await api('/api/first', what);
  if (isOk(result.status)) first.profile = result.data.profile;
  return result;
}
