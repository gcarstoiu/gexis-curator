// SPDX-License-Identifier: GPL-3.0-or-later
// Every album of the library by its folder (decisions 0073, 0079): the release it uses or
// would use, where it is shown (Identify or Library), its folders and the files that stay.
import { api, isOk } from './api.js';
import { current } from './library.svelte.js';
import { loadProposals } from './matching.svelte.js';

/**
 * @typedef {{ release: string, source?: string, title: string, artist: string, year: number | null, distance: number,
 *   acoustid: { files: number, agree: number }, country?: string | null, tracks?: number, media?: string | null,
 *   missing_tracks?: number }} Shown
 * @typedef {{ folder: string, title: string, artist: string, year: number | null, files: number, formats: string[],
 *   proposal: number | null, state: string, place: 'identify' | 'library', hand: boolean, named: boolean,
 *   release: Shown | null, candidates: boolean, to: string[], mapped: number,
 *   extra: string[], error: string | null, undo: boolean, pieces: string[], piece_files: number[], apart: string | null,
 *   pulls: { folder: string, file: string, track: number | null }[],
 *   gives: { to: string, title: string, file: string, track: number | null, into: string }[], leave: boolean,
 *   parts: { release: Shown, to: string[], mapped: number }[], whole: boolean,
 *   pair: { with: string[], how: string, best: boolean, mode: string } | null, chose: boolean }} FolderRow
 */

export const folders = $state({
  loaded: false,
  /** @type {FolderRow[]} */
  rows: [],
  threshold: 0.04,
  /** The library the rows are of. @type {number | null} */
  library: null,
});

export async function loadFolders() {
  const library = current();
  if (!library) return;
  const { status, data } = await api(`/api/libraries/${library.id}/matches`);
  if (isOk(status)) {
    folders.rows = data.rows;
    folders.threshold = data.threshold;
    folders.library = library.id;
  }
  folders.loaded = true;
}

/** Disc folders matched each on its own (on), or joined again (decision 0076): the folders
 *  the next match takes for them come back. @param {string} folder @param {boolean} on */
export async function discsApart(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'apart', on });
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}

/** A folder holding two albums matched as one (on), or split again (decision 0077): the
 *  album to match again comes back. @param {string} folder @param {boolean} on */
export async function asOne(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'whole', on });
  await loadFolders();
  return result;
}

/** An album's tracks in other folders left where they are (on), or gathered again (decision
 *  0078): the album to match again comes back. @param {string} folder @param {boolean} on */
export async function leaveTracks(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'leave', on });
  await loadFolders();
  return result;
}

/** What happens to two copies bound for one folder, chosen while Same new folder waits for
 *  the user ('wait' undoes it; decision 0075). @param {number} id @param {string} how */
export async function choosePair(id, how) {
  const result = await api(`/api/proposals/${id}/pair`, { how });
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}

/** Undo a pick: the album uses what it did before it. @param {number} id */
export async function undoPick(id) {
  const result = await api(`/api/proposals/${id}/unpick`, {});
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}
