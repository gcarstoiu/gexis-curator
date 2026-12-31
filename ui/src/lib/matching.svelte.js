// SPDX-License-Identifier: GPL-3.0-or-later
// Matching's proposals, for Identify and Library's check and write (Phase 5; decisions 0079, 0081).
import { api, isOk } from './api.js';
import { lib, current, stillLoading, sourcesOf, shownLibrary, working, whenJobsEnd } from './library.svelte.js';
import { refreshMoving } from './moving.svelte.js';
import { idleWait, paceOf } from './live.svelte.js';
import { profileQuery } from './profiles.svelte.js';
import { route } from './router.svelte.js';
import { LONG, EVERY, single } from './paced.js';
import { LABELS } from './tags.js';

/**
 * @typedef {{ id: number, folder: string, state: string, title: string, artist: string, files: number,
 *   top: { release: string, source?: string, title: string, artist: string, year: number | null, distance: number,
 *   acoustid: { files: number, agree: number } } | null, release: string | null,
 *   chosen: { release: string, source?: string, title: string, artist: string, year: number | null, distance: number,
 *   acoustid: { files: number, agree: number } } | null, changed_files: number,
 *   cover: boolean, sound?: boolean, lyrics?: boolean, error: string | null,
 *   pair?: { with: string[], how: string, best: boolean, mode: string } | null, to?: (string | null)[],
 *   job?: number | null, action?: string, alone?: boolean }} Summary
 */

export const match = $state({
  loaded: false,
  /** Changes whenever a proposal of the library shown does; null until they are read. @type {string | null} */
  mark: null,
  /** Those that wait to be written with what an action found (decision 0081): what the
   *  screens show of them. The rest are counted; Identify's folders say what each is. @type {Summary[]} */
  proposals: [],
  /** @type {Record<string, number>} */
  counts: {},
  /** @type {Record<number, any>} */
  details: {},
  /** An album to open when Identify opens next (from the Library page). @type {number | null} */
  focus: null,
  /** How many albums Identify holds (decision 0079), for Waiting for you. */
  identify: 0,
});

// The list's mark when last loaded, and when: while a run goes on, the list is loaded
// again only once it has changed (Phase 8).
let changed = '';
let loadedAt = 0;

export const loadProposals = single(async () => {
  const library = current();
  if (!library) return;
  const at = `/api/libraries/${library.id}/proposals`;
  // What an action found and hasn't written is the list (decision 0081). The counts say whether
  // there is any, and the list is asked for only then.
  let { status, data } = await api(`${at}?${match.loaded ? 'counts=1' : 'states=edited'}`);
  if (isOk(status) && !data.proposals && data.counts.edited) ({ status, data } = await api(`${at}?states=edited`));
  // Another page or library since: what it is about is asked for by itself.
  if (current()?.id !== library.id) return;
  if (isOk(status)) {
    match.proposals = data.proposals ?? [];
    match.counts = data.counts;
    match.identify = data.identify ?? 0;
    changed = match.mark = data.changed;
    loadedAt = Date.now();
    match.loaded = true;
  }
  // Not read: not loaded, so the next ask is for the whole list again, not for its counts.
});

// Asked again before the answer is here, the last one asked is the one kept.
let detailAsked = 0;
/** @param {number} id */
export async function loadDetail(id) {
  const mine = ++detailAsked;
  const { status, data } = await api(`/api/proposals/${id}`);
  if (isOk(status) && mine === detailAsked) match.details = { ...match.details, [id]: data };
  return isOk(status) ? data : null;
}

/** The library's match job, while it runs. */
export function matching() {
  const library = current();
  if (!library) return null;
  return lib.jobs.find((j) => j.library === String(library.id) && j.kind === 'match' && ['running', 'queued', 'paused'].includes(j.state)) ?? null;
}

/**
 * Match new music: albums without a proposal yet, and those a busy service left; or the
 * albums chosen on the Library page, matched again. @param {string[] | null} [folders]
 */
export async function matchNew(folders = null) {
  const library = current();
  if (!library) return { status: 0, data: {} };
  return api(`/api/libraries/${library.id}/match`, folders ? { folders } : {});
}

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;
// The pages that show the list itself, or read again when it changes; the others need only
// its counts. Library's runs, their sheets and its tiles are the list (decision 0081), and
// Home's To do says the same: read only once a minute, a run that found three albums showed
// one, and the other two later (rc.21 findings).
const LISTS = ['library', 'home', 'identify', 'jobs'];

/**
 * Keep the proposals current: while a match, pick, apply or undo runs, the counts every
 * 2 seconds, and the list when it has changed and a page that shows it is open, at most
 * every 10 seconds once it is long (Phase 8: a run of 10,000 albums); every 20 seconds
 * otherwise, every 60 while the service's events arrive (refresh, below, follows them).
 */
export function follow() {
  clearTimeout(timer);
  const library = current();
  const busy =
    working() ||
    !!match.counts.working ||
    !!match.counts.editing ||
    !!match.counts.applying;
  const step = async () => {
    // Nothing of a library shows while it is still being loaded (decision 0093); it is read
    // once the check has ended (refresh, below).
    if (!library || stillLoading()) return;
    if (sourcesOf(shownLibrary()).length) refreshMoving();
    if (!busy || !match.loaded) return loadProposals();
    // The same as when the service says something changed: the counts, and the list when it has.
    return refresh();
  };
  step().finally(() => {
    clearTimeout(timer);
    timer = setTimeout(follow, paceOf(busy ? 2000 : idleWait()));
  });
}

/** @type {ReturnType<typeof setTimeout> | undefined} */
let later;

/**
 * The counts now, and the list when it changed and a page that shows it is open, as
 * follow does: when the service says the library's proposals changed (events.svelte.js),
 * and when a job ends. A long list waits out its 10 seconds, then is read.
 */
export const refresh = single(async () => {
  const library = current();
  if (!library) return;
  if (!match.loaded) return loadProposals();
  const { status, data } = await api(`/api/libraries/${library.id}/proposals?counts=1`);
  if (!isOk(status) || current()?.id !== library.id) return;
  match.counts = data.counts;
  match.identify = data.identify ?? 0;
  match.mark = data.changed;
  if (!LISTS.includes(route.page) || data.changed === changed) return;
  const wait = (match.proposals.length > LONG ? EVERY : 0) - (Date.now() - loadedAt);
  clearTimeout(later);
  if (wait <= 0) await loadProposals();
  else later = setTimeout(refresh, wait);
});

whenJobsEnd(refresh);

export function unfollow() {
  clearTimeout(timer);
  clearTimeout(later);
}

const REGIONS = new Intl.DisplayNames(undefined, { type: 'region' });
/** A release country as MusicBrainz codes it, by name: XW is Worldwide, XE Europe. @param {string | null | undefined} code */
export function region(code) {
  if (!code) return '';
  if (code === 'XW') return 'Worldwide';
  if (code === 'XE') return 'Europe';
  try {
    return REGIONS.of(code) ?? code;
  } catch {
    return code;
  }
}

// beets' penalty names, as the review queue says them.
const PENALTIES = /** @type {Record<string, string>} */ ({
  album: 'title', artist: 'artist', album_id: 'release', tracks: 'number of tracks', track_title: 'track titles',
  track_length: 'lengths', track_index: 'track numbers', track_id: 'recordings', year: 'year',
  country: 'country', label: 'label', catalognum: 'catalogue number', media: 'format', mediums: 'discs',
  missing_tracks: 'missing tracks', unmatched_tracks: 'unmatched files', albumdisambig: 'edition',
  data_source: 'source', comp: 'compilation',
});

/** @param {Record<string, number>} penalties */
export function differs(penalties) {
  const names = Object.entries(penalties)
    .sort((a, b) => b[1] - a[1])
    .map(([key]) => PENALTIES[key] ?? key.replaceAll('_', ' '));
  return names.join(', ');
}

// The fields a proposal changes, as the check-and-write sheets name them.
export const FIELD_NAMES = /** @type {Record<string, string>} */ ({
  title: 'Title', artist: 'Artist', artists: 'Artists', artist_sort: 'Artist sort', album: 'Album',
  albumartist: 'Album artist', albumartists: 'Album artists', albumartist_sort: 'Album artist sort',
  track: 'Track number', tracktotal: 'Tracks', disc: 'Disc', disctotal: 'Discs', year: 'Year',
  original_year: 'Original year', albumtype: 'Release type', albumtypes: 'Release types',
  comp: 'Compilation', label: 'Label', country: 'Release country',
  mb_trackid: 'MusicBrainz recording', mb_releasetrackid: 'MusicBrainz track',
  mb_albumid: 'MusicBrainz release', mb_releasegroupid: 'MusicBrainz release group',
  mb_artistid: 'MusicBrainz artist', mb_artistids: 'MusicBrainz artists',
  mb_albumartistid: 'MusicBrainz album artist', mb_albumartistids: 'MusicBrainz album artists',
  composers: 'Composer', lyricists: 'Lyricist', arrangers: 'Arranger', remixers: 'Remixer',
  mb_workid: 'MusicBrainz work', conductors: 'Conductor', performers: 'Performers',
  producers: 'Producer', engineers: 'Engineer', mixers: 'Mixer', work: 'Work',
  movementname: 'Movement', movement: 'Movement number',
});
const PER_FILE = new Set([
  'title', 'artist', 'artists', 'artist_sort', 'track', 'disc',
  'mb_trackid', 'mb_releasetrackid', 'mb_artistid', 'mb_artistids',
  'composers', 'composer_sort', 'lyricists', 'arrangers', 'remixers', 'mb_workid', 'isrc',
  'conductors', 'performers', 'producers', 'engineers', 'mixers', 'work', 'movementname', 'movement',
]);
// A date's parts, shown as the one date the service sends whole (decision 0067).
const DATE_PARTS = /** @type {Record<string, string[]>} */ ({ date: ['year', 'month', 'day'], original: ['original_year', 'original_month', 'original_day'] });

/**
 * A tag's value as the check-and-write sheets show it: several values joined with a dot, so they read
 * apart from one value such as "A; B"; a flag as yes or no. @param {any} value
 */
function shown(value) {
  // A performer is [what they play or sing, name]: "Name (violin)", as Picard writes it.
  if (Array.isArray(value)) return value.map((v) => (Array.isArray(v) ? (v[0] ? `${v[1]} (${v[0]})` : v[1]) : v)).join(' · ');
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  return String(value);
}

// Matching's settings (decision 0041): the distance below which a match is chosen without
// asking, and whether a sure release waits for Use or is written when a match ends (0079).
// Shown as a score, 100 × (1 − distance) (decision 0074): 0.04 is 96%, the highest, 0.25, is 75%.
// Why a match of new music takes each album, from its plan's reasons.
const MATCH_WHY = /** @type {Record<string, string>} */ ({
  new: 'not identified before',
  changed: 'changed since they were identified',
  failed: 'not identified the last time',
  skipped: 'skipped before',
  again: 'chosen to identify again',
});
/** @param {Record<string, number>} reasons */
export const matchReasons = (reasons) =>
  Object.entries(reasons)
    .filter(([, n]) => n > 0)
    .map(([reason, n]) => `${n} ${MATCH_WHY[reason]}`)
    .join(', ');

export const DEFAULT_THRESHOLD = 0.04;
export const DEFAULT_PERCENT = 96;
export const LOWEST_PERCENT = 75;
export const settings = $state({ loaded: false, threshold: DEFAULT_THRESHOLD, sure: 'preview' });

// 100 × (1 − distance), with the float's noise taken off before rounding.
/** @param {number} d */
const hundredths = (d) => Math.round((1 - Number(d)) * 1e6) / 1e4;
/** A match's score: whole percent, rounded down, so one shown at the threshold's score is always within it (0074). @param {number} d */
export const score = (d) => Math.max(0, Math.floor(hundredths(d)));
/** The score a threshold asks for: rounded up, for the same reason. @param {number} t */
export const needed = (t) => Math.min(100, Math.ceil(hundredths(t)));
/** The distance a whole score stands for. @param {number} p */
export const fromScore = (p) => Math.round(100 - p) / 100;
