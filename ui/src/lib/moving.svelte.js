// SPDX-License-Identifier: GPL-3.0-or-later
// A library whose music comes from another folder (decision 0092; Find24.dc.html): what is
// ready to go into the library, what stayed and why, and how many folders there and in the
// library itself wait in Identify.
import { api, isOk } from './api.js';
import { shownLibrary, sourcesOf, whenJobsEnd, pokeJobs, loadLibraries } from './library.svelte.js';
import { single } from './paced.js';

/**
 * @typedef {{ library: number, folder: string, copy_to: string, mode: 'move' | 'copy', there: boolean, ready: number,
 *   stayed: number, working: number, copied: number, behind: number, identify: number, back: boolean }} Source
 * @typedef {{ folder: string, file: string, why: 'unread' | 'extra', of: string | null }} Left a music file that stays, and why
 * @typedef {{ mode: 'move' | 'copy', folder: string, to: string, ready: string[], stayed: { folder: string, reason: string }[],
 *   behind: Left[], waiting: number, bytes: number, free: number | null, renames: boolean }} Plan
 */

export const moving = $state({
  /** The library these are of; null while none was read. @type {number | null} */
  library: null,
  /** @type {Source[]} */
  sources: [],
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
  if (!isOk(status) || shownLibrary()?.id !== library.id) return;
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

/** How many folders wait in Identify, the library's own and those its music comes from; null where it has none. */
export const toIdentify = () => (sources().length ? sources().reduce((n, s) => n + s.identify, moving.own.identify) : null);

const files = (/** @type {number} */ n) => `${n.toLocaleString('en-GB')} music ${n === 1 ? 'file' : 'files'}`;

/** How many music files stay where they are, and why; '' where none does (0101). @param {number} unread @param {number} extra */
export function staysSay(unread, extra) {
  const all = unread + extra;
  if (!all) return '';
  const fit = extra === 1 ? 'fits no track of its album’s release' : 'fit no track of their album’s release';
  const why = !extra ? `${unread === 1 ? 'It' : 'They'} can’t be read` : !unread ? `${extra === 1 ? 'It' : 'They'} ${fit}` : `${unread.toLocaleString('en-GB')} can’t be read, and ${extra.toLocaleString('en-GB')} ${fit}`;
  return `${files(all)} ${all === 1 ? 'stays' : 'stay'} behind. ${why}.`;
}
/** Why one file stayed. @param {Left} left */
export const whyLeft = (left) => (left.why === 'unread' ? 'It can’t be read' : left.of ? `It fits no track of ${left.of}` : 'It fits no track of the album');

/** What is still only in the folder music comes from. @param {number} source
 *  @returns {Promise<{ folder: string, files: Left[], identify: number, stayed: number, ready: number } | null>} */
export async function whatIsLeft(source) {
  const { status, data } = await api(`/api/libraries/${source}/left`);
  return isOk(status) ? /** @type {any} */ (data) : null;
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
