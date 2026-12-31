// SPDX-License-Identifier: GPL-3.0-or-later
// A library whose music comes from another folder (decision 0092; Find24.dc.html): what is
// ready to go into the library, what stayed and why, and how many folders there and in the
// library itself wait in Identify.
import { api, isOk } from './api.js';
import { shownLibrary, sourcesOf, whenJobsEnd, pokeJobs, loadLibraries } from './library.svelte.js';
import { single } from './paced.js';
import { size } from './applying.svelte.js';

/**
 * @typedef {{ library: number, folder: string, copy_to: string, mode: 'move' | 'copy', there: boolean, ready: number,
 *   stayed: number, working: number, copied: number, behind: number, identify: number, sure: number, stuck: number, aside: number, waits: number, back: boolean, error?: string }} Source
 * @typedef {{ albums: number, tracks: number, covers: number, made: number, scans: number, lyrics: number, artist: number, other: number, bytes: number, owners?: number }} Carried what went with the albums, by kind (0104)
 * @typedef {{ folder: string, file: string, why: 'unread' | 'aside' | 'extra' | 'copy' | 'other' | 'after', of: string | null }} Left a music file that stays, and why
 * @typedef {{ mode: 'move' | 'copy', folder: string, to: string, ready: string[], stayed: { folder: string, reason: string }[], unsaid?: string[],
 *   hurt: string[], without: Record<string, number>, behind: Left[], waiting: number, pairs?: number, sizes: Record<string, number>, free: number | null, renames: boolean, there: Record<string, string>, releases: Record<string, string> }} Plan
 */

export const moving = $state({
  /** The library these are of; null while none was read. @type {number | null} */
  library: null,
  /** @type {Source[]} */
  sources: [],
  /** They couldn't be read, the last time they were asked for. */
  failed: false,
  /** What the library's own folder holds: its albums, those for Identify, and what waits to be written there. */
  own: { albums: 0, identify: 0, edited: 0 },
});

// A source of thousands of albums takes the service a while to count: while albums go one
// after another it is asked again only this often.
const LONG = 500;
const EVERY = 5000;
let readAt = 0;
/** @type {ReturnType<typeof setTimeout> | undefined} */
let later;

export const loadMoving = single(async () => {
  clearTimeout(later);
  later = undefined;
  const library = shownLibrary();
  if (!library || !sourcesOf(library).length) {
    moving.library = null;
    moving.sources = [];
    return;
  }
  const { status, data } = await api(`/api/libraries/${library.id}/sources`);
  readAt = Date.now();
  if (shownLibrary()?.id !== library.id) return;
  moving.failed = !isOk(status);
  if (moving.failed) return;
  moving.sources = data.sources;
  moving.own = data.own;
  moving.library = library.id;
});
whenJobsEnd(loadMoving);

/** Something of the library, or of where its music comes from, changed: read again, in a while where they are many. */
export function refreshMoving() {
  const many = moving.sources.reduce((n, s) => n + s.ready + s.working + s.copied + s.identify, 0) > LONG;
  const wait = many ? readAt + EVERY - Date.now() : 0;
  if (wait <= 0) void loadMoving();
  else later ??= setTimeout(loadMoving, wait);
}

/** The shown library's sources, once read. @returns {Source[]} */
export const sources = () => (moving.library !== null && moving.library === shownLibrary()?.id ? moving.sources : []);

/** Whether the shown library has sources that couldn't be read. */
export const sourcesLost = () => moving.failed && moving.library !== shownLibrary()?.id && sourcesOf(shownLibrary()).length > 0;

/** How many folders wait in Identify, the library's own and those its music comes from; null where it has none. */
export const toIdentify = () => (sources().length ? sources().reduce((n, s) => n + s.identify, moving.own.identify) : null);

const files = (/** @type {number} */ n) => `${n.toLocaleString('en-GB')} music ${n === 1 ? 'file' : 'files'}`;

/** How many music files stay where they are, and why; '' where none does (0101). @param {number} unread @param {number} extra @param {number} [other] */
export function staysSay(unread, extra, other = 0, second = 0) {
  const all = unread + extra + other + second;
  if (!all) return '';
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const kinds = [
    [unread, 'can’t be read', 'can’t be read'],
    [second, 'is a second copy of a track that goes', 'are second copies of tracks that go'],
    [extra, 'fits no track of its album’s release', 'fit no track of their album’s release'],
    [other, 'doesn’t look like its track', 'don’t look like their tracks'],
  ].filter(([x]) => x);
  const alone = kinds.length === 1;
  const said = kinds.map(([x, one, many]) => (alone ? `${x === 1 ? 'It' : 'They'} ${x === 1 ? one : many}` : `${n(/** @type {number} */ (x))} ${x === 1 ? one : many}`));
  const why = alone ? said[0] : `${said.slice(0, -1).join(', ')}, and ${said[said.length - 1]}`;
  return `${files(all)} ${all === 1 ? 'stays' : 'stay'} behind. ${why}.`;
}
/** Why one file stayed. @param {Left} left */
export const whyLeft = (left) => (left.why === 'unread' ? 'It can’t be read' : left.why === 'aside' ? 'It is damaged, and was set aside' : left.why === 'after' ? 'It came after the album was copied' : left.why === 'other' ? 'It doesn’t look like the track it was on' : left.why === 'copy' ? 'It is a second copy of a track of the album' : left.of ? `It fits no track of ${left.of}` : 'It fits no track of the album');

/** What is still only in the folder music comes from. @param {number} source
 *  @returns {Promise<{ folder: string, files: Left[], identify: number, stayed: number, ready: number, carried: Carried, aside: number, waits: number } | null>} */
export async function whatIsLeft(source) {
  const { status, data } = await api(`/api/libraries/${source}/left`);
  return isOk(status) ? /** @type {any} */ (data) : null;
}

/**
 * What went with the albums' tracks, one figure for each kind (decision 0104): it says that
 * covers and the rest were there already, as they are only looked for in Library.
 * @param {Carried} c @returns {{ num: number, label: string, hint: string }[]}
 */
export function carriedTiles(c) {
  const n = (/** @type {number} */ x, /** @type {string} */ one, /** @type {string} */ many) => (x === 1 ? one : many);
  const more = c.made ? `${c.made.toLocaleString('en-GB')} more ${n(c.made, 'was', 'were')} made from the tracks’ own` : '';
  return [
    { num: c.tracks, label: n(c.tracks, 'track', 'tracks'), hint: c.bytes ? size(c.bytes) : '' },
    { num: c.covers, label: n(c.covers, 'cover', 'covers'), hint: more },
    { num: c.scans, label: n(c.scans, 'booklet or scan', 'booklets and scans'), hint: '' },
    { num: c.lyrics, label: n(c.lyrics, 'lyrics file', 'lyrics files'), hint: '' },
    { num: c.artist, label: n(c.artist, 'artist picture or biography', 'artist pictures and biographies'), hint: c.artist ? 'from the artists’ folders' : '' },
    { num: c.other, label: n(c.other, 'other file', 'other files'), hint: c.other ? 'such as .cue and .log' : '' },
  ];
}
/** What went with one album, in a line. @param {any} r an album's result */
export function carriedLine(r) {
  const w = r.with ?? {};
  const say = (/** @type {number} */ x, /** @type {string} */ one, /** @type {string} */ many) => (x ? `${x} ${x === 1 ? one : many}` : '');
  return [say(r.written, 'track', 'tracks'), say(w.covers, 'cover', 'covers'), r.cover_of ? 'a cover made from the tracks’ own' : '', say(w.scans, 'booklet or scan', 'booklets and scans'), say(w.lyrics, 'lyrics file', 'lyrics files'), w.artist ? 'the artist’s own files' : '', say(w.other, 'other file', 'other files')].filter(Boolean).join(' · ');
}

/** What moving a source's albums would do. @param {number} source @returns {Promise<Plan | null>} */
export async function movePlan(source) {
  const { status, data } = await api(`/api/libraries/${source}/move`);
  return isOk(status) ? /** @type {Plan} */ (data) : null;
}

/** Move or copy albums into the library: those named, or every one that is ready. @param {number} source @param {string[]} [folders] */
export async function moveAlbums(source, folders) {
  const result = await api(`/api/libraries/${source}/move`, folders ? { folders } : {});
  await Promise.all([pokeJobs(), loadMoving()]);
  return result;
}

/** Let go of a folder music came from: the curator forgets it, and none of its files is touched. @param {number} source */
export async function forgetSource(source) {
  const result = await api(`/api/libraries/${source}/remove`, {});
  if (isOk(result.status)) {
    await loadLibraries();
    await loadMoving();
  }
  return result;
}
