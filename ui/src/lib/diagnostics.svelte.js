// SPDX-License-Identifier: GPL-3.0-or-later
// The curator's status and its log, for Settings → Diagnostics (decision 0061; Diagnostics.dc.html,
// canvas version 158). The log names albums and artists by number only; Open the album asks
// the service which folder a number is, when it is pressed.
import { api } from './api.js';
import { lib, showLibrary } from './library.svelte.js';
import { albums } from './albums.svelte.js';
import { go } from './router.svelte.js';

/**
 * @typedef {{ seq: number, time: string, level: 'debug' | 'info' | 'warning' | 'error', area: string, message: string,
 *   job?: number, library?: number, album?: number, artist?: number, ref?: string, detail?: string }} Entry
 */

export const LEVELS = /** @type {const} */ (['error', 'warning', 'info', 'debug']);

export const diag = $state({
  /** @type {Record<string, any> | null} */
  status: null,
  /** @type {Entry[]} */
  entries: [],
  more: false,
  loaded: false,
  /** The lowest level shown: each level shows those above it too. @type {'error' | 'warning' | 'info' | 'debug'} */
  level: 'info',
  q: '',
});

/** Set by an error's Show in log: Settings opens Diagnostics on that entry. */
export const diagView = $state({ ref: /** @type {string | null} */ (null) });

export async function loadStatus() {
  const { status, data } = await api('/api/diagnostics/status');
  if (status === 200) diag.status = data;
}

/** The newest entries, or with older, the next ones after those shown. @param {boolean} [older] */
export async function loadLog(older = false) {
  const query = new URLSearchParams({ level: diag.level, limit: '200' });
  if (diag.q.trim()) query.set('q', diag.q.trim());
  const last = diag.entries[diag.entries.length - 1];
  if (older && last) query.set('before', String(last.seq));
  const { status, data } = await api(`/api/diagnostics/log?${query}`);
  if (status !== 200) return false;
  const found = /** @type {Entry[]} */ (data.entries ?? []);
  if (older) diag.entries = [...diag.entries, ...found];
  else {
    // Live: the newest page, keeping older pages already shown.
    const newest = found.length ? found[found.length - 1].seq : Infinity;
    diag.entries = [...found, ...diag.entries.filter((e) => e.seq < newest)];
    if (!diag.loaded || diag.entries.length === found.length) diag.more = !!data.more;
  }
  if (older) diag.more = !!data.more;
  diag.loaded = true;
  return true;
}

/** @param {boolean} on */
export async function setDebug(on) {
  const { status, data } = await api('/api/diagnostics/debug', { on });
  if (status === 200 && diag.status) diag.status.debug_until = data.debug_until ?? null;
  return status === 200;
}

/** Open the album a log entry names by number, in the Library; false when it has gone. @param {number} library @param {number} album */
export async function openAlbum(library, album) {
  const { status, data } = await api(`/api/libraries/${library}/albums/by-number/${album}`);
  if (status !== 200 || !data.folder) return false;
  if (lib.libraries.some((l) => l.id === library)) showLibrary(library);
  albums.open = data.folder;
  go('library');
  return true;
}

/** A size in bytes as people read it. @param {number} bytes */
export function size(bytes) {
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB'];
  let n = bytes;
  let i = 0;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i++;
  }
  return i === 0 ? `${n} bytes` : `${n.toFixed(n < 10 ? 1 : 0)} ${units[i]}`;
}
