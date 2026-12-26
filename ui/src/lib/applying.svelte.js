// SPDX-License-Identifier: GPL-3.0-or-later
// Writing what was checked, and undoing it (Phase 6; decision 0081).
import { api, isOk } from './api.js';
import { lib, current, takeJobs } from './library.svelte.js';
import { loadProposals } from './matching.svelte.js';
import { fail } from './toast.svelte.js';

/** @typedef {{ seq: number, subject: string, state: string, result: Record<string, any> | null, error: string | null, name?: string | null }} Unit */

export const undo = $state({
  loaded: false,
  bytes: 0,
  albums: 0,
  /** @type {Record<string, { albums: number }>} the albums each apply job can still put back */
  jobs: {},
});

/** Gives whether they could be read. */
export async function loadUndo() {
  const { status, data } = await api('/api/undo');
  if (isOk(status)) Object.assign(undo, data, { loaded: true });
  return isOk(status);
}

async function polled() {
  const { status, data } = await api('/api/jobs');
  if (isOk(status)) takeJobs(data);
}

/** Write these albums' waiting changes. @param {number[]} ids */
export async function applyAlbums(ids) {
  const library = current();
  if (!library) return { status: 0, data: {} };
  const result = await api(`/api/libraries/${library.id}/apply`, { proposals: ids });
  await Promise.all([loadProposals(), polled()]);
  return result;
}

/** Put back what an apply job wrote: every album, or one. @param {number} job @param {string} [folder] */
export async function undoJob(job, folder) {
  const result = await api(`/api/jobs/${job}/undo`, folder === undefined ? {} : { folder });
  await Promise.all([loadUndo(), polled()]);
  // Some of its albums were written to since: that is undone first (decision 0092).
  const later = isOk(result.status) ? (result.data?.later ?? 0) : 0;
  if (later) fail([{ head: `${later === 1 ? '1 album stays' : `${later} albums stay`} as ${later === 1 ? 'it is' : 'they are'}:`, text: `${later === 1 ? 'it was' : 'they were'} written to since. Undo that first, in each album’s Changes.` }]);
  const started = result.data?.job?.id;
  if (isOk(result.status) && typeof started === 'number') void whatWasLeft(started);
  return result;
}

/**
 * Once an undo ends, the files it left as they are, changed since they were written, are
 * named in a message that stays: Jobs no longer lists what finished (decision 0081).
 * @param {number} job
 */
async function whatWasLeft(job) {
  for (let i = 0; i < 400; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    const units = await jobUnits(job);
    const open = units.some((u) => ['pending', 'running'].includes(u.state));
    if (open && lib.jobs.some((j) => j.id === job && ['queued', 'running', 'paused'].includes(j.state))) continue;
    if (open && i < 3) continue;
    const lines = units.flatMap((u) => {
      const notes = u.state === 'failed' ? [u.error] : /** @type {string[]} */ (u.result?.left ?? []);
      const text = notes.filter(Boolean).join(' ');
      const whole = u.result?.state === 'not undone';
      // Put back whole, but for a few bytes of a file that was damaged before.
      const said = /** @type {string[]} */ (u.result?.said ?? []).join(' ');
      return [
        ...(text ? [{ head: `${albumName(u.subject)}${whole ? ' wasn’t put back' : ', put back in part'}:`, text }] : []),
        ...(said ? [{ head: `${albumName(u.subject)}, put back:`, text: said }] : []),
      ];
    });
    if (lines.length) fail(lines);
    return;
  }
}

export async function clearUndo() {
  const result = await api('/api/undo/clear', {});
  await loadUndo();
  return result;
}

/** Of files another user put there, which are the curator's once they were written anew. */
export const OWNER = 'another user’s before, the curator’s now';
/** The files, but for music, that a run left in the folders their albums had, as tiles (jobs.stayed).
 *  @param {{ files: number, artists: number } | undefined} s @param {boolean} [copied] */
export function stayedTiles(s, copied = false) {
  const did = (/** @type {number} */ n) => (copied ? (n === 1 ? 'wasn’t copied' : 'weren’t copied') : 'stayed');
  return [
    ...(s?.files ? [{ num: s.files, label: `${s.files === 1 ? 'file' : 'files'} ${did(s.files)}`, hint: 'in a folder with other albums, or beside music that stays' }] : []),
    ...(s?.artists ? [{ num: s.artists, label: `${s.artists === 1 ? 'file' : 'files'} of artists ${did(s.artists)}`, hint: 'the library’s names have no folder for an artist' }] : []),
  ];
}

/** @param {number} job @returns {Promise<Unit[]>} */
export async function jobUnits(job) {
  return (await jobReport(job)).units;
}

/** What a job's albums came to: each of them, what went with those copied or moved, by kind
 *  (0104), and why the others weren't written. @param {number} job
 *  @returns {Promise<{ units: Unit[], carried: import('./moving.svelte.js').Carried | null, whys: { code: string, n: number }[], stayed?: { files: number, artists: number } }>} */
export async function jobReport(job) {
  const { status, data } = await api(`/api/jobs/${job}/units`);
  return isOk(status) ? /** @type {any} */ (data) : { units: [], carried: null, whys: [] };
}

/** A size as people read it. @param {number} bytes */
export function size(bytes) {
  if (bytes < 1e6) return `${Math.round(bytes / 1e3)} KB`;
  if (bytes < 1e9) return `${(bytes / 1e6).toFixed(bytes < 1e7 ? 1 : 0)} MB`;
  return `${(bytes / 1e9).toFixed(1)} GB`;
}

/** An album's name in a report: the folder's last two parts, as artist · album. @param {string} folder */
export function albumName(folder) {
  // A check that couldn't list the library: about no album, but the whole folder.
  if (folder === '/') return 'The library’s folder';
  const parts = folder.split('/').filter(Boolean);
  return parts.length >= 2 ? `${parts.at(-2)} · ${parts.at(-1)}` : (parts[0] ?? folder);
}
