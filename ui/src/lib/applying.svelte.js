// SPDX-License-Identifier: GPL-3.0-or-later
// Writing what was checked, and undoing it (Phase 6; decision 0081).
import { api, isOk } from './api.js';
import { lib, current, takeJobs } from './library.svelte.js';
import { loadProposals } from './matching.svelte.js';
import { fail } from './toast.svelte.js';

/** @typedef {{ seq: number, subject: string, state: string, result: Record<string, any> | null, error: string | null, name?: string | null }} Unit */

/** Albums the curator couldn't look at, left out of Use and said, in a message that stays: they are as they were. @param {number | undefined} n */
export function leftOutCouldnt(n) {
  if (!n) return;
  fail([{ head: `${n.toLocaleString('en-GB')} left out:`, text: `the curator couldn’t work out ${n === 1 ? 'whether it can be used' : 'whether they can be used'}. ${n === 1 ? 'Its files are' : 'Their files are'} as they were. Identify ${n === 1 ? 'it' : 'them'} again, or use ${n === 1 ? 'it on its own' : 'them one by one'}.` }]);
}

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

/**
 * Put back what an apply job wrote: every album, or the folder's. Of a folder that several albums
 * came out of, one album alone: its library and folder.
 * along: what the question before it said it would take along (its `seen`).
 * @param {number} job @param {string} [folder] @param {{ library: number, folder: string }} [album] @param {number} [along]
 */
export async function undoJob(job, folder, album, along) {
  const body = folder === undefined ? {} : album ? { folder, album } : { folder };
  const result = await api(`/api/jobs/${job}/undo`, along === undefined ? body : { ...body, along });
  await Promise.all([loadUndo(), polled()]);
  // Some of its albums were written to since: that is undone first (decision 0092).
  const later = isOk(result.status) ? (result.data?.later ?? 0) : 0;
  if (later) fail(laterLines(later, result.data?.stays));
  const started = result.data?.job?.id;
  // One kept for a job under way answers with that job: nothing of it to read yet.
  if (isOk(result.status) && typeof started === 'number' && !result.data.job.undoing) void whatWasLeft(started);
  return result;
}

/** What an Undo that has ended left as it was, as the lines of a message: the files changed since
 *  they were written, and an album not put back at all. name: what to call the album, where the
 *  caller knows better than its folder.
 *  @param {Unit[]} units @param {string} [name]
 *  @returns {{ head: string, text: string }[]} */
export function leftLines(units, name) {
  return units.flatMap((u) => {
    // An artist whose files couldn't be put back says why as its reason.
    const notes = u.state === 'failed' ? [u.error] : u.result?.state === 'not done' ? [u.result.reason] : /** @type {string[]} */ (u.result?.left ?? []);
    const text = notes.filter(Boolean).join(' ');
    const whole = ['not undone', 'not done'].includes(u.result?.state);
    const called = name ?? albumName(u.subject);
    // Put back whole, but for a few bytes of a file that was damaged before.
    const said = /** @type {string[]} */ (u.result?.said ?? []).join(' ');
    return [
      ...(text ? [{ head: `${called}${whole ? ' wasn’t put back' : ', put back in part'}:`, text }] : []),
      ...(said ? [{ head: `${called}, put back:`, text: said }] : []),
    ];
  });
}

/** What to say where albums stay as they are because they were written to since. @param {number} later */
export const laterLine = (later) => ({ head: `${later === 1 ? '1 album stays' : `${later} albums stay`} as ${later === 1 ? 'it is' : 'they are'}:`, text: `${later === 1 ? 'it was' : 'they were'} written to since. Undo that first, in each album’s Changes.` });

/** What to say of the albums that stay, each by its name where the service named them.
 *  @param {number} later @param {{ folder?: string, title?: string, why: string }[]} [stays] */
export const laterLines = (later, stays) => (stays?.length ? stays.map((s) => ({ head: `${s.title ?? albumName(s.folder ?? '')} stays as it is:`, text: s.why })) : [laterLine(later)]);

/**
 * Once an undo ends, the files it left as they are, changed since they were written, are
 * named in a message that stays: Jobs no longer lists what finished (decision 0081).
 * Gives how many it named; null where its end wasn't seen.
 * @param {number} job @returns {Promise<number | null>}
 */
export async function whatWasLeft(job) {
  for (let i = 0; i < 400; i++) {
    await new Promise((r) => setTimeout(r, 1500));
    const report = await jobReport(job);
    if (report.failed) continue; // not answered this time: not ended, nothing known
    const units = report.units;
    const open = units.some((u) => ['pending', 'running'].includes(u.state));
    if (open && lib.jobs.some((j) => j.id === job && ['queued', 'running', 'paused'].includes(j.state))) continue;
    if (open && i < 3) continue;
    const lines = leftLines(units);
    if (lines.length) fail(lines);
    return open ? null : lines.length;
  }
  return null;
}

export async function clearUndo() {
  const result = await api('/api/undo/clear', {});
  await loadUndo();
  return result;
}

/** Of files another user put there, which are the curator's once they were written anew. */
export const OWNER = 'another user’s before, the curator’s now';
/** The files, but for music, that a run left in the folders their albums had, as tiles (jobs.stayed);
 *  and the lists it couldn't correct (jobs.unread_lists).
 *  @param {{ stayed?: { files: number, artists: number }, unread_lists?: string[] } | null | undefined} came
 *  @param {boolean} [copied] */
export function stayedTiles(came, copied = false) {
  const s = came?.stayed;
  const lists = came?.unread_lists ?? [];
  const did = (/** @type {number} */ n) => (copied ? (n === 1 ? 'wasn’t copied' : 'weren’t copied') : 'stayed');
  return [
    ...(s?.files ? [{ num: s.files, label: `${s.files === 1 ? 'file' : 'files'} ${did(s.files)}`, hint: 'beside other albums, in a box set’s folder, or with a name that can’t be read' }] : []),
    ...(s?.artists ? [{ num: s.artists, label: `${s.artists === 1 ? 'file' : 'files'} of artists ${did(s.artists)}`, hint: 'the library’s names have no folder for an artist' }] : []),
    ...(lists.length ? [{ num: lists.length, label: `${lists.length === 1 ? 'list' : 'lists'} not corrected`, hint: `can’t be opened: ${lists.slice(0, 2).join(', ')}${lists.length > 2 ? ` and ${lists.length - 2} more` : ''}` }] : []),
  ];
}

/** What stayed of one album, by folder: each counts what is anywhere in it, one inside another
 *  only once. @param {Record<string, [number, string]> | undefined} rest @returns {{ at: string, n: number, why: string }[]} */
export function stayedOf(rest) {
  const all = Object.entries(rest ?? {}).sort(([a], [b]) => b.length - a.length);
  const left = Object.fromEntries(all.map(([at, [n]]) => [at, n]));
  for (const [at] of all) for (const [around] of all) if (at.startsWith(`${around}/`)) left[around] = Math.max(left[around] - left[at], 0);
  return all.map(([at, [, why]]) => ({ at, n: left[at], why })).filter((f) => f.n);
}

/** @param {number} job @returns {Promise<Unit[]>} */
export async function jobUnits(job) {
  return (await jobReport(job)).units;
}

/** What a job's albums came to: each of them, what went with those copied or moved, by kind
 *  (0104), and why the others weren't written. @param {number} job
 *  @returns {Promise<{ units: Unit[], carried: import('./moving.svelte.js').Carried | null, whys: { code: string, n: number }[], stayed?: { files: number, artists: number }, unread_lists?: string[], failed?: boolean }>} */
export async function jobReport(job) {
  const { status, data } = await api(`/api/jobs/${job}/units`);
  return isOk(status) ? /** @type {any} */ (data) : { units: [], carried: null, whys: [], failed: true };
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
