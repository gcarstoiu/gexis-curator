// SPDX-License-Identifier: GPL-3.0-or-later
// The library, its checks and its health report, from the service (Phase 4).
// Jobs are asked for every 2 seconds while a job runs, and every 20 otherwise; every 60
// while the service's events arrive, which say when to ask sooner (events.svelte.js).
import { api, isOk, tagged } from './api.js';
import { failed, sentence } from './toast.svelte.js';
import { idleWait, paceOf } from './live.svelte.js';
import { single } from './paced.js';
import { route } from './router.svelte.js';
import { session } from './session.svelte.js';
import { nameOf, startedOf } from './jobNames.js';
import { readStored, writeStored } from './stored.js';

/**
 * @typedef {{ names: string[], shows: Record<string, string[]>, album: Record<string, string[]> | null }} Outcome
 * @typedef {{ conflicts: string[], favour: string | null, options: { id: string, names: string[], outcomes: Outcome[] }[],
 *   outcomes: Outcome[] }} Several
 * @typedef {{ id: number, name: string, folder: string, mode: 'inplace' | 'copy' | 'move', copy_to: string | null,
 *   players: string[], player_names: string[], favour: string | null, id3: string, template: string | null,
 *   set_by: number | null, several: Several,
 *   counts: { albums: number, files: number, bytes: number, stale?: number, wrong?: number }, profile: { id: number, name: string } | null,
 *   empty?: boolean, gone?: boolean, error?: string, watched_for?: number | null, every?: number | null, watch?: Watch | null, source_for?: number | null, own?: string,
 *   loose: import('./loose.svelte.js').Way }} Library
 * @typedef {{ folder: string | null, every: number, library: number | null, fault?: string | null, unopened?: string[] }} Watch
 * @typedef {{ id: number, library: string, kind: string, state: string, created: string,
 *   started: string | null, finished: string | null, units: { total: number, done: number, failed: number } ,
 *   services?: { name: string, done: number, left: number | null, every: number, busy: boolean, until?: string | null, waiting?: boolean, seconds_left: number | null }[], waiting_for?: string[],
 *   seconds_left?: number | null, params?: Record<string, any>, outcomes?: Record<string, number>,
 *   came?: { albums: number, part: number, not: number, songs: number }, found?: number, wrong?: number, waiting?: string, away?: string, unanswered?: string, undoing?: { all: boolean, folders: string[], says: string }, now?: string[], name?: { act: string, what: string }, at?: number, left?: Record<string, number>, again?: number }} Job
 * @typedef {{ album: string, message: string, title?: string, artist?: string, file?: string, folders?: string[] }} Finding
 * @typedef {{ section: string, title: string, about: string, source: string, findings: Finding[], error: string | null }} Section
 * @typedef {{ section: string, title: string, about: string, found: { name: string, why: string }[] }} Outside
 * @typedef {{ id: number, created: string, summary: Record<string, number>, sections: Section[], outside?: Outside[],
 *   albums: Record<string, { title: string, artist: string, files: number, formats: string[] }> }} Report
 */

// The library every page shows, kept in this browser (ph-first-release).
const SHOWN = 'curator.library';

// The health report as it came, replaced whole (decision 0094).
let report = $state.raw(/** @type {Report | null} */ (null));
let previous = $state.raw(/** @type {Report | null} */ (null));
export const lib = $state({
  loaded: false,
  /** The libraries couldn't be read, the last time they were asked for. */
  failed: false,
  /** @type {number | null} */
  shown: Number(readStored(SHOWN, 0)) || null,
  /** @type {Library[]} */
  libraries: [],
  /** @type {Job[]} */
  jobs: [],
  /** What the screens go by of the jobs that aren't sent, which are all but the newest: each library's first check, and how many jobs ended.
   * @type {{ loaded: Record<string, { id: number, finished: string }>, ended: { finished: number, cancelled: number, covers: number, artists: number } }} */
  facts: { loaded: {}, ended: { finished: 0, cancelled: 0, covers: 0, artists: 0 } },
  jobsLoaded: false,
  /** The jobs were asked for once, whatever came of it. */
  jobsAsked: false,
  get report() {
    return report;
  },
  set report(found) {
    report = found;
  },
  get previous() {
    return previous;
  },
  set previous(found) {
    previous = found;
  },
  /** The library the report is of, once it is read; null when it is to be read again. @type {number | null} */
  reportOf: null,
  /** The report couldn't be read, the last time it was asked for. */
  reportFailed: false,
});

/** @type {ReturnType<typeof setTimeout> | undefined} */
let timer;
let watching = false;

// New library (decision 0070): asked for from the library list, opened by the Library page.
export const newLibrary = $state({ open: false });
// A Settings tab asked for from elsewhere: Library settings opens Settings → Libraries.
export const settingsView = $state({ tab: '' });

/** The library every page shows: the one picked in the sidebar, else the first. The folder a
 *  library's music comes from is never one: it is that library's (decision 0092). */
export function shownLibrary() {
  const picked = lib.libraries.find((l) => l.id === lib.shown);
  const id = picked?.source_for ?? picked?.id;
  return lib.libraries.find((l) => l.id === id) ?? lib.libraries.find((l) => !l.source_for) ?? null;
}

/** The folders a library's music comes from (decision 0092). @param {Library | null} library */
export const sourcesOf = (library) => (library ? lib.libraries.filter((l) => l.source_for === library.id) : []);

/** Libraries as a person counts them: neither a watched folder nor one music comes from. */
export const libraries = () => lib.libraries.filter((l) => !l.watched_for && !l.source_for);

/** The library a folder is or lies in, whose albums those that land there become (0023). @param {string} folder @param {number} [id] a library that isn't meant */
export const landsIn = (folder, id) => (folder ? (libraries().find((l) => l.id !== id && (folder === l.folder || folder.startsWith(l.folder + '/'))) ?? null) : null);

// The folder Identify shows, where the library's music comes from another (decision 0092).
export const identifyIn = $state({ id: /** @type {number | null} */ (null), show: '' });

/** What this page is about: the library shown; on Identify, the folder its music comes from,
 *  whose folders are identified there, or the library's own, as picked on the page. */
export function current() {
  const library = shownLibrary();
  if (route.page !== 'identify') return library;
  const sources = sourcesOf(library);
  return sources.find((l) => l.id === identifyIn.id) ?? (identifyIn.id === library?.id ? library : (sources[0] ?? library));
}

/** The queues of the page's jobs: its library's, and those of the folders its music comes from. */
const queues = (/** @type {Library | null} */ library) => new Set(library ? [library, ...sourcesOf(library)].map((l) => String(l.id)) : []);

/** Show another library on every page; nothing is read or written by it. @param {number} id */
export function showLibrary(id) {
  lib.shown = lib.libraries.find((l) => l.id === id)?.source_for ?? id;
  identifyIn.id = null;
  writeStored(SHOWN, lib.shown);
  lib.report = null;
  lib.previous = null;
  lib.reportOf = null;
  lib.reportFailed = false;
}

export async function loadLibraries() {
  const { status, data } = await api('/api/libraries');
  if (isOk(status)) {
    /** @type {Library[]} */
    const all = data.libraries;
    // A watched folder is a library of its own, named for the one its albums move into
    // (decision 0056).
    lib.libraries = all.map((l) => {
      if (l.watched_for) return { ...l, name: `Incoming for ${all.find((t) => t.id === l.watched_for)?.name ?? 'a library'}` };
      // The folder a library's music comes from is that library, and works as its profile says
      // (decision 0092).
      const home = l.source_for ? all.find((t) => t.id === l.source_for) : null;
      // Its own name, as the service gives it ("Music (old folder)"), tells it from the library where both are listed.
      return home ? { ...l, own: l.name, name: home.name, profile: home.profile, players: home.players, player_names: home.player_names, template: home.template } : l;
    });
    session.first = !!data.first;
  }
  lib.failed = !isOk(status);
  lib.loaded = true;
}

/** A library's watched folder for new music (decision 0056). @param {number} id */
export async function loadWatch(id) {
  const { status, data } = await api(`/api/libraries/${id}/watch`);
  return isOk(status) ? /** @type {Watch} */ (data) : null;
}

const WATCH_FAULTS = /** @type {Record<string, (data: any) => string>} */ ({
  every: () => 'Choose how often to look.',
  folder: () => 'That folder can’t be watched: it must be inside a mounted folder, and no system’s own, such as a recycle bin.',
  taken: (d) => `That folder is the ${d.library} library already.`,
  inside: (d) => `That folder is inside the ${d.library} library. Choose one outside it.`,
  holds: (d) => `That folder holds the ${d.library} library. Choose one beside it.`,
  readonly: () => 'That folder is mounted read-only, so albums can’t be moved out of it.',
  copy: () => 'A library that builds a clean copy keeps its originals as they are, so nothing is moved into its folder.',
  busy: () => 'A job of the watched folder is under way. Change this once it has finished.',
  written: (d) => d.reason || 'Albums moved in from the watched folder can still be put back. Put them back, or clear the undo records, first.',
});

/** What is said of a watched folder's files that can't be opened. @param {string[]} files */
export const unopened = (files) =>
  files.length === 1
    ? `${files[0]} can’t be opened. It is tried again when something changes there, or once a day.`
    : `${files[0]} and ${(files.length - 1).toLocaleString('en-GB')} more can’t be opened. They are tried again when something changes there, or once a day.`;

/** Watch a folder, change how often, or stop (folder null). @param {number} id @param {string | null} folder @param {number} every */
export async function setWatch(id, folder, every) {
  const result = await api(`/api/libraries/${id}/watch`, { folder, every });
  if (isOk(result.status)) {
    await loadLibraries();
    return { ok: true, watch: /** @type {Watch} */ (result.data) };
  }
  // The service's own words (decision 0061); the sheet's where it gives none.
  return { ok: false, fault: sentence(result, WATCH_FAULTS[result.data?.error]?.(result.data) ?? 'The watched folder couldn’t be saved. Try again.') };
}

const ask = tagged();
/** The library the report held is of, also once it is to be read again. */
let reported = 0;
export const loadReport = single(async () => {
  const library = current();
  if (!library) return;
  const { status, data, same } = await ask(`/api/libraries/${library.id}/report`, reported === library.id && lib.report !== null);
  // One that comes once another library is shown is not that one's.
  if (current()?.id !== library.id) return;
  if (isOk(status)) {
    lib.report = data.report;
    lib.previous = data.previous;
    reported = library.id;
  }
  if (same || isOk(status)) lib.reportOf = library.id;
  lib.reportFailed = !same && !isOk(status);
});

// The pages that read the health report. A large library's is large: the others don't ask
// for it (rc.23 findings), and one that does reads it as it opens (App.svelte).
export const WITH_REPORT = ['home', 'health', 'library', 'jobs'];

/** The report changed: read again where it shows, else as a page that shows it opens. */
export function reportChanged() {
  if (WITH_REPORT.includes(route.page)) return loadReport();
  lib.reportOf = null;
}

/** The latest check of the page's library: its scan and the report job queued behind it; or,
 *  while it goes on, that of the folder its music comes from. */
export function latestCheck() {
  const library = current();
  if (!library) return null;
  const all = [library, ...sourcesOf(library)].map(checkOf).filter((c) => c !== null);
  return all.find((c) => c.active?.kind === 'scan' && c.active.state !== 'queued') ?? all.find((c) => c.active) ?? checkOf(library) ?? all[0] ?? null;
}

/** @param {Library} library */
function checkOf(library) {
  const mine = lib.jobs.filter((j) => j.library === String(library.id));
  const scan = mine.find((j) => j.kind === 'scan');
  if (!scan) return null;
  const report = mine.find((j) => j.kind === 'report' && j.id > scan.id) ?? null;
  const parts = [scan, report].filter((j) => j !== null);
  const active = parts.find((j) => ['running', 'queued', 'paused'].includes(j.state)) ?? null;
  // A folder music comes from has no health report: its check ends with its scan.
  const last = library.source_for ? scan : report;
  return { scan, report, active, finished: !active && last?.state === 'finished' ? last.finished : null };
}

/**
 * The library shown, while it is loaded for the first time: its folders being found, then
 * read, then its health report written (rc.23 findings). Its lists hold only part of it
 * until then, so no screen says that there is nothing left. Null once it is loaded, and for a
 * check of a library loaded before.
 */
export function loading() {
  const check = latestCheck();
  if (!check?.active) return null;
  const { scan, active } = check;
  const before = (lib.facts.loaded[scan.library]?.id ?? scan.id) < scan.id;
  if (before && !scan.params?.load) return null;
  const { done, failed: bad, total } = scan.units;
  const finding = !!scan.params?.listing;
  const read = done + bad;
  return {
    finding,
    found: scan.found ?? 0,
    read,
    total,
    pct: active.kind === 'report' ? 100 : total ? Math.round((100 * read) / total) : 0,
    seconds: active === scan ? (scan.seconds_left ?? null) : null,
    paused: active.state === 'paused',
    // The files that don't play, so far (decision 0113).
    wrong: scan.wrong ?? 0,
  };
}

/**
 * The page's library while its files are loaded for the first time: Home, Identify and
 * Library then show how far it is and nothing else (decision 0093), so that nothing is
 * started on part of it. Null for a library in use that more albums now come into from
 * another folder: only that folder is being read.
 */
export function stillLoading() {
  const now = loading();
  const library = current();
  if (!now || !library) return null;
  const scan = latestCheck()?.scan;
  if (!scan || scan.library === String(library.id)) return now;
  const used = (lib.facts.loaded[String(library.id)]?.finished ?? scan.created) < scan.created;
  return used ? null : now;
}

/** @param {string | null} iso @returns {string} as 14 December, 21:40 */
export function when(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  return `${date.toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}, ${date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`;
}

/** A job that identifies, writes or puts back albums on its library's own queue, or works out
 *  where thousands of them go (decision 0092). @param {Job} j */
const isWork = (j) => (['match', 'apply', 'undo', 'delete-copies'].includes(j.kind) && !j.library.includes(':')) || (j.kind === 'edit' && !!j.params?.place);

/** Whether such a job of the page's library runs or waits. */
export const working = () => {
  const mine = queues(current());
  return lib.jobs.some((j) => mine.has(j.library.split(':')[0]) && isWork(j) && ['running', 'queued', 'paused'].includes(j.state));
};

/** The jobs that take the shown library's albums out of the folder its music comes from, while they run or wait: the one that runs first. */
export const movingJobs = () => {
  const mine = queues(shownLibrary());
  const first = (/** @type {Job} */ j) => (j.state === 'running' ? 0 : j.state === 'paused' ? 1 : 2);
  return lib.jobs
    .filter((j) => mine.has(j.library.split(':')[0]) && (j.params?.place || (j.kind === 'apply' && (j.params?.copies || j.params?.moves))) && ['running', 'queued', 'paused'].includes(j.state))
    .sort((a, b) => first(a) - first(b) || a.id - b.id);
};

/** A running match, apply, undo or delete, as the shell shows it; else the check's progress. */
export function activity() {
  const mine = queues(shownLibrary());
  // The one that runs, before any that waits its turn or is paused.
  const working = lib.jobs.filter((j) => mine.has(j.library.split(':')[0]) && isWork(j));
  const running = ['running', 'paused', 'queued'].map((state) => working.find((j) => j.state === state)).find(Boolean);
  if (!running) return progress();
  const { done, total } = running.units;
  const pct = `${total ? Math.round((100 * done) / total) : 0}%`;
  const paused = running.state === 'paused';
  // What it waits for: a service that doesn't answer, or one it asked and has no answer from yet.
  const names = [...new Set([...(running.services ?? []).filter((s) => (s.busy && !s.until) || s.waiting).map((s) => s.name), ...(running.waiting_for ?? [])])];
  const holds = paused ? '' : running.unanswered || (names.length ? `Waiting for ${names.join(' and ')}` : '');
  return {
    state: paused ? 'paused' : 'running', running: !paused, finding: false, pct, bar: paused ? 'cq-bar--idle' : '', chip: paused ? '' : 'cq-chip--ok',
    line: `${nameOf(running)} · ${paused ? 'paused at ' : ''}${done} of ${total}`,
    sub: `${done} of ${total} ${running.kind === 'delete-copies' ? 'folders' : 'albums'} · ${holds || (running.kind === 'match' ? (running.params?.apply ? 'those with a match are written when it ends' : 'nothing is written') : running.kind === 'delete-copies' ? 'it can’t be undone' : 'undo kept for every file')}`,
  };
}

/** A check that read nothing, as the library's folder couldn't be read. @param {Job} scan */
export const checkFailed = (scan) => !scan.units.done && scan.units.failed > 0;

/** The check's progress as the shell, Home and Jobs show it. */
export function progress() {
  const check = latestCheck();
  if (!check) return null;
  const { scan, active } = check;
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const act = loading() ? `Loading ${current()?.name ?? ''}`.trim() : 'Checking';
  const read = `${n(scan.units.done)} of ${n(scan.units.total)} ${scan.units.total === 1 ? 'folder' : 'folders'} read`;
  if (!active && checkFailed(scan)) {
    return { state: 'finished', running: false, finding: false, pct: '100%', bar: 'cq-bar--idle', chip: '', line: `Couldn’t be checked · ${when(check.finished)}`, sub: 'Its folder couldn’t be read. What the curator knows of it is kept.' };
  }
  if (!active) {
    return { state: 'finished', running: false, finding: false, pct: '100%', bar: '', chip: 'cq-chip--ok', line: `Checked · ${when(check.finished)}`, sub: `${scan.units.done} ${scan.units.done === 1 ? 'album' : 'albums'} read · nothing changed · finished ${when(check.finished)}` };
  }
  const writing = active.kind === 'report';
  const pct = writing ? '100%' : `${scan.units.total ? Math.round((100 * scan.units.done) / scan.units.total) : 0}%`;
  if (active.state === 'paused') {
    return { state: 'paused', running: false, finding: false, pct, bar: 'cq-bar--idle', chip: '', line: `${loading() ? 'Loading' : 'Check'} paused · ${read}`, sub: `Paused at ${read}. It carries on from the next folder.` };
  }
  // Its folders are found first: how many there are isn't known until then (rc.23 findings).
  const finding = !writing && !!scan.params?.listing;
  const doing = writing ? 'writing the report' : finding ? (scan.found ? `${n(scan.found)} folders found so far` : 'looking through its folders') : read;
  return { state: 'running', running: true, finding, pct, bar: '', chip: 'cq-chip--ok', line: `${act} · ${doing}`, sub: `${doing[0].toUpperCase()}${doing.slice(1)} · nothing is changed` };
}

/**
 * Which jobs have ended, as a mark that changes with each that does: what they wrote is read
 * again then. How many have wouldn't do, as the jobs listed are the newest; and one cancelled
 * still finishes what it is at. @param {(j: Job) => boolean} [which]
 */
export const endedMark = (which = () => true) =>
  lib.jobs
    .filter((j) => !['running', 'queued', 'paused'].includes(j.state) && which(j))
    .map((j) => (j.state === 'cancelled' ? `${j.id}:${j.units.done + j.units.failed}` : j.id))
    .join();

/** @type {(() => unknown)[]} */
const ended = [];
/** Told when a job has ended since the jobs were last read: what it changed is read again. @param {() => unknown} then */
export function whenJobsEnd(then) {
  ended.push(then);
}

/** @type {Promise<void> | null} */
let polling = null;
let again = false;

/** Read the jobs; asked again while reading, read once more after. One timer at a time. */
async function poll() {
  if (polling) {
    again = true;
    return polling;
  }
  clearTimeout(timer);
  polling = read();
  try {
    await polling;
  } finally {
    polling = null;
  }
  if (again) {
    again = false;
    await poll();
  }
}

/** The jobs as the service sends them: what runs or waits, the newest that ended, and what it says of the rest. @param {any} data */
export function takeJobs(data) {
  lib.jobs = data.jobs;
  lib.facts = { loaded: data.loaded, ended: data.ended };
}

async function read() {
  try {
    await readJobs();
  } finally {
    // One thing failing after the jobs were read (the libraries, a screen's callback) doesn't
    // end the asking for good.
    const busy = lib.jobs.some((j) => j.state === 'running' || j.state === 'queued') || !!latestCheck()?.active;
    clearTimeout(timer);
    if (watching) timer = setTimeout(poll, paceOf(busy ? 2000 : idleWait()));
  }
}

async function readJobs() {
  const was = latestCheck()?.active;
  const before = new Set(lib.jobs.filter((j) => ['running', 'queued', 'paused'].includes(j.state)).map((j) => j.id));
  const { status, data } = await api('/api/jobs');
  if (isOk(status)) {
    takeJobs(data);
    lib.jobsLoaded = true;
  }
  lib.jobsAsked = true;
  const now = latestCheck()?.active;
  const over = lib.jobs.filter((j) => before.has(j.id) && (j.state === 'finished' || j.state === 'cancelled'));
  if ((was && !now) || over.some((j) => ['apply', 'undo', 'delete-copies'].includes(j.kind))) await loadLibraries();
  if (was && !now) await reportChanged();
  if (over.length) {
    for (const then of ended) then();
  }
}

/** Keep the jobs current while logged in. */
export function watch() {
  if (watching) return;
  watching = true;
  poll();
}

/** Look at the jobs now: one was just started, so its progress shows at once. */
export async function pokeJobs() {
  clearTimeout(timer);
  if (watching) await poll();
}

export function unwatch() {
  watching = false;
  clearTimeout(timer);
}

/** Check the library now: it reads every file and changes nothing. Gives the check's job, true for one already under way, or false. @returns {Promise<Job | boolean>} */
export async function checkLibrary() {
  const library = current();
  if (!library) return false;
  const result = await api(`/api/libraries/${library.id}/scan`, {});
  clearTimeout(timer);
  if (watching) await poll();
  // One already under way is the check asked for.
  if (isOk(result.status)) return result.data.job ?? true;
  if (result.status === 409) return true;
  failed(result, 'The check didn’t start');
  return false;
}

/** What to say of a check just asked for. @param {Job | boolean} check */
export const checkSaid = (check) => (typeof check === 'object' ? `${startedOf(check)} · it only reads, and changes nothing` : 'A check is under way already · it only reads, and changes nothing');

/** @param {'pause' | 'resume'} action */
export async function changeCheck(action) {
  const active = latestCheck()?.active;
  if (!active) return;
  const result = await api(`/api/jobs/${active.id}/${action}`, {});
  clearTimeout(timer);
  if (watching) await poll();
  // Not where it had been paused or resumed meanwhile, as from another device.
  if (!isOk(result.status) && latestCheck()?.active?.id === active.id && (latestCheck()?.active?.state === 'paused') === (action === 'resume')) failed(result, `It wasn’t ${action === 'pause' ? 'paused' : 'resumed'}`);
}

/** The library's mode and players, as Home and the sidebar say them. */
export function describeLibrary(/** @type {Library} */ library) {
  const from = sourcesOf(library);
  const mode = library.mode === 'move' ? `new music, moved into ${library.copy_to} when applied` : from.length ? `${from[0].mode === 'copy' ? 'copied' : 'moved'} from ${from.map((l) => l.folder).join(' and ')}` : 'cleaned in place';
  const names = library.player_names;
  const players = names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names.at(-1) : names[0];
  return { mode, players };
}

const ADD_FAULTS = /** @type {Record<string, (name: string) => string>} */ ({
  taken: (name) => `That folder is the ${name} library already.`,
  inside: (name) => `That folder is inside the ${name} library. Choose one outside it.`,
  holds: (name) => `That folder holds the ${name} library. Choose one beside it.`,
  readonly: () => 'That folder is mounted read-only, so the library can only build a clean copy.',
  copy_to: () => 'Albums can’t go to that folder. Choose another.',
});

/**
 * What is said of a library just added. @param {string} loading what is being loaded, as "Music added · loading it"
 * @param {'identify' | 'load'} load @param {boolean} identifies whether the service can identify @param {boolean} [sure] whether sure releases are written by themselves
 */
export function addedSaid(loading, load, identifies, sure = false) {
  if (load === 'load') return `${loading}. Nothing is looked up or changed.`;
  if (!identifies) return `${loading}. Its folders can’t be identified yet: MusicBrainz is switched off in Plugins.`;
  return `${loading}, then identifying its folders. ${sure ? 'Sure releases are written once it has.' : 'Nothing is written until you use a release.'}`;
}

/** Why the service refused a library, in words (decision 0040). @param {Record<string, any>} data */
export function addFault(data) {
  return sentence({ status: 400, data }, ADD_FAULTS[data.error]?.(data.library ?? '') ?? 'The library couldn’t be added. Check the folder and try again.');
}
