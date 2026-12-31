// SPDX-License-Identifier: GPL-3.0-or-later
// The jobs as the Jobs page's timeline and the header's drop-down show them (rc.10 findings,
// options A and D on the canvas page "rc.10 findings", version 147): what each is called,
// what it is doing or did in one line, and the pause, resume and cancel each offers. Since
// rc.11's findings (option A on the canvas page "rc.11 findings", version 151) they come in
// groups, one for each thing started: a check with its health report, a match with the
// apply of its sure matches, each look at a watched folder with its check, match and apply.
import { lib, current, libraries, pokeJobs } from './library.svelte.js';
import { api, isOk } from './api.js';
import { say, failed } from './toast.svelte.js';
import { nameOf, saidOf } from './jobNames.js';
import { actionOf } from './runs.svelte.js';
import { change } from '../screens/home/home.js';

/** @typedef {import('./library.svelte.js').Job} Job */
/** @typedef {import('./library.svelte.js').Library} Library */
/**
 * @typedef {{ id: number, jobs: Job[], root: Job, end: Job, watched: Library | null,
 *   now: Job | null, state: 'live' | 'waiting' | 'done' }} Group
 */

/** The job whose report the Jobs page opens on, as the drop-down's Report sets it. */
export const jobsView = $state({ focus: /** @type {number | null} */ (null) });

/** The jobs button's panel (JobsPanel.svelte), and the button it opened from: its edges in the window. */
export const jobsMenu = $state({ open: false, place: /** @type {'top' | 'desk'} */ ('desk'), top: 0, right: 0 });

/** Whether a job runs beside a library's others: Library's actions, each on its own (decision
 * 0107), and the models' download. @param {Job} j */
export const isBeside = (j) => j.kind === 'models' || !!actionOf(j);
// A check, a match, an apply and putting back carry on from the next album when resumed;
// they are paused, never cancelled, as the Jobs page always offered.
const PAUSE_ONLY = ['scan', 'match', 'apply', 'undo'];
const UNIT = /** @type {Record<string, [string, string]>} */ ({ artists: ['artist', 'artists'], 'artist-files': ['artist', 'artists'], 'album-artist': ['album', 'albums'], models: ['file', 'files'], 'delete-copies': ['folder', 'folders'] });
// What a running job does to the files, as the Jobs page said it.
const DOING = /** @type {Record<string, string>} */ ({ scan: 'nothing is changed', match: 'nothing is written', apply: 'each album written, and its old tags kept for Undo', undo: 'each file checked, then put back as it was', models: 'from essentia.upf.edu', health: 'every file played whole; nothing is changed', artists: 'each written as soon as something is found', 'delete-copies': 'each folder and the copy kept looked at once more just before it goes' });
const LIVE = ['running', 'paused', 'queued'];

/** @param {number} n @param {string} kind */
const units = (n, kind) => {
  const [one, many] = UNIT[kind] ?? ['album', 'albums'];
  return `${n.toLocaleString('en-GB')} ${n === 1 ? one : many}`;
};

/** A library's name by a job's queue ('3', '3:sound', '3:lyrics'); none for the models. @param {string} key */
export const libraryName = (key) => lib.libraries.find((l) => String(l.id) === String(key).split(':')[0])?.name ?? '';

/** The watched folder a job's queue belongs to, if it is one's. @param {string} key */
export const watchedOf = (key) => lib.libraries.find((l) => String(l.id) === String(key).split(':')[0] && l.watched_for) ?? null;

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

/** How many jobs run and wait, in words. */
export function jobsSaid() {
  const { live, waiting } = jobLists();
  const waits = waiting.length;
  return [live.length ? `${live.length} running` : '', waits ? `${waits} waiting` : ''].filter(Boolean).join(' · ') || 'Nothing runs or waits';
}

/** Whose a job is, by its queue: a watched folder's says which folder; with several libraries, each says its own. @param {string} key */
export function whose(key) {
  const watched = watchedOf(key);
  if (watched) return watched.folder;
  return libraries().length < 2 ? '' : libraryName(key);
}

/** A job's name, as the service gives it; bare, without whose it is, as a group's own jobs are named. @param {Job} j @param {boolean} [bare] */
export function jobName(j, bare = false) {
  const label = nameOf(j);
  const name = bare || j.kind === 'models' ? '' : whose(j.library);
  return name ? `${label} · ${name}` : label;
}

/** @param {Job} j */
export const pct = (j) => (j.units.total ? Math.round((100 * (j.units.done + (j.again ?? 0) * 0.5)) / j.units.total) : 0);

/** @param {number} seconds */
export function left(seconds) {
  if (seconds < 60) return 'less than a minute left';
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'} left`;
  const hours = Math.round(minutes / 60);
  return hours < 36 ? `about ${hours} hours left` : `about ${Math.round(hours / 24)} days left`;
}

/** Each service that asked to be left alone, and until when. @param {Job} j */
export const asksToWait = (j) => (j.services ?? []).flatMap((s) => (s.until ? [`${s.name} asks to wait until ${clock(s.until)}.`] : []));

/** The services a running job waits for now: one that is busy, or that its unit asked something
 *  of and no answer has come (waiting_for, also while the unit runs). @param {Job} j */
export const waitsFor = (j) => [...new Set([...(j.services ?? []).filter((s) => (s.busy && !s.until) || s.waiting).map((s) => s.name), ...(j.waiting_for ?? [])])];

/** A time today as 14:20, another day's with its date. @param {string} iso */
export function clock(iso) {
  const at = new Date(iso);
  const time = at.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  return at.toDateString() === new Date().toDateString() ? time : `${at.toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}, ${time}`;
}

/** What keeps a job from going on, for a sheet that waits for it; nothing where it runs. A sheet
 *  that didn't say it stayed on "Working…" for as long as the disk was away.
 *  @param {{ state: string, away?: string, unanswered?: string, params?: Record<string, any> | null } | null | undefined} j */
export function heldBy(j) {
  if (j?.state === 'paused') return j.params?.why ? `Paused: ${j.params.why}. Resume, in Jobs, tries it again.` : 'Paused. Resume, in Jobs, carries on.';
  if (j?.unanswered && ['queued', 'running'].includes(j.state)) return j.unanswered;
  return j?.away && ['queued', 'running'].includes(j.state) ? `Waits for the music folder: ${j.away} It carries on by itself.` : '';
}

/** What holds the jobs of a library that run or wait, in a sentence, or nothing: a service that
 *  doesn't answer, one asked and not heard from, the music folder away. @param {number | string | null} library @param {string} [group] only the jobs of one refresh */
export function holdOnLibrary(library, group = '') {
  for (const j of lib.jobs) {
    if (!['running', 'queued'].includes(j.state) || String(j.library).split(':')[0] !== String(library) || (group && j.params?.group !== group)) continue;
    const names = waitsFor(j);
    const said = heldBy(j) || (names.length ? `Waiting for ${names.join(' and ')}.` : '');
    if (said) return said;
  }
  return '';
}

/** A job that runs or waits, in one line: how far, and what holds it. @param {Job} j */
export function liveLine(j) {
  const { done, total } = j.units;
  // A check finds the library's folders first (rc.23 findings).
  if (j.kind === 'scan' && j.params?.listing && j.state !== 'queued') return j.state === 'paused' ? 'Paused' : j.found ? `Looking through the folders · ${j.found.toLocaleString('en-GB')} found so far` : 'Looking through the folders';
  const far = `${(done + (j.again ?? 0)).toLocaleString('en-GB')} of ${total.toLocaleString('en-GB')}`;
  // Paused by itself, as the disk is full, say.
  if (j.state === 'paused' && j.params?.why) return `Paused: ${j.params.why}. Resume tries it again.`;
  if (j.state === 'paused') return `Paused at ${far}; it carries on from the next`;
  // Its library's folder isn't there: it goes on by itself once it is.
  if (j.away) return `Waits for the music folder: ${j.away} It carries on by itself.`;
  // A service it needs doesn't answer: it asks again by itself.
  if (j.unanswered) return j.unanswered;
  // Held by its schedule, set in Settings → Sound (decision 0047).
  if (j.waiting !== undefined) return `${far} · ${j.waiting ? `waits until ${j.waiting}, as set in Settings → Sound` : 'paused in Settings → Sound'}`;
  // An Undo waits only for what is under way on its own albums, and says what.
  if (j.state === 'queued' && j.kind === 'undo') return j.params?.waits?.length ? `Waits for ${j.params.waits.join(' and ')} on the same albums` : lib.jobs.some((x) => x.library === j.library && x.id < j.id && LIVE.includes(x.state)) ? 'Waits for the job before it' : 'Starting · it runs beside the other jobs';
  if (j.state === 'queued') return isBeside(j) ? (lib.jobs.some((x) => x.library === j.library && x.id < j.id && LIVE.includes(x.state)) ? 'Waits for the same action before it' : 'Starting · it runs beside the other jobs') : 'Waits for the job before it';
  const parts = [far];
  // Its albums that changed under it, being proposed again from what was kept.
  if (j.again) parts.push(`last ${j.again} being taken up again`);
  if (j.seconds_left != null && done < total) parts.push(left(j.seconds_left));
  parts.push(...asksToWait(j));
  const busy = waitsFor(j);
  if (busy.length) parts.push(`waiting for ${busy.join(' and ')}`);
  return parts.join(' · ');
}

/** What a running job is on now, else what it does to the files. @param {Job} j */
export function nowLine(j) {
  // The sound analysis says how many it does at once, and which (rc.21 findings).
  const pace = j.at === undefined || j.params?.now || actionOf(j) !== 'sound' ? '' : `${j.at} at ${j.at === 1 ? 'a time' : 'once'}, as set in Settings → Sound.`;
  if (j.now?.length) return `${pace ? pace + ' ' : ''}Now: ${j.now.length > 1 ? `${j.now.slice(0, -1).join(', ')} and ${j.now[j.now.length - 1]}` : j.now[0]}`;
  const doing = j.kind === 'match' && j.params?.apply ? 'those with a match are written when it ends' : DOING[j.kind];
  return doing ? doing[0].toUpperCase() + doing.slice(1) : '';
}

/** A finished job in one line, from what its units came to. @param {Job} j */
export function outcome(j) {
  const o = j.outcomes ?? {};
  const failed = j.units.failed ? ` · ${j.units.failed} failed` : '';
  if (j.state === 'cancelled') return `Cancelled after ${j.units.done} of ${units(j.units.total, j.kind)}`;
  // A check after an apply often finds every album already read: the apply reads what it wrote.
  if (j.kind === 'scan') return j.units.done ? `${units(j.units.done, 'scan')} read · nothing changed${failed}` : `Nothing new or changed to read${failed}`;
  if (j.kind === 'match') return `${units(j.units.total, 'match')} · ${change(j)?.meta ?? ''}`;
  if (j.came && j.params?.find === 'sort') {
    // What each album asked for came to, not each folder.
    const said = change(j);
    return said ? `${said.title} · ${said.meta}` : '';
  }
  if (actionOf(j)) return change(j)?.meta ?? '';
  if (j.kind === 'apply') {
    const not = (o['not applied'] ?? 0) + j.units.failed;
    const done = j.params?.place === 'move' ? 'moved' : j.params?.place === 'copy' ? 'copied' : 'written';
    return `${units(o.applied ?? 0, 'apply')} ${done}${not ? ` · ${not} not ${done}` : ''}`;
  }
  if (j.kind === 'undo') {
    const part = o['partly undone'] ?? 0;
    const not = o['not undone'] ?? 0;
    return `${units(o.undone ?? 0, 'undo')} put back${part ? ` · ${part} in part` : ''}${not ? ` · ${not} not put back` : ''}${failed}`;
  }
  if (j.kind === 'report') return `The health report wasn’t written${failed}`;
  if (j.kind === 'models') return `Downloaded${failed}`;
  // Artist look-ups, artist files, new names and old tags: as Home's latest changes say them.
  const said = change(j);
  return said ? `${said.meta}${failed}` : `Finished${failed}`;
}

/** Whether a finished job left something for a person: failures, albums not applied. @param {Job} j */
export const troubled = (j) => j.state === 'cancelled' || j.units.failed > 0 || (j.came ? j.came.part + j.came.not > 0 : false) || (j.kind === 'apply' && (j.outcomes?.['not applied'] ?? 0) + (j.outcomes?.['not edited'] ?? 0) > 0);

/** @param {Job} j */
export const canCancel = (j) => j.state === 'queued' || (j.kind === 'apply' && !!(j.params?.place || j.params?.copies || j.params?.moves)) || !!j.away || !!j.unanswered || !!actionOf(j) || !PAUSE_ONLY.includes(j.kind);

/** The jobs a button was pressed on, until the jobs are read again: pressed twice, the second was refused in red. */
export const pressed = $state({ ids: /** @type {number[]} */ ([]) });

/** Pause, resume or cancel a job; what is in progress always finishes. @param {Job} j @param {'pause' | 'resume' | 'cancel'} action */
export async function act(j, action) {
  if (pressed.ids.includes(j.id)) return;
  pressed.ids = [...pressed.ids, j.id];
  try {
    await ask(j, action);
  } finally {
    pressed.ids = pressed.ids.filter((id) => id !== j.id);
  }
}

/** @param {Job} j @param {'pause' | 'resume' | 'cancel'} action */
async function ask(j, action) {
  const result = await api(`/api/jobs/${j.id}/${action}`, {});
  if (!isOk(result.status)) {
    failed(result, `“${jobName(j)}” wasn’t ${action === 'cancel' ? 'cancelled' : action === 'pause' ? 'paused' : 'resumed'}`);
    await pokeJobs();
    return;
  }
  const album = PAUSE_ONLY.includes(j.kind) && !actionOf(j);
  say(
    action === 'cancel'
      ? `Cancelled: ${saidOf(j)} · what is in progress finishes first`
      : action === 'pause'
        ? `Paused: ${saidOf(j)} · ${album ? 'the current album' : 'what is in progress'} finishes first`
        : `Resumed: ${saidOf(j)}${album ? ' · from the next album' : ''}`,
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

/**
 * The job that started a job's group: the one its params name (a health report's check, a
 * watched folder's match's check), or the match an apply of sure matches follows. A health
 * report queued before rc.12 names none: it follows the check queued just before it.
 * @param {Job} j @param {Map<number, Job>} byId
 */
function starter(j, byId) {
  let at = j;
  for (let hops = 0; hops < 6; hops++) {
    const before = byId.get(at.id - 1);
    const named = at.params?.group ?? (at.kind === 'apply' ? at.params?.after : undefined);
    const up = named ?? (at.kind === 'report' && before?.kind === 'scan' && before.library === at.library ? before.id : undefined);
    const next = up === undefined ? undefined : byId.get(Number(up));
    if (!next) break;
    at = next;
  }
  return at;
}

/** When a job last did something: when it ended, else started, else was queued. @param {Job} j */
const endOf = (j) => Date.parse(j.finished ?? j.started ?? j.created);

/** The jobs in groups, one for each thing started: what runs, what waits, and what finished, newest first. */
export function jobGroups() {
  const byId = new Map(lib.jobs.map((j) => [j.id, j]));
  /** @type {Map<number, Job[]>} */
  const by = new Map();
  // A health report shows in its check's group; on its own, only if it failed (shown()).
  for (const j of lib.jobs) {
    if (j.kind !== 'report' && !shown([j]).length) continue;
    const root = starter(j, byId);
    const list = by.get(root.id);
    if (list) list.push(j);
    else by.set(root.id, [j]);
  }
  /** @type {Group[]} */
  const groups = [];
  for (const [id, jobs] of by) {
    if (!jobs.some((j) => shown([j]).length)) continue;
    jobs.sort((a, b) => a.id - b.id);
    const end = jobs.reduce((a, b) => (endOf(b) >= endOf(a) ? b : a));
    const now = jobs.find((j) => j.state === 'running' || j.state === 'paused') ?? jobs.find((j) => j.state === 'queued') ?? null;
    const state = jobs.every((j) => !isLive(j)) ? 'done' : jobs.every((j) => j.state === 'queued') ? 'waiting' : 'live';
    groups.push({ id, jobs, root: byId.get(id) ?? jobs[0], end, watched: watchedOf(jobs[0].library), now, state });
  }
  // Running and waiting oldest first, as they run; finished newest first.
  const oldest = (/** @type {Group} */ a, /** @type {Group} */ b) => a.id - b.id;
  return {
    live: groups.filter((g) => g.state === 'live').sort(oldest),
    waiting: groups.filter((g) => g.state === 'waiting').sort(oldest),
    done: groups.filter((g) => g.state === 'done').sort((a, b) => endOf(b.end) - endOf(a.end)),
  };
}

/** The job a group is about: its first, or the move or copy that the first worked out (decision 0092). @param {Group} g */
const lead = (g) => (g.root.params?.place ? (g.jobs.find((j) => j.kind === 'apply') ?? g.root) : g.root);

/** What a group is: a watched folder's new music, else what its first job is called. @param {Group} g */
export const groupTitle = (g) => (g.watched ? `New music in ${g.watched.folder}` : jobName(lead(g)));

/** @param {number} n */
const albumsN = (n) => `${n.toLocaleString('en-GB')} ${n === 1 ? 'album' : 'albums'}`;

/**
 * What a match and the apply of its sure matches came to together, with the check before
 * them when a watched folder looked: the figures its group's line and report give.
 * @param {Group} g
 */
export function chain(g) {
  const scan = g.jobs.find((j) => j.kind === 'scan');
  const match = g.jobs.find((j) => j.kind === 'match');
  const apply = g.jobs.find((j) => j.kind === 'apply');
  const mo = match?.outcomes ?? {};
  const ao = apply?.outcomes ?? {};
  const sure = (mo.sure ?? 0) + (mo.picked ?? 0);
  return {
    scan, match, apply,
    came: scan ? scan.units.total : (match?.units.total ?? 0),
    matched: match?.units.total ?? 0,
    written: ao.applied ?? 0,
    // Sure releases no apply followed: they wait in Identify for Use, as the library’s profile says.
    waiting: apply ? 0 : sure,
    review: mo.review ?? 0,
    current: mo['up to date'] ?? 0,
    retry: match?.units.failed ?? 0,
    notApplied: (ao['not applied'] ?? 0) + (apply?.units.failed ?? 0),
    into: g.watched ? (lib.libraries.find((l) => l.id === g.watched?.watched_for)?.name ?? 'the library') : '',
  };
}

/** A group in one line: what runs now, or what it all came to. @param {Group} g */
export function groupLine(g) {
  if (g.jobs.length === 1) return isLive(g.jobs[0]) ? liveLine(g.jobs[0]) : outcome(g.jobs[0]);
  if (g.state !== 'done' && g.now) return `${jobName(g.now, true)} · ${liveLine(g.now)}`;
  const c = chain(g);
  if (c.match) {
    const parts = g.watched ? [`${albumsN(c.came)} came in`, c.written ? `${c.written} moved into ${c.into}` : ''] : [`${albumsN(c.matched)} identified`, c.written ? `${c.written} written` : ''];
    parts.push(
      c.waiting ? `${c.waiting} with a match, waiting for Use` : '',
      c.review ? `${c.review} ${c.review === 1 ? 'waits' : 'wait'} for a release to be picked` : '',
      !g.watched && c.current ? `${c.current} up to date` : '',
      c.retry ? `${c.retry} to try again` : '',
      c.notApplied ? `${c.notApplied} not written` : '',
    );
    return parts.filter(Boolean).join(' · ');
  }
  const report = g.jobs.find((j) => j.kind === 'report');
  // What wrote into a library, and the check that followed by itself (decision 0065).
  if (c.scan && g.root !== c.scan) {
    const checked = report?.state === 'finished' && !report.units.failed && !c.scan.units.failed;
    const which = libraries().length < 2 ? 'library' : libraryName(c.scan.library);
    return `${outcome(lead(g))} · ${checked ? `${which} checked` : `the ${which} check didn’t finish`}`;
  }
  if (c.scan && report) {
    const wrote = report.state === 'finished' && !report.units.failed;
    return `${outcome(c.scan)} · ${wrote ? 'health report written' : 'the health report wasn’t written'}`;
  }
  return outcome(g.end);
}

/** Whether any of a group's jobs left something for a person. @param {Group} g */
export const groupTroubled = (g) => g.jobs.some(troubled);

/** A group's time: since its first job started, waits, or when its last ended. @param {Group} g */
export function groupStamp(g) {
  if (g.state === 'waiting') return 'waits';
  if (g.state === 'live') {
    const at = g.root.started ?? g.now?.started;
    return at ? `since ${new Date(at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}` : stamp(g.now ?? g.root);
  }
  return stamp(g.end);
}

/** Cancel what of a waiting group can be. @param {Group} g */
export async function cancelGroup(g) {
  for (const j of g.jobs) if (j.state === 'queued' && canCancel(j)) await act(j, 'cancel');
}
