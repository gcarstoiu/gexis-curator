// SPDX-License-Identifier: GPL-3.0-or-later
// What Library's actions find for several albums, by the run that found it (decision 0081):
// a run still finding (its job), or one whose results wait to be checked and written in the
// sheet that started it, shown as a chip on Library until then.
import { match } from './matching.svelte.js';
import { lib, current } from './library.svelte.js';
import { artists as artistInfo, waitingOf } from './artists.svelte.js';

/**
 * @typedef {{ key: string, job: number | null, action: string, state: 'finding' | 'ready',
 *   done: number, total: number, paused: boolean, proposals: any[], artists: import('./artists.svelte.js').Artist[] }} Run
 */

/** The kinds of job that find something for several albums to check and write. */
const KINDS = ['edit', 'sound', 'lyrics', 'artists'];
const LIVE = ['running', 'queued', 'paused'];

/** Which action a job is, as the service names it (proposals.run_action). @param {any} job */
export function actionOf(job) {
  const p = job?.params ?? {};
  if (job?.kind === 'edit') return p.rename ? 'rename' : p.clean ? 'clean' : p.find_cover ? 'covers' : 'edit';
  return String(job?.kind ?? 'edit');
}

/** Whether a job belongs to this library and is a run (not one album's, not an edit written at once). @param {any} j @param {number} library */
function isRun(j, library) {
  const p = j.params ?? {};
  return KINDS.includes(j.kind) && String(j.library).split(':')[0] === String(library) && !p.now && !p.write && !p.held;
}

/** The library's runs: those finding, then those ready, newest first. @returns {Run[]} */
export function runs() {
  const library = current();
  if (!library) return [];
  /** @type {Run[]} */
  const out = [];
  const finding = new Set();
  for (const j of lib.jobs) {
    if (!LIVE.includes(j.state) || !isRun(j, library.id)) continue;
    finding.add(j.id);
    out.push({ key: `job:${j.id}`, job: j.id, action: actionOf(j), state: 'finding', done: j.units?.done ?? 0, total: j.units?.total ?? 0, paused: j.state === 'paused', proposals: [], artists: [] });
  }
  /** @type {Map<string, Run>} */
  const ready = new Map();
  for (const p of match.proposals) {
    if (p.state !== 'edited' || p.alone || finding.has(p.job)) continue;
    // An album whose finds were discarded, with another action's from before still waiting,
    // is that action's.
    const j = p.job == null ? null : lib.jobs.find((x) => x.id === p.job);
    const own = p.job != null && (!j || !KINDS.includes(j.kind) || actionOf(j) === (p.action ?? 'edit'));
    const key = own ? `job:${p.job}` : `found:${p.action ?? 'edit'}`;
    const run = ready.get(key) ?? { key, job: own ? (p.job ?? null) : null, action: p.action ?? 'edit', state: /** @type {const} */ ('ready'), done: 0, total: 0, paused: false, proposals: [], artists: [] };
    run.proposals.push(p);
    run.done = run.total = run.proposals.length;
    ready.set(key, run);
  }
  out.push(...[...ready.values()].sort((x, y) => (y.job ?? 0) - (x.job ?? 0)));
  // Artist pictures and biographies found, written per artist: one run (decision 0064).
  const found = artistInfo.list.filter((a) => a.state === 'found' && waitingOf(a).length);
  const looking = out.some((r) => r.action === 'artists' && r.state === 'finding');
  if (found.length && !looking) out.push({ key: 'artists', job: null, action: 'artists', state: 'ready', done: found.length, total: found.length, paused: false, proposals: [], artists: found });
  return out;
}

/** The run an album's waiting changes belong to, if any. @param {string} folder */
export function runOf(folder) {
  return runs().find((r) => r.proposals.some((p) => p.folder === folder)) ?? null;
}
