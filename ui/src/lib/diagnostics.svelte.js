// SPDX-License-Identifier: GPL-3.0-or-later
// The curator's status and its log, for Settings → Diagnostics (decision 0061; Diagnostics.dc.html,
// canvas version 158). The log names albums and artists by number only; Open the album asks
// the service which folder a number is, when it is pressed.
import { api, isOk } from './api.js';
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
  /** The status, or the log, couldn't be read the last time it was asked for. */
  noStatus: false,
  noLog: false,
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
  if (isOk(status)) diag.status = data;
  diag.noStatus = !isOk(status);
}

// The page keeps at most this many of the newest: left open over a busy log, it got slower
// and slower. Show older brings the ones before them.
export const KEEP = 1000;

/** The newest entries, or with older, the next ones after those shown. @param {boolean} [older] */
export async function loadLog(older = false) {
  /** @param {number} limit */
  const ask = (limit) => {
    const query = new URLSearchParams({ level: diag.level, limit: String(limit) });
    if (diag.q.trim()) query.set('q', diag.q.trim());
    const last = diag.entries[diag.entries.length - 1];
    if (older && last) query.set('before', String(last.seq));
    return api(`/api/diagnostics/log?${query}`);
  };
  let { status, data } = await ask(200);
  diag.noLog = !isOk(status);
  if (!isOk(status)) return false;
  if (older) {
    diag.entries = [...diag.entries, ...(data.entries ?? [])];
    diag.more = !!data.more;
    return true;
  }
  // Live: the newest page, then those shown already. More than a page came since: all of it,
  // so that none is missing between the two.
  const parts = () => !!diag.entries.length && !!data.more && data.entries[data.entries.length - 1].seq > diag.entries[0].seq;
  if (parts()) ({ status, data } = await ask(KEEP));
  if (!isOk(status)) return false;
  const found = /** @type {Entry[]} */ (data.entries ?? []);
  const newest = found.length ? found[found.length - 1].seq : Infinity;
  const every = parts() ? found : [...found, ...diag.entries.filter((e) => e.seq < newest)];
  if (!diag.loaded || every.length === found.length) diag.more = !!data.more;
  if (every.length > KEEP) diag.more = true;
  diag.entries = every.slice(0, KEEP);
  diag.loaded = true;
  return true;
}

/** @param {boolean} on */
export async function setDebug(on) {
  const result = await api('/api/diagnostics/debug', { on });
  if (isOk(result.status) && diag.status) diag.status.debug_until = result.data.debug_until ?? null;
  return result;
}

/** Open the album a log entry names by number, in the Library; false when it has gone. @param {number} library @param {number} album */
export async function openAlbum(library, album) {
  const { status, data } = await api(`/api/libraries/${library}/albums/by-number/${album}`);
  if (!isOk(status) || !data.folder) return false;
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
