// SPDX-License-Identifier: GPL-3.0-or-later
// The jobs as the Jobs page's timeline and the header's drop-down show them (rc.10 findings,
// options A and D on the canvas page "rc.10 findings", version 147): what each is called,
// what it is doing or did in one line, and the pause, resume and cancel each offers.
import { lib, current, pokeJobs } from './library.svelte.js';
import { api } from './api.js';
import { say } from './toast.svelte.js';
import { change } from '../screens/home/home.js';

/** @typedef {import('./library.svelte.js').Job} Job */

/** The job whose report the Jobs page opens on, as the drop-down's Report sets it. */
export const jobsView = $state({ focus: /** @type {number | null} */ (null) });

const NAMES = /** @type {Record<string, string>} */ ({ names: 'New names', clean: 'Old tags', scan: 'Check', report: 'Health report', match: 'Match', pick: 'Look-up', edit: 'Edit', artists: 'Artist look-up', 'artist-files': 'Artist files', apply: 'Apply', undo: 'Undo', sound: 'Sound analysis', models: 'Mood and style models', lyrics: 'Lyrics look-up' });
// The sound analysis, the lyrics look-up and the models' download run beside a library's
// other jobs (Phase 16).
export const BESIDE = ['sound', 'models', 'lyrics'];
// A check, a match, an apply and putting back carry on from the next album when resumed;
// they are paused, never cancelled, as the Jobs page always offered.
const PAUSE_ONLY = ['scan', 'match', 'apply', 'undo'];
const UNIT = /** @type {Record<string, [string, string]>} */ ({ artists: ['artist', 'artists'], 'artist-files': ['artist', 'artists'], models: ['file', 'files'] });
// What a running job does to the files, as the Jobs page said it.
const DOING = /** @type {Record<string, string>} */ ({ scan: 'nothing is changed', match: 'nothing is written', apply: 'each file written to a copy, checked and swapped in', undo: 'each file checked, then put back as it was', sound: 'nothing is written until you apply the preview', models: 'from essentia.upf.edu', lyrics: 'nothing is written until you apply the preview', artists: 'nothing is written until you apply the preview' });
const LIVE = ['running', 'paused', 'queued'];

/** @param {number} n @param {string} kind */
const units = (n, kind) => {
  const [one, many] = UNIT[kind] ?? ['album', 'albums'];
  return `${n.toLocaleString('en-GB')} ${n === 1 ? one : many}`;
};

/** A library's name by a job's queue ('3', '3:sound', '3:lyrics'); none for the models. @param {string} key */
export const libraryName = (key) => lib.libraries.find((l) => String(l.id) === String(key).split(':')[0])?.name ?? '';

/**
 * The jobs a person sees: a check's report job is part of the check, a look-up part of the
 * review, and an edit part of the editor, so they show on their own only if they failed;
 * new names and old tags from Look up show too (decisions 0055, 0056).
 * @param {Job[]} jobs
 */
export const shown = (jobs) => jobs.filter((j) => !['report', 'pick', 'edit'].includes(j.kind) || j.units.failed > 0 || (j.kind === 'edit' && (j.params?.rename || j.params?.clean)));

/** @param {Job} j */
export const isLive = (j) => LIVE.includes(j.state);

/** What runs or waits now, and what finished, newest first. */
export function jobLists() {
  const all = shown(lib.jobs);
  return {
    // Running and paused first, then waiting; oldest first within each, as they run.
    live: all.filter((j) => j.state === 'running' || j.state === 'paused').reverse(),
    waiting: all.filter((j) => j.state === 'queued').reverse(),
    done: all.filter((j) => !isLive(j)),
  };
}

/** @param {Job} j */
export function jobName(j) {
  const kind = j.kind === 'edit' && j.params?.rename ? 'names' : j.kind === 'edit' && j.params?.clean ? 'clean' : j.kind;
  const label = j.kind === 'apply' && j.params?.after ? 'Apply sure matches' : NAMES[kind] ?? j.kind;
  // With several libraries (a watched folder is one), each job says whose it is.
  const name = j.kind === 'models' || lib.libraries.length < 2 ? '' : libraryName(j.library);
  return name ? `${label} · ${name}` : label;
}

/** @param {Job} j */
export const pct = (j) => (j.units.total ? Math.round((100 * j.units.done) / j.units.total) : 0);

/** @param {number} seconds */
function left(seconds) {
  if (seconds < 60) return 'less than a minute left';
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'} left`;
  const hours = Math.round(minutes / 60);
  return hours < 36 ? `about ${hours} hours left` : `about ${Math.round(hours / 24)} days left`;
}

/** A job that runs or waits, in one line: how far, and what holds it. @param {Job} j */
export function liveLine(j) {
  const { done, total } = j.units;
  const far = `${done.toLocaleString('en-GB')} of ${units(total, j.kind)}`;
  if (j.state === 'paused') return `Paused at ${far}; it carries on from the next`;
  // Held by its schedule, set in Settings → Sound (decision 0047).
  if (j.waiting !== undefined) return `${far} · ${j.waiting ? `waits until ${j.waiting}, as set in Settings → Sound` : 'paused in Settings → Sound'}`;
  if (j.state === 'queued') return BESIDE.includes(j.kind) ? 'Starting · it runs beside the other jobs' : 'Waits for the job before it';
  const parts = [far];
  if (j.seconds_left != null && done < total) parts.push(left(j.seconds_left));
  const busy = (j.services ?? []).filter((s) => s.busy).map((s) => s.name);
  if (busy.length) parts.push(`waiting for ${busy.join(' and ')}`);
  return parts.join(' · ');
}

/** What a running job is on now, else what it does to the files. @param {Job} j */
export function nowLine(j) {
  if (j.now?.length) return `Now: ${j.now.join(', ')}`;
  const doing = DOING[j.kind];
  return doing ? doing[0].toUpperCase() + doing.slice(1) : '';
}

/** A finished job in one line, from what its units came to. @param {Job} j */
export function outcome(j) {
  const o = j.outcomes ?? {};
  const failed = j.units.failed ? ` · ${j.units.failed} failed` : '';
  if (j.state === 'cancelled') return `Cancelled after ${j.units.done} of ${units(j.units.total, j.kind)}`;
  if (j.kind === 'scan') return `${units(j.units.done, 'scan')} read · nothing changed${failed}`;
  if (j.kind === 'match') return `${units(j.units.total, 'match')} · ${change(j)?.meta ?? ''}`;
  if (j.kind === 'apply') {
    const not = (o['not applied'] ?? 0) + j.units.failed;
    return `${units(o.applied ?? 0, 'apply')} written${not ? ` · ${not} not applied` : ''}`;
  }
  if (j.kind === 'undo') {
    const part = o['partly undone'] ?? 0;
    return `${units(o.undone ?? 0, 'undo')} put back${part ? ` · ${part} in part` : ''}${failed}`;
  }
  if (j.kind === 'sound' || j.kind === 'lyrics') {
    const what = j.kind === 'sound' ? 'tempo, key or moods' : 'lyrics';
    const parts = [`${units(j.units.done, j.kind)} ${j.kind === 'sound' ? 'analysed' : 'looked up'}`];
    if (o.proposed) parts.push(`${o.proposed} with ${what} waiting in the preview`);
    if (o.nothing) parts.push(`${o.nothing} with nothing to add`);
    return parts.join(' · ') + failed;
  }
  if (j.kind === 'report') return `The health report wasn’t written${failed}`;
  if (j.kind === 'models') return `Downloaded${failed}`;
  // Artist look-ups, artist files, new names and old tags: as Home's latest changes say them.
  const said = change(j);
  return said ? `${said.meta}${failed}` : `Finished${failed}`;
}

/** Whether a finished job left something for a person: failures, albums not applied. @param {Job} j */
export const troubled = (j) => j.state === 'cancelled' || j.units.failed > 0 || (j.kind === 'apply' && (j.outcomes?.['not applied'] ?? 0) > 0);

/** @param {Job} j */
export const canCancel = (j) => j.state === 'queued' || !PAUSE_ONLY.includes(j.kind);

/** Pause, resume or cancel a job; what is in progress always finishes. @param {Job} j @param {'pause' | 'resume' | 'cancel'} action */
export async function act(j, action) {
  const { status } = await api(`/api/jobs/${j.id}/${action}`, {});
  if (status !== 200) return;
  const album = PAUSE_ONLY.includes(j.kind);
  say(
    action === 'cancel'
      ? 'Cancelled · what is in progress finishes first'
      : action === 'pause'
        ? album ? 'Paused · the current album finishes first' : 'Paused · what is in progress finishes first'
        : album ? 'Resumed from the next album' : 'Resumed',
  );
  await pokeJobs();
}

/** When a job ran or finished, by day: today, yesterday or earlier. @param {Job} j */
export function day(j) {
  const at = new Date(j.finished ?? j.started ?? j.created);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const diff = Math.round((today.getTime() - new Date(at.getFullYear(), at.getMonth(), at.getDate()).getTime()) / 86400000);
  return diff <= 0 ? 'today' : diff === 1 ? 'yesterday' : 'earlier';
}

/** A job's time as its row shows it. @param {Job} j */
export function stamp(j) {
  const time = (/** @type {string | null} */ iso) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '');
  if (j.state === 'running') return `since ${time(j.started)}`;
  if (j.state === 'paused') return 'paused';
  if (j.state === 'queued') return 'waits';
  const at = j.finished ?? j.started ?? j.created;
  return day(j) === 'earlier' ? new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) : time(at);
}

/** The watched folder's line, as Home says it. */
export function watchLine() {
  const w = current()?.watch;
  if (!w?.folder) return null;
  return { folder: w.folder, every: w.every === 60 ? 'every hour' : w.every === 1 ? 'every minute' : `every ${w.every} minutes` };
}
