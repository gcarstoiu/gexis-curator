// SPDX-License-Identifier: GPL-3.0-or-later
// Library's actions under way, and those that ended and haven't been looked at (decision
// 0107): each finds something for an album and writes it before the next, so that a run is
// going or done, and never waits for a second go-ahead.
import { lib, current } from './library.svelte.js';

/**
 * @typedef {{ key: string, job: number, action: string, state: 'going' | 'done', done: number, total: number,
 *   paused: boolean, written: number, without: number, failed: number, hurt?: number, refresh: boolean,
 *   part?: number, songs?: number, did?: string }} Run
 */

const LIVE = ['running', 'queued', 'paused'];
const SEEN = 'curator.runs.seen';
// A run that ended longer ago says no more on Library; Jobs has it.
const DAY = 86400000;

let seen = $state(/** @type {number[]} */ (JSON.parse(localStorage.getItem(SEEN) ?? '[]')));
/** A run that ended was looked at: its chip goes. @param {number} job */
export function sawRun(job) {
  if (seen.includes(job)) return;
  seen = [...seen, job].slice(-200);
  localStorage.setItem(SEEN, JSON.stringify(seen));
}

/** Which of Library's actions a job is, or '' for any other. @param {any} job */
export const actionOf = (job) => (job?.kind === 'artists' || job?.kind === 'health' ? job.kind : job?.kind === 'apply' ? String(job.params?.find ?? '') : '');

/** Whether a job is part of a refresh, which has a sheet of its own (refresh.svelte.js). @param {any} j */
export const ofRefresh = (j) => !!j?.params?.refresh;

/** Whether an action runs or waits, other than as part of a refresh. @param {string} action */
export const goesOn = (action) => lib.jobs.some((j) => LIVE.includes(j.state) && actionOf(j) === action && !ofRefresh(j));

/** What a run's albums or artists came to, by the state each unit names. @param {any} j */
function counts(j) {
  const o = j.outcomes ?? {};
  const n = (/** @type {string[]} */ ...states) => states.reduce((sum, s) => sum + (o[s] ?? 0), 0);
  // A health check writes nothing: what is whole, what plays though it is damaged, what
  // doesn't, and what was renamed under it.
  if (j.kind === 'health') return { written: n('plays'), without: n('waiting'), failed: n('broken') + (j.units?.failed ?? 0), hurt: n('hurt') };
  // Mixed folders: what each album asked for came to, not each folder.
  if (j.came) return { written: j.came.albums, without: 0, failed: j.came.not, part: j.came.part, songs: j.came.songs, did: j.params?.copies ? 'copied' : j.params?.moves ? 'moved' : 'written' };
  const written = n('applied', 'written');
  const without = n('nothing', 'no old tags', 'already named', 'kept');
  return { written, without, failed: Math.max(0, (j.units?.done ?? 0) + (j.units?.failed ?? 0) - written - without) };
}

/** @param {any} j @returns {Run} */
export const runOfJob = (j) => ({
  key: `job:${j.id}`,
  job: j.id,
  action: actionOf(j),
  state: LIVE.includes(j.state) ? 'going' : 'done',
  done: (j.units?.done ?? 0) + (j.units?.failed ?? 0),
  total: j.units?.total ?? 0,
  paused: j.state === 'paused',
  refresh: ofRefresh(j),
  ...counts(j),
});

/** The library's runs: those going, then those done and not looked at yet, the newest of each
 * action. One album's own, from its panel, are its sheet's, and a refresh's are its own.
 * @returns {Run[]} */
export function runs() {
  const library = current();
  if (!library) return [];
  const mine = lib.jobs.filter((j) => String(j.library).split(':')[0] === String(library.id) && actionOf(j) && !j.params?.now && !ofRefresh(j));
  const going = mine.filter((j) => LIVE.includes(j.state)).map(runOfJob);
  /** @type {Set<string>} */
  const had = new Set(going.map((r) => r.action));
  const ended = [];
  for (const j of [...mine].sort((a, b) => b.id - a.id)) {
    const action = actionOf(j);
    if (LIVE.includes(j.state) || had.has(action)) continue;
    had.add(action);
    if (!seen.includes(j.id) && j.finished && Date.now() - Date.parse(j.finished) < DAY && (j.units?.done || j.units?.failed)) ended.push(runOfJob(j));
  }
  return [...going, ...ended];
}

/** A run by its key, also one looked at before. @param {string} key @returns {Run | null} */
export function runOfKey(key) {
  const job = lib.jobs.find((j) => `job:${j.id}` === key);
  return job ? runOfJob(job) : null;
}
