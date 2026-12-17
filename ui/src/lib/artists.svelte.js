// SPDX-License-Identifier: GPL-3.0-or-later
// Artist pictures and biographies (Phase 15, decision 0044): every album artist of the
// library, what was found for it, and the look-ups and writes, from the service.
import { api } from './api.js';
import { current } from './library.svelte.js';

/**
 * @typedef {{ staged: string, source: string, page: string, author: string, licence: string, width?: number, height?: number }} Found
 * @typedef {{ mbid: string, name: string, folder: string | null, albums: string[], has: string[], id: number | null,
 *   state: string | null, detail: { facts?: Record<string, string>, picture?: Found, background?: Found,
 *   bio?: { text: string, source: string, page: string, licence: string }, written?: { name: string }[], skipped?: string[],
 *   write_error?: string | null, changed_since?: string[] } | null }} Artist
 */

export const artists = $state({
  loaded: false,
  /** @type {Artist[]} */
  list: [],
  /** @type {any} */
  plan: null,
});

export async function loadArtists() {
  const library = current();
  if (!library) return;
  const [listed, plan] = await Promise.all([api(`/api/libraries/${library.id}/artists`), api(`/api/libraries/${library.id}/artists/plan`)]);
  if (listed.status === 200) artists.list = listed.data.artists;
  if (plan.status === 200) artists.plan = plan.data;
  artists.loaded = true;
}

/** @param {string} path @param {any} [body] */
async function act(path, body = {}) {
  const { status, data } = await api(path, body);
  await loadArtists();
  return { status, data };
}

export const lookUp = () => act(`/api/libraries/${current()?.id}/artists/look-up`);
/** @param {number[]} [ids] */
export const writeArtists = (ids) => act(`/api/libraries/${current()?.id}/artists/apply`, ids ? { artists: ids } : {});
/** @param {number[]} [ids] */
export const putBackArtists = (ids) => act(`/api/libraries/${current()?.id}/artists/put-back`, ids ? { artists: ids } : {});
/** @param {number} id */
export const dismiss = (id) => act(`/api/artists/${id}/dismiss`);
/** @param {number} id */
export const lookUpAgain = (id) => act(`/api/artists/${id}/again`);

/** @param {Artist} a @param {'picture' | 'background'} [kind] */
export const pictureUrl = (a, kind = 'picture') => (a.id && a.detail?.[kind]?.staged ? `/api/artists/${a.id}/${kind}?v=${a.detail[kind].staged.slice(0, 8)}` : null);

/** The picture to show for an artist: the one a look-up found, else the one already in its
 * folder (the Library's Artists view, decision 0053). @param {Artist} a */
export function artistPicture(a) {
  const found = pictureUrl(a);
  if (found) return found;
  const library = current();
  if (!library || !a.folder || !a.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg')) return null;
  return `/api/libraries/${library.id}/artists/folder-picture?${new URLSearchParams({ folder: a.folder })}`;
}

/** An artist's release groups in MusicBrainz, without bootlegs: for its page.
 * @param {string} mbid
 * @returns {Promise<{ groups?: { id: string, title: string, year: string, type: string, secondary: string[] }[], total?: number, error?: string }>} */
export async function discography(mbid) {
  const library = current();
  if (!library) return { error: 'No library' };
  const { status, data } = await api(`/api/libraries/${library.id}/artists/discography?${new URLSearchParams({ mbid })}`);
  return status === 200 ? data : { error: data?.error ?? 'MusicBrainz couldn’t be asked' };
}

/** The files a found artist would get, in its folder. @param {Artist} a */
export function plannedFiles(a) {
  const d = a.detail ?? {};
  const files = [...(d.picture ? ['folder.jpg', 'artist.jpg'] : []), ...(d.background ? ['fanart.jpg'] : []), ...(d.bio ? ['artist.nfo'] : [])];
  return files.filter((f) => !a.has.includes(f));
}

/** Who and what to credit, in one line. @param {Artist} a */
export function credits(a) {
  const d = a.detail ?? {};
  /** @param {Found | undefined} f */
  const by = (f) => (f ? [f.author, f.licence, f.source].filter(Boolean).join(', ') : '');
  return [
    d.picture ? `Picture: ${by(d.picture)}` : '',
    d.background ? `Background: ${by(d.background)}` : '',
    d.bio ? `Biography: ${[d.bio.source, d.bio.licence].filter(Boolean).join(', ')}` : '',
    'Facts: MusicBrainz',
  ].filter(Boolean).join(' · ');
}

/** The facts as one line. @param {Artist} a */
export function factsLine(a) {
  const f = a.detail?.facts ?? {};
  const years = f.begin ? `${f.begin.slice(0, 4)} to ${f.end ? f.end.slice(0, 4) : 'now'}` : '';
  return [f.type, f.area, years, `${a.albums.length} ${a.albums.length === 1 ? 'album' : 'albums'} in this library`].filter(Boolean).join(' · ');
}
