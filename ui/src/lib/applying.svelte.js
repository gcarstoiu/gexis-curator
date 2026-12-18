// SPDX-License-Identifier: GPL-3.0-or-later
// Applying the preview and undoing it (Phase 6), as the canvas draws them (version 53).
import { api, isOk } from './api.js';
import { lib, current } from './library.svelte.js';
import { loadProposals } from './matching.svelte.js';

/** @typedef {{ seq: number, subject: string, state: string, result: Record<string, any> | null, error: string | null }} Unit */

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
  if (isOk(status)) lib.jobs = data.jobs;
}

/** Apply these albums from the preview. @param {number[]} ids */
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
  return result;
}

export async function clearUndo() {
  const result = await api('/api/undo/clear', {});
  await loadUndo();
  return result;
}

/** @param {number} job @returns {Promise<Unit[]>} */
export async function jobUnits(job) {
  const { status, data } = await api(`/api/jobs/${job}/units`);
  return isOk(status) ? data.units : [];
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
  const parts = folder.split('/').filter(Boolean);
  return parts.length >= 2 ? `${parts.at(-2)} · ${parts.at(-1)}` : (parts[0] ?? folder);
}
