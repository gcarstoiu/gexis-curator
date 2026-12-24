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
  const { status, data } = await api(`/api/libraries/${library.id}/proposals?states=edited`);
  // Another page or library since: what it is about is asked for by itself.
  if (current()?.id !== library.id) return;
  if (isOk(status)) {
    match.proposals = data.proposals;
    match.counts = data.counts;
    match.identify = data.identify ?? 0;
    changed = match.mark = data.changed;
    loadedAt = Date.now();
  }
  match.loaded = true;
});

/** @param {number} id */
export async function loadDetail(id) {
  const { status, data } = await api(`/api/proposals/${id}`);
  if (isOk(status)) match.details = { ...match.details, [id]: data };
  return isOk(status) ? data : null;
}

/** The library's match job, while it runs. */
export function matching() {
  const library = current();
  if (!library) return null;
  return lib.jobs.find((j) => j.library === String(library.id) && j.kind === 'match' && ['running', 'queued', 'paused'].includes(j.state)) ?? null;
}

/** The last match job that finished. */
export function lastMatch() {
  const library = current();
  if (!library) return null;
  return lib.jobs.find((j) => j.library === String(library.id) && j.kind === 'match' && j.state === 'finished') ?? null;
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

/** @param {number} id @param {string} release a release ID or a MusicBrainz link @param {number} [part] */
export async function pickRelease(id, release, part = 0) {
  // One album of a folder holding two (decision 0077): its part.
  const result = await api(`/api/proposals/${id}/pick`, part ? { release, part } : { release });
  await loadProposals();
  return result;
}

/** @param {number} id */
export async function skipAlbum(id) {
  const result = await api(`/api/proposals/${id}/skip`, {});
  await loadProposals();
  return result;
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
    const { status, data } = await api(`/api/libraries/${library.id}/proposals?counts=1`);
    if (!isOk(status) || current()?.id !== library.id) return;
    match.counts = data.counts;
    match.identify = data.identify ?? 0;
    match.mark = data.changed;
    const wait = match.proposals.length > LONG ? EVERY : 0;
    if (LISTS.includes(route.page) && data.changed !== changed && Date.now() - loadedAt >= wait) await loadProposals();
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
export async function refresh() {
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
}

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
  album: 'title', artist: 'artist', album_id: 'release', tracks: 'tracks', track_title: 'track titles',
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
  return names.length ? names.join(', ') : 'nothing';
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

/**
 * A proposal's tag changes as the check-and-write sheets list them: a change made to every file once,
 * as "album" or "all N"; the rest per track.
 * @param {{ file: string, tags: { field: string, from: any, to: any }[], drop?: string[], dates?: Record<string, [string | null, string | null]> }[]} changes
 */
export function tagRows(changes) {
  const count = changes.length;
  /** @type {Map<string, { field: string, from: any, to: any, files: number[] }>} */
  const groups = new Map();
  changes.forEach((file, i) => {
    // A date that changes is one row, "Release date 2011 → 2011-11-03", not its parts.
    const dates = file.dates ?? {};
    const parts = new Set(Object.keys(dates).flatMap((k) => DATE_PARTS[k] ?? []));
    const tags = [...file.tags.filter((t) => !parts.has(t.field)), ...Object.entries(dates).map(([k, [from, to]]) => ({ field: k, from, to }))];
    for (const t of tags) {
      const key = PER_FILE.has(t.field) && t.field.startsWith('mb_') ? `${t.field}|${t.from}|*` : `${t.field}|${t.from}|${t.to}`;
      const g = groups.get(key) ?? { field: t.field, from: t.from, to: t.to, files: [] };
      g.files.push(i);
      groups.set(key, g);
    }
  });
  const rows = [];
  for (const g of groups.values()) {
    const every = g.files.length === count;
    const where = every ? (PER_FILE.has(g.field) ? `all ${count}` : 'album') : g.files.length === 1 ? `track ${g.files[0] + 1}` : `${g.files.length} files`;
    const perFileId = PER_FILE.has(g.field) && g.field.startsWith('mb_');
    rows.push({
      where,
      // Any other tag by the name Edit gives it (Phase 14): genre, BPM, key, mood and the rest.
      field: FIELD_NAMES[g.field] ?? LABELS[g.field] ?? g.field,
      now: g.from || g.from === 0 ? shown(g.from) : 'none',
      after: perFileId ? (g.from ? 'changed on each file' : 'added to each file') : g.to === null || g.to === undefined ? 'none' : shown(g.to),
      nowCls: g.from ? 'cq-before' : 'cq-quiet',
      afterCls: g.from ? 'cq-after' : 'cq-new',
    });
  }
  // Old tags cleared (decision 0056), by name.
  /** @type {Map<string, number[]>} */
  const dropped = new Map();
  changes.forEach((file, i) => {
    for (const name of file.drop ?? []) dropped.set(name, [...(dropped.get(name) ?? []), i]);
  });
  for (const [name, files] of dropped) {
    const where = files.length === count ? `all ${count}` : files.length === 1 ? `track ${files[0] + 1}` : `${files.length} files`;
    rows.push({ where, field: `Old tag ${name}`, now: 'there', after: 'removed', nowCls: 'cq-before', afterCls: 'cq-quiet' });
  }
  return rows;
}

// Matching's settings (decision 0041): the distance below which a match is chosen without
// asking, and whether a sure release waits for Use or is written when a match ends (0079).
// Shown as a score, 100 × (1 − distance) (decision 0074): 0.04 is 96%, the highest, 0.25, is 75%.
// Why a match of new music takes each album, from its plan's reasons.
const MATCH_WHY = /** @type {Record<string, string>} */ ({
  new: 'not identified before',
  changed: 'changed since they were identified',
  failed: 'a busy service couldn’t finish',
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

/** A library profile's matching settings (decision 0070): the shown library's by default. @param {number | null} [profile] */
export async function loadSettings(profile = current()?.profile?.id ?? null) {
  if (profile == null) return;
  const { status, data } = await api('/api/matching' + profileQuery(profile));
  if (isOk(status)) Object.assign(settings, data, { loaded: true });
}


// 100 × (1 − distance), with the float's noise taken off before rounding.
/** @param {number} d */
const hundredths = (d) => Math.round((1 - Number(d)) * 1e6) / 1e4;
/** A match's score: whole percent, rounded down, so one shown at the threshold's score is always within it (0074). @param {number} d */
export const score = (d) => Math.max(0, Math.floor(hundredths(d)));
/** The score a threshold asks for: rounded up, for the same reason. @param {number} t */
export const needed = (t) => Math.min(100, Math.ceil(hundredths(t)));
/** The distance a whole score stands for. @param {number} p */
export const fromScore = (p) => Math.round(100 - p) / 100;
