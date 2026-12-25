// SPDX-License-Identifier: GPL-3.0-or-later
// Writing what was checked, and undoing it (Phase 6; decision 0081).
import { api, isOk } from './api.js';
import { lib, current } from './library.svelte.js';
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

export async function loadUndo() {
  const { status, data } = await api('/api/undo');
  if (isOk(status)) Object.assign(undo, data, { loaded: true });
}

async function polled() {
  const { status, data } = await api('/api/jobs');
  if (isOk(status)) {
    lib.jobs = data.jobs;
    lib.later = data.later ?? [];
  }
}

/** Write these albums' waiting changes. @param {number[]} ids */
export async function applyAlbums(ids) {
  const library = current();
  if (!library) return { status: 0, data: {} };
  const result = await api(`/api/libraries/${library.id}/apply`, { proposals: ids });
  await Promise.all([loadProposals(), polled()]);
  return result;
}

/** @param {number} id */
export async function applyAlbum(id) {
  const result = await api(`/api/proposals/${id}/apply`, {});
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
      return text ? [{ head: `${albumName(u.subject)}, put back in part:`, text }] : [];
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

/** @param {number} job @returns {Promise<Unit[]>} */
export async function jobUnits(job) {
  return (await jobReport(job)).units;
}

/** What a job's albums came to: each of them, what went with those copied or moved, by kind
 *  (0104), and why the others weren't written. @param {number} job
 *  @returns {Promise<{ units: Unit[], carried: import('./moving.svelte.js').Carried | null, whys: { code: string, n: number }[] }>} */
export async function jobReport(job) {
  const { status, data } = await api(`/api/jobs/${job}/units`);
  return isOk(status) ? /** @type {any} */ (data) : { units: [], carried: null, whys: [] };
}

/** The library's apply or undo job, while it runs. */
export function writingJob() {
  const library = current();
  if (!library) return null;
  return lib.jobs.find((j) => j.library === String(library.id) && ['apply', 'undo'].includes(j.kind) && ['running', 'queued', 'paused'].includes(j.state)) ?? null;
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
