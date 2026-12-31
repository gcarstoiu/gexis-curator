// SPDX-License-Identifier: GPL-3.0-or-later
// Refresh (decision 0131): what the sources have now asked for again, also where something is
// there already. What it could ask for, how far one is and what came of it, its Undo, and the
// last one that goes on or hasn't been looked at.
import { api, isOk } from './api.js';
import { current, lib, pokeJobs } from './library.svelte.js';
import { loadAlbums } from './albums.svelte.js';
import { loadArtists } from './artists.svelte.js';
import { paceOf } from './live.svelte.js';
import { single } from './paced.js';
import { fail, failed, takeBack } from './toast.svelte.js';

/**
 * @typedef {'covers' | 'pictures' | 'biographies' | 'lyrics' | 'tags' | 'sound'} Kind
 * @typedef {{ of: 'all' | 'some' | 'album' | 'artist', folders?: string[], artist?: string }} Scope
 * @typedef {{ kind: Kind, n: number, unit: 'album' | 'artist' | 'track', seconds: number, from: string[], off: string }} Planned
 * @typedef {{ state: 'none' | 'unused' | 'away', why: string, has: boolean, n: number, albums: { folder: string, title: string, artist: string }[] }} Said what a refresh of covers
 *   found for no album, found and couldn't use (why: for each, its reason), or couldn't ask (why: the service and what helps); n: how many albums, albums: the first of them; has: they have a cover of their own, which stays.
 * @typedef {{ kind: Kind, state: 'waiting' | 'going' | 'done' | 'stopped', done: number, total: number, new: number, same: number, larger?: number,
 *   kept: number, failed: { why: string, n: number }[], said: Said[] }} Came
 * @typedef {{ id: string, kind: Kind, title: string, artist: string, source: string, rows: { field: string, was: string, to: string }[],
 *   before: string | null, after: string | null, stands: boolean, can: boolean, n: number, note?: string }} Entry stands: whether the source's is in place now; can: whether that can be undone still.
 * @typedef {{ group: string, state: 'going' | 'done' | 'stopped', mine: boolean, of: Scope['of'], name: string, done: number, total: number,
 *   kinds: Came[], changes: Entry[], kept: Entry[], more: number, standing: number }} Refresh more: not listed; standing: how many can be undone, listed or not.
 */

/** What each kind is called, in the order they are asked for and shown. */
export const KINDS = /** @type {[Kind, string][]} */ ([
  ['covers', 'Covers'],
  ['pictures', 'Artist pictures'],
  ['biographies', 'Biographies'],
  ['lyrics', 'Lyrics'],
  ['tags', 'Titles, credits and dates'],
  ['sound', 'Tempo, key, moods and styles'],
]);

const EVERY = 2000;
const SEEN = 'curator.refresh.seen';
let seen = $state(/** @type {string[]} */ (JSON.parse(localStorage.getItem(SEEN) ?? '[]')));

// The refresh as it came, replaced whole (decision 0094).
let run = $state.raw(/** @type {Refresh | null} */ (null));
export const refresh = $state({
  /** The library it is of. @type {number | null} */
  library: null,
  /** The one the screens follow, once asked for; its run once it was read. */
  group: '',
  get run() {
    return run;
  },
  /** Its sheet is open: no other takes its place there. */
  open: false,
  /** Stop was pressed, and what was in progress goes on to its end. */
  stopping: false,
  /** The changes whose Undo or Use goes on, each with whether the source's is to be in place after. @type {Record<string, boolean>} */
  waits: {},
});

/** @param {number | null} library */
const at = (library) => `/api/libraries/${library}/refresh`;

/** Its name after "Refresh": what it is over. @param {{ of: Scope['of'], name: string }} r */
export const over = (r) => (r.of === 'all' ? 'the whole library' : r.name || (r.of === 'some' ? 'the selected albums' : r.of === 'album' ? 'the album' : 'the artist'));

/** How many are new, over all its kinds. @param {Refresh} r */
export const news = (r) => r.kinds.reduce((n, k) => n + k.new, 0);
/** How many albums a covers refresh found no usable cover for, or couldn't ask about, by what it says of them: not those whose own cover stays. @param {Refresh} r @param {Said['state'][]} states */
export const unsaid = (r, ...states) => r.kinds.reduce((n, k) => n + k.said.filter((g) => states.includes(g.state) && (g.state === 'away' || !g.has)).reduce((x, g) => x + g.n, 0), 0);
/** @param {Refresh} r */
export const percent = (r) => (r.total ? Math.min(100, Math.round((100 * r.done) / r.total)) : 0);

/** The refresh going on, or ended and not looked at yet, for its chip. @returns {Refresh | null} */
export const unseen = () => (run && refresh.library === current()?.id && !seen.includes(run.group) ? run : null);

/** What a refresh of these would ask for, and how long it takes. @param {Scope} scope */
export const planned = (scope) => api(`${at(current()?.id ?? null)}/plan`, scope);

/** Start one, and follow it. @param {Scope} scope @param {Kind[]} kinds @param {boolean} mine */
export async function startRefresh(scope, kinds, mine) {
  const library = current()?.id ?? null;
  const result = await api(at(library), { ...scope, kinds, mine });
  if (!isOk(result.status)) return result;
  sawRefresh();
  follow(library, result.data.group);
  await Promise.all([again(), pokeJobs()]);
  return result;
}

/** @param {number | null} library @param {string} group */
function follow(library, group) {
  clearTimeout(timer);
  run = null;
  Object.assign(refresh, { library, group, stopping: false, waits: {} });
}

/** The library's last one that goes on or wasn't looked at, from the service: started elsewhere,
 *  or before the page was opened. */
export async function findRefresh() {
  const library = current()?.id ?? null;
  if (library === null) return;
  if (refresh.library !== library) follow(library, '');
  const { status, data } = await api(at(library));
  if (!isOk(status) || current()?.id !== library || refresh.open) return;
  const group = data.group;
  if (!group || seen.includes(group) || group === refresh.group) return;
  follow(library, group);
  await again();
}

/** It was looked at: its chip goes. One that goes on keeps it. */
export function sawRefresh() {
  if (!run || run.state === 'going' || seen.includes(run.group)) return;
  seen = [...seen, run.group].slice(-50);
  localStorage.setItem(SEEN, JSON.stringify(seen));
}

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;
/** @param {number} [wait] */
function soon(wait = EVERY) {
  clearTimeout(timer);
  timer = setTimeout(again, paceOf(wait));
}

// How often in a row an Undo or Use was still to be seen while nothing was at work.
let idle = 0;
/** Read again now: what goes on is read every 2 seconds until it has ended. */
const again = single(async () => {
  clearTimeout(timer);
  const { library, group } = refresh;
  if (!group) return;
  const { status, data } = await api(`${at(library)}/${group}`);
  if (group !== refresh.group) return;
  if (!isOk(status)) {
    // Gone, or logged out: nothing to follow. Else the service didn't answer.
    if (status >= 400 && status < 500) follow(library, '');
    else soon(5000);
    return;
  }
  const went = run?.state === 'going';
  run = /** @type {Refresh} */ (data);
  if (run.state !== 'going') refresh.stopping = false;
  const settled = settle(run);
  if (settled || (went && run.state !== 'going')) await lists();
  if (run.state === 'going' || Object.keys(refresh.waits).length) soon();
});

/** What was written, or put back, shows in the lists: a new picture has a new address. */
const lists = () => Promise.all([loadAlbums(), loadArtists()]);

/** Takes out of what is waited for what has come. @param {Refresh} r @returns {boolean} whether all of it has */
function settle(r) {
  const waits = Object.entries(refresh.waits);
  if (!waits.length) return false;
  const now = new Map([...r.changes, ...r.kept].map((e) => [e.id, e.stands]));
  const left = waits.filter(([id, want]) => now.has(id) && now.get(id) !== want);
  // Nothing at work any more, and still as it was: it won't come.
  const busy = lib.jobs.some((j) => String(j.library).split(':')[0] === String(refresh.library) && ['running', 'queued', 'paused'].includes(j.state));
  idle = busy || left.length < waits.length ? 0 : idle + 1;
  if (left.length && idle > 3) {
    fail([{ head: left.length === 1 ? 'It stays as it is.' : `${left.length.toLocaleString('en-GB')} stay as they are.`, text: 'Settings → Diagnostics shows what the curator logged.' }], null, 'refresh');
    refresh.waits = {};
    return true;
  }
  refresh.waits = Object.fromEntries(left);
  return !left.length;
}

/** @param {string} path @param {object} body @param {Record<string, boolean>} waits @param {string} not what didn't happen, where it is refused */
async function change(path, body, waits, not) {
  takeBack('refresh');
  refresh.waits = { ...refresh.waits, ...waits };
  idle = 0;
  const result = await api(`${at(refresh.library)}/${refresh.group}/${path}`, body);
  if (!isOk(result.status)) {
    refresh.waits = Object.fromEntries(Object.entries(refresh.waits).filter(([id]) => !(id in waits)));
    return failed(result, not, 'refresh');
  }
  await pokeJobs();
  soon(600);
}

/** The albums a service couldn't be asked about, asked once more: a refresh of those, followed in place of this. */
export async function askAgain() {
  const library = refresh.library;
  const result = await api(`${at(library)}/${refresh.group}/again`, {});
  if (!isOk(result.status)) return failed(result, 'They weren’t asked again', 'refresh');
  follow(library, result.data.group);
  await Promise.all([again(), pokeJobs()]);
}

/** What was there before the refresh, back in place. @param {Entry} e */
export const undoOne = (e) => change('undo', { id: e.id }, { [e.id]: false }, `${e.title} wasn’t put back`);
/** The source's in place of the user's own, or of one undone. @param {Entry} e */
export const useOne = (e) => change('use', { id: e.id }, { [e.id]: true }, `${e.title} stays as it is`);
/** All of it. */
export const undoAll = () => change('undo', {}, Object.fromEntries([...(run?.changes ?? []), ...(run?.kept ?? [])].filter((e) => e.can).map((e) => [e.id, false])), 'It wasn’t undone');

export async function stopRefresh() {
  refresh.stopping = true;
  const result = await api(`${at(refresh.library)}/${refresh.group}/stop`, {});
  if (!isOk(result.status)) {
    refresh.stopping = false;
    failed(result, 'It wasn’t stopped', 'refresh');
  }
  await Promise.all([again(), pokeJobs()]);
}
