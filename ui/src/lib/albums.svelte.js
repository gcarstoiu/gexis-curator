// SPDX-License-Identifier: GPL-3.0-or-later
// The Library page's data (Phase 12, decision 0040): every album of the library shown, as
// the last check read it, and one album's tracks. A search through track titles and file
// names asks the service; album and artist names, genres and folders are searched here.
import { api, isOk, tagged } from './api.js';
import { single } from './paced.js';
import { sentence } from './toast.svelte.js';
import { current, lib, pokeJobs } from './library.svelte.js';
import { heldBy } from './jobs.svelte.js';

/**
 * @typedef {{ folder: string, title: string, artist: string, files: number, formats: string[], year: number | null,
 *   genre: string, seconds: number, matched: boolean, embedded: number, unreadable: number, wrong?: number, played?: boolean, cover_file: string | null,
 *   added: string | null, state: string | null, proposal: number | null, unwritten?: string | null, error?: string, found: boolean,
 *   albumartist?: string, artists?: string[], mbartist?: string, releasegroup?: string, quality?: string,
 *   read?: boolean, lyrics?: { synced: number, plain: number }, bpm?: number, key?: number, mood?: number,
 *   looked?: { state: string, instrumental: number } | null, analysed?: string | null, written?: string | null,
 *   waits?: string | null, asked?: string[],
 *   rename?: boolean, to?: string | null, unsure?: boolean, beside?: boolean, stays?: string | null, edition?: string, bare?: boolean, twice?: boolean,
 *   hurt?: number, of?: number, loose?: boolean, place?: 'identify' | 'library', discs?: number, strays?: number, split?: number, albumartists?: string[],
 *   words?: { instrumental: number, waiting: number, notfound: number, notlooked: number } | null,
 *   art?: string, mbartists?: string[], old?: number, old_read?: boolean, rates?: number[], depths?: number[], bands?: string[], bpms?: number[],
 *   keys?: string[], moods?: string[] }} Album
 * @typedef {{ name: string, format: string | null, length: number | null, images: number, error: string | null,
 *   ignored?: boolean, wrong?: string | null, of?: [string, number | null], tags: Record<string, any> }} Track
 * @typedef {Album & { path: string, files: Track[], proposal: { id: number, state: string, found: boolean, error: string | null } | null }} Detail
 */

// The rows as they came, replaced whole and never changed one by one: following each field of
// each of thousands of rows cost more than showing them (decision 0094).
let list = $state.raw(/** @type {Album[]} */ ([]));
export const albums = $state({
  loaded: false,
  /** The list couldn't be read, the last time it was asked for. */
  failed: false,
  /** @type {number | null} */
  library: null,
  get list() {
    return list;
  },
  set list(rows) {
    list = rows;
  },
  /** @type {Record<string, Detail>} */
  details: {},
  /** An album another screen asked the Library to open, such as the log's Open the album. @type {string | null} */
  open: null,
  /** One of Library's actions whose sheet another screen asked it to open, for every album
   *  that needs it: Home's To do (decision 0083). @type {string | null} */
  act: null,
});

const ask = tagged();
export const loadAlbums = single(async () => {
  const library = current();
  if (!library) return;
  const { status, data, same } = await ask(`/api/libraries/${library.id}/albums`, albums.loaded && albums.library === library.id);
  if (isOk(status)) {
    if (albums.library !== library.id) albums.details = {};
    albums.list = data.albums;
    albums.library = library.id;
    albums.loaded = true;
  }
  albums.failed = !same && !isOk(status);
});

/** @param {string} folder */
export async function loadAlbum(folder) {
  const library = current();
  if (!library) return null;
  const { status, data } = await api(`/api/libraries/${library.id}/album?${new URLSearchParams({ folder })}`);
  if (!isOk(status)) return null;
  albums.details = { ...albums.details, [folder]: /** @type {Detail} */ (data) };
  return data;
}

/** Albums with a track title or file name holding the text, and which. @param {string} text */
export async function searchTracks(text) {
  const library = current();
  if (!library || text.trim().length < 2) return {};
  const { status, data } = await api(`/api/libraries/${library.id}/albums/search?${new URLSearchParams({ q: text.trim() })}`);
  return isOk(status) ? /** @type {Record<string, string>} */ (data.found) : {};
}

/** The album's cover as the page shows it, or null when it has none; small, as a list shows it (decision 0096). @param {Album} album @param {boolean} [small] */
export function coverUrl(album, small = false) {
  const library = current();
  if (!library || (!album.cover_file && !album.embedded)) return null;
  // Changed with the cover, so a new one isn't hidden by the browser's copy; and with nothing
  // else: with the album's state in it, every cover was asked for anew as an action went
  // through the albums, from disks that were busy with it (rc.30 findings).
  const v = `${album.cover_file ?? ''}${album.embedded ? 1 : 0}${album.art ?? ''}`;
  return `/api/libraries/${library.id}/album/cover?${new URLSearchParams({ folder: album.folder, v, ...(small ? { size: 'small' } : {}) })}`;
}

// Covers that didn't come, by address: how often, and while the next try waits.
const missed = $state(/** @type {Record<string, { n: number, waits: boolean }>} */ ({}));
/** The cover to show for an album: its address, again after one that didn't come, or null for
 *  an album without one, or while the next try waits. @param {Album} album @param {boolean} [small] */
export function coverShown(album, small = false) {
  const url = coverUrl(album, small);
  const last = url ? missed[url] : null;
  if (!url || !last) return url;
  return last.waits || last.n > 4 ? null : `${url}&again=${last.n}`;
}
/** A cover didn't come: asked for again after a while, a few times. It was given up on at once,
 *  for as long as the page stayed (rc.30 findings). @param {Album} album @param {boolean} [small] */
export function coverMissed(album, small = false) {
  const url = coverUrl(album, small);
  if (!url || missed[url]?.waits) return;
  const n = (missed[url]?.n ?? 0) + 1;
  missed[url] = { n, waits: n <= 4 };
  if (n <= 4) setTimeout(() => (missed[url] = { n, waits: false }), 2000 * n);
}

const PREVIEW = ['sure', 'picked', 'edited'];

const EDIT_FAULTS = /** @type {Record<string, string>} */ ({
  busy: 'It is being looked up or written now. Try again once that has finished.',
  album: 'A field holds something the files can’t take: the year, a track or a disc must be a number.',
  tracks: 'A track’s number or disc must be a number.',
  cover: 'That cover can’t be used. Choose another JPEG or PNG.',
  folders: 'An album has moved since the page was loaded. Open it again.',
  nothing: 'Nothing has changed yet.',
});

/**
 * Send an edit, then wait while the library's worker works it out from the files: each
 * album either waits to be written, or says why it can't be edited.
 * @param {{ folders: string[], album: Record<string, any>, tracks?: Record<string, any>, cover?: any, write?: boolean }} body
 * @returns {Promise<{ ok: boolean, reason: string, edited: number, refused: string[], job?: number }>}
 */
export async function sendEdit(body) {
  const library = current();
  if (!library) return { ok: false, reason: 'No library is shown.', edited: 0, refused: [] };
  const result = await api(`/api/libraries/${library.id}/edit`, body);
  const { status, data } = result;
  if (!isOk(status)) return { ok: false, reason: sentence(result, EDIT_FAULTS[data.error] ?? 'The edit couldn’t be sent. Try again.'), edited: 0, refused: [] };
  void pokeJobs();
  for (let i = 0; i < 600; i++) {
    await new Promise((r) => setTimeout(r, i < 10 ? 300 : 1000));
    const got = await api(`/api/jobs/${data.job.id}/units`);
    if (!isOk(got.status)) continue;
    const units = /** @type {{ state: string, result: any, error: string | null }[]} */ (got.data.units);
    if (units.some((u) => u.state !== 'done' && u.state !== 'failed')) {
      // Its disk is away, or full: that is said, not waited for here.
      const held = heldBy(lib.jobs.find((j) => j.id === data.job.id));
      if (held) return { ok: false, reason: `Your edit is kept and written once its job goes on. ${held}`, edited: 0, refused: [] };
      continue;
    }
    const refused = units.filter((u) => u.state === 'failed' || u.result?.state !== 'edited').map((u) => u.result?.reason ?? u.error ?? 'It couldn’t be edited.');
    return { ok: refused.length === 0, reason: refused[0] ?? '', edited: units.length - refused.length, refused, job: /** @type {number} */ (data.job.id) };
  }
  return { ok: false, reason: 'Working out the changes is taking long. The album’s page shows when it is written.', edited: 0, refused: [] };
}

/** An album that came into the library damaged, or without its tracks that were (decision 0127):
 *  its mark, on its page and in the lists. @param {Album} a
 *  @returns {{ tag: string, cls: string, line: string } | null} */
export function hurtOf(a) {
  if (a.error) return { tag: 'Couldn’t be read', cls: 'is-warn', line: a.error };
  const gone = (a.of ?? 0) - a.files;
  if (gone > 0) return { tag: `${a.files} of ${a.of} tracks`, cls: 'is-aside', line: `${gone === 1 ? 'One of its tracks was' : `${gone} of its tracks were`} set aside as damaged, and stayed in the folder it came from.` };
  if (a.hurt) return { tag: `${a.hurt} damaged ${a.hurt === 1 ? 'track' : 'tracks'}`, cls: 'is-hurt', line: `${a.hurt === 1 ? 'It plays, but is' : 'They play, but are'} damaged: players skip a moment, or the end is missing.` };
  return null;
}

/**
 * What matching made of an album, as a tag and a line; none for an album its files say is
 * matched. @param {Album} a
 * @returns {{ tag: string, cls: string, line: string } | null}
 */
export function status(a) {
  if (a.error) return { tag: 'Couldn’t be read', cls: 'is-warn', line: a.error };
  // A sure release waits in Identify.
  if (a.unwritten) return { tag: 'Not written', cls: 'is-warn', line: `Your edit wasn’t written: ${a.unwritten.replace(/\.$/, '')}.` };
  if (a.state === 'edited') return { tag: 'Being written', cls: '', line: 'What was found for it is written next.' };
  if (PREVIEW.includes(a.state ?? '')) return { tag: 'Waiting in Identify', cls: 'is-ok', line: 'Its release waits for Use in Identify. Nothing is written until then.' };
  if (a.state === 'applying') return { tag: 'Being written', cls: '', line: 'Its changes are being written now.' };
  if (a.state === 'working') return { tag: 'Being looked up', cls: '', line: 'The release you chose is being looked up.' };
  if (a.state === 'editing') return { tag: 'Being worked out', cls: '', line: 'Your edit is being worked out from its files.' };
  // What identifying it again found waits in Identify (decision 0079).
  if (a.state === 'review') {
    return a.found
      ? { tag: 'Waiting in Identify', cls: 'is-warn', line: 'Identifying it again wasn’t sure which release it is: the choice waits in Identify.' }
      : { tag: 'No release found', cls: 'is-warn', line: 'Identifying it again found no release. A release link can be pasted in Identify.' };
  }
  if (a.state === 'skipped') return { tag: 'Skipped in Identify', cls: '', line: 'It was skipped in Identify.' };
  if (a.state === 'failed') return { tag: 'Not identified again', cls: '', line: 'A busy service couldn’t finish identifying it again. Try again later.' };
  if (hurtOf(a)) return hurtOf(a);
  if (a.loose) return { tag: 'Loose tracks', cls: 'is-ok', line: 'Single tracks of different albums, kept together.' };
  if (a.matched) return { tag: 'Identified', cls: 'is-ok', line: 'Its files name a MusicBrainz release.' };
  // In Library without a release: edited by hand, and added by the user (decision 0079).
  return { tag: 'Edited', cls: 'is-hand', line: 'Its tags were written by hand.' };
}

/**
 * Every tag of an album's files, read from the files now (Phase 14, decision 0042).
 * @typedef {{ name: string, error?: string, unshown?: string[], tags?: Record<string, any>, audio?: Record<string, any>, other?: Record<string, string> }} Tagged
 * @param {string} folder
 * @returns {Promise<Tagged[] | null>}
 */
export async function loadTags(folder) {
  const library = current();
  if (!library) return null;
  const { status, data } = await api(`/api/libraries/${library.id}/album/tags?${new URLSearchParams({ folder })}`);
  return isOk(status) ? data.files : null;
}
