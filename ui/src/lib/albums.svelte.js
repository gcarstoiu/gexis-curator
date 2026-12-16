// SPDX-License-Identifier: GPL-3.0-or-later
// The Albums page's data (Phase 12, decision 0040): every album of the library shown, as
// the last check read it, and one album's tracks. A search through track titles and file
// names asks the service; album and artist names, genres and folders are searched here.
import { api } from './api.js';
import { current } from './library.svelte.js';

/**
 * @typedef {{ folder: string, title: string, artist: string, files: number, formats: string[], year: number | null,
 *   genre: string, seconds: number, matched: boolean, embedded: number, unreadable: number, cover_file: string | null,
 *   added: string | null, state: string | null, proposal: number | null, found: boolean }} Album
 * @typedef {{ name: string, format: string | null, length: number | null, images: number, error: string | null,
 *   tags: Record<string, any> }} Track
 * @typedef {Album & { path: string, files: Track[], proposal: { id: number, state: string, found: boolean, error: string | null } | null }} Detail
 */

export const albums = $state({
  loaded: false,
  /** @type {number | null} */
  library: null,
  /** @type {Album[]} */
  list: [],
  /** @type {Record<string, Detail>} */
  details: {},
});

export async function loadAlbums() {
  const library = current();
  if (!library) return;
  const { status, data } = await api(`/api/libraries/${library.id}/albums`);
  if (status === 200) {
    if (albums.library !== library.id) albums.details = {};
    albums.list = data.albums;
    albums.library = library.id;
  }
  albums.loaded = true;
}

/** @param {string} folder */
export async function loadAlbum(folder) {
  const library = current();
  if (!library) return null;
  const { status, data } = await api(`/api/libraries/${library.id}/album?${new URLSearchParams({ folder })}`);
  if (status !== 200) return null;
  albums.details = { ...albums.details, [folder]: /** @type {Detail} */ (data) };
  return data;
}

/** Albums with a track title or file name holding the text, and which. @param {string} text */
export async function searchTracks(text) {
  const library = current();
  if (!library || text.trim().length < 2) return {};
  const { status, data } = await api(`/api/libraries/${library.id}/albums/search?${new URLSearchParams({ q: text.trim() })}`);
  return status === 200 ? /** @type {Record<string, string>} */ (data.found) : {};
}

/** The album's cover as the page shows it, or null when it has none. @param {Album} album */
export function coverUrl(album) {
  const library = current();
  if (!library || (!album.cover_file && !album.embedded)) return null;
  // Changed with the cover, so a new one isn't hidden by the browser's copy.
  const v = `${album.cover_file ?? ''}${album.embedded}${album.state ?? ''}`;
  return `/api/libraries/${library.id}/album/cover?${new URLSearchParams({ folder: album.folder, v })}`;
}

const PREVIEW = ['sure', 'picked', 'edited'];

/**
 * What matching made of an album, as a tag and a line; none for an album its files say is
 * matched. @param {Album} a
 * @returns {{ tag: string, cls: string, line: string } | null}
 */
export function status(a) {
  if (PREVIEW.includes(a.state ?? '')) return { tag: 'In the preview', cls: 'is-ok', line: 'Its changes wait in the preview. Nothing is written until it’s applied.' };
  if (a.state === 'applying') return { tag: 'Being written', cls: '', line: 'Its changes are being written now.' };
  if (a.state === 'working') return { tag: 'Being looked up', cls: '', line: 'The release you chose is being looked up.' };
  if (a.state === 'review') {
    return a.found
      ? { tag: 'Waiting in Review', cls: 'is-warn', line: 'Matching wasn’t sure which release it is; the choice waits in Review.' }
      : { tag: 'No release found', cls: 'is-warn', line: 'Matching found no release for it. A release link can be pasted in Review.' };
  }
  if (a.state === 'skipped') return { tag: 'Skipped in Review', cls: '', line: 'It was skipped in Review; the next match asks again.' };
  if (a.state === 'failed') return { tag: 'Not matched yet', cls: '', line: 'A busy service couldn’t finish it; the next match tries again.' };
  if (a.matched) return null;
  return { tag: 'Not matched yet', cls: '', line: 'Its files don’t name a MusicBrainz release yet.' };
}
