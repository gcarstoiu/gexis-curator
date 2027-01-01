// SPDX-License-Identifier: GPL-3.0-or-later
// A mixed folder of Identify (decisions 0129 and 0130): the groups its files make, what the user
// changes of them, and writing them one by one. The service works the groups out (piles.py) and
// keeps what is said of them; nothing is written until a group is copied.
import { api, isOk } from './api.js';
import { fail, failed, say } from './toast.svelte.js';
import { folders, loadFolders } from './folders.svelte.js';
import { loadProposals, region } from './matching.svelte.js';
import { lib, pokeJobs } from './library.svelte.js';
import { asksToWait, heldBy, waitsFor } from './jobs.svelte.js';
import { undoKey } from './mixedUndo.js';
import { laterLines, leftLines } from './applying.svelte.js';

/** @typedef {import('./loose.svelte.js').Way} Way */
/** A group in a folder's list: album, enough of one is there; ask, only a little of it, or a
 *  compilation; own, songs that go each to its own album; home, tracks an album in Library
 *  lacks; kept, the folder kept together. whole: every track is there, and nothing is left over.
 * @typedef {{ key: string, kind: 'album' | 'ask' | 'own' | 'home' | 'kept', title?: string, artist?: string, year?: number | null, type?: string | null, has: number, of: number, files: number, twice: number, whole: boolean, mark?: number, fault?: string | null }} Pile */
/** What is kept of a folder (loose_rows.py).
 * @typedef {{ again?: boolean, broken?: string, piles?: Pile[], loose?: { files: number, ready: number, look: number, fault?: string | null } | null, went?: number, going?: Going[], came?: Came[], already?: number, twice?: number, left?: number, aside?: number, on?: number, taken?: number }} Loose */
/** A group a job is to write: kind songs is the single songs, with no title.
 * @typedef {{ job: number, key: string, kind: string, title: string | null, artist: string | null, files: number }} Going */
/** What became of a group a job was to write: why is said where not all of it went.
 * @typedef {{ job: number, key: string, kind: string, title: string | null, artist: string | null, asked: number, went: number, to: string | null, why: string | null }} Came */
/** A single song: where it goes, if anywhere of its own (to), and the albums it is on.
 * @typedef {{ file: string, title: string | null, artist: string | null, album?: string | null, found?: boolean, asis?: boolean, twice?: string[], to?: 'stay' | [Way, string] | null, albums?: { album: string, title: string, year: number | null }[], stray?: boolean, score?: number | null, against?: { sound: string, tags: string } | null }} Song */
/** mark: the songs as they are shown, for what is asked of them.
 * @typedef {{ way: Way, mark: number, name: string, songs: Song[], look: Song[] }} Singles */
/** @typedef {{ album: string, title: string, artist: string, year: number | null, type: string | null, has: number }} Card */
/** @typedef {{ release: string, date: string, country: string, media: string, says: string }} Release */
/** @typedef {{ id: string, on: boolean[], rest: number, says: string, media: string, only: string, date: string, far: boolean, releases: Release[] }} Version */
/** near: where the folder has a missing track, under another group.
 * @typedef {{ disc: number, track: number, title: string, artist: string, file: string | null, twice: string[], near?: { file: string, under: string } | null, named?: boolean }} Track */
/** A group opened. looking: the versions of its album are still being asked for; names: where none
 *  is known, its files. chosen: the album its files are taken to be from, or own or home; home: of
 *  tracks an album in Library lacks, what that one is called.
 * @typedef {{ key: string, kind: Pile['kind'], mark: number, files: number, title?: string, artist?: string, year?: number | null, cards: Card[], home?: string | null, own: { songs: number, albums: number } | null, chosen: string, release: string, version: string, versions: Version[], tracks: Track[], rest: string[], second: number, looking?: boolean, names?: string[], folder?: string, songs?: Song[], look?: Song[] }} Group */
/** A file that could be on a track. @typedef {{ file: string, on: number | null, under: string, second: boolean }} Could */

/** The single songs, among a folder's groups. */
export const SONGS = 'loose';

/** @param {number} n @param {string} one @param {string} [many] */
export const count = (n, one, many) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : (many ?? one + 's')}`;

/** How many files of a folder are still to do. @param {Loose | null | undefined} l */
export const toGo = (l) => (l?.piles ?? []).reduce((sum, p) => sum + p.files, 0) + (l?.loose?.files ?? 0);

/** What a folder holds, in a few words, for its row. @param {Loose | null | undefined} l */
export function holds(l) {
  const piles = l?.piles ?? [];
  if (piles[0]?.kind === 'kept') return 'Kept together, as one collection';
  const whole = piles.filter((p) => p.whole).length;
  const part = piles.length - whole;
  const songs = l?.loose?.files ?? 0;
  const parts = [whole ? count(whole, 'complete album') : '', part ? `${part.toLocaleString('en-GB')} ${whole ? 'more ' : ''}${part === 1 ? 'album' : 'albums'}` : '', songs ? count(songs, 'single song') : ''].filter(Boolean);
  return parts.join(' · ');
}

/** A release, in a line. @param {Release} r */
export const releaseSays = (r) => [r.says ? r.says.charAt(0).toUpperCase() + r.says.slice(1) : '', region(r.country), r.date === '9999' ? '' : r.date.slice(0, 4), r.media].filter(Boolean).join(' · ') || 'A release of an unknown date';

/** The lists read again, as something of a folder changed. */
export const again = () => Promise.all([loadFolders(), loadProposals()]);

/** What a folder's row says now, without reading every folder for it. @param {number} proposal @param {Loose} loose */
export function told(proposal, loose) {
  folders.rows = folders.rows.map((r) => (r.proposal === proposal ? { ...r, loose } : r));
}

/** What holds a job that writes a mixed folder's groups, in a few words, for the lines of what is
 *  on its way: it is paused (with why), waits for the music folder, or for a service that does not
 *  answer. '' where it simply goes on or waits its turn. @param {import('./library.svelte.js').Job | undefined} j */
export function holdOf(j) {
  if (!j) return '';
  if (j.state === 'paused') return `Paused${j.params?.why ? `: ${j.params.why}` : ''}`;
  const held = heldBy(j);
  if (held) return held;
  if (j.state !== 'running') return '';
  const slow = waitsFor(j);
  return [...asksToWait(j), ...(slow.length ? [`Waiting for ${slow.join(' and ')}`] : [])].join(' ');
}

/** The Undos under way, as `job/folder/album`: one press makes one job, however often it is pressed. */
export const undoing = $state({ list: /** @type {string[]} */ ([]) });

/** Wait for an Undo job to end. null: it did not end in good time. @param {number} job */
async function endOf(job) {
  for (let tries = 0; tries < 900; tries += 1) {
    const result = await api(`/api/jobs/${job}/units`);
    if (isOk(result.status) && result.data.units.length && result.data.units.every((/** @type {{ state: string }} */ u) => u.state !== 'pending')) return result.data.units;
    if (lib.jobs.find((j) => j.id === job)?.state === 'cancelled') return result.data?.units ?? [];
    await new Promise((go) => setTimeout(go, tries < 5 ? 300 : 700));
  }
  return null;
}

/** The Undo the service begins for a job once that is written; 0 where there is nothing to undo, as
 *  it ended before it wrote anything. @param {number} job */
async function undoOf(job) {
  for (let ended = 0; ended < 8; ) {
    const undo = lib.jobs.find((j) => j.kind === 'undo' && j.params?.of === job);
    if (undo) return undo.id;
    const its = lib.jobs.find((j) => j.id === job);
    ended = its && ['queued', 'running', 'paused'].includes(its.state) ? 0 : ended + 1;
    await new Promise((go) => setTimeout(go, 700));
  }
  return 0;
}

/** Take back what a job wrote, once it has: a press on Undo can come before that. It says so at
 *  the press, and again when the Undo job has ended: that it is back, or why it isn't. Pressed
 *  again meanwhile, it is the same Undo and makes no other job.
 *  @param {number} job @param {string} what what is put back, as the messages name it
 *  @param {{ folder: string, album?: { library: number, folder: string } }} [scope] only what the job wrote from this folder, or of that one album; none: all of the job
 *  @param {boolean} [many] what is put back is several albums */
export async function takeBack(job, what, scope, many = false) {
  const key = undoKey(job, scope);
  if (undoing.list.includes(key)) return;
  undoing.list = [...undoing.list, key];
  try {
    say(`${what}: being put back`);
    const result = await api(`/api/jobs/${job}/undo`, scope ?? {});
    if (!isOk(result.status)) return void failed(result, `${what}: nothing was put back`);
    // Still being written: the service keeps the Undo, and begins it once that is done.
    const kept = !!result.data.job.undoing;
    if (kept) say(`${what}: put back once it is written`);
    void pokeJobs();
    const started = kept ? await undoOf(job) : result.data.job.id;
    if (!started) {
      await Promise.all([again(), pokeJobs()]);
      return void say(`${what} ${many ? 'stay' : 'stays'} in this folder: nothing had been written`);
    }
    const later = result.data.later ?? 0;
    const units = await endOf(started);
    await Promise.all([again(), pokeJobs()]);
    if (!units) return void say(`${what}: still being put back. Jobs shows how far it is`);
    // Cancelled before its turn: what was waiting wasn't put back.
    if (units.some((/** @type {{ state: string }} */ u) => ['pending', 'running'].includes(u.state))) return void fail([{ head: `${what}:`, text: 'nothing was put back: the Undo was cancelled before its turn.' }]);
    // Files changed since they were written stay as they are; an album still being written to is not put back.
    const lines = [...leftLines(units, what), ...(later ? laterLines(later, result.data.stays) : [])];
    if (lines.length) fail(lines);
    else say(`${what} ${many ? 'are' : 'is'} back in this folder`);
  } finally {
    undoing.list = undoing.list.filter((k) => k !== key);
  }
}

/** The groups that were pressed on and are on their way out of their lists, as `proposal/key`,
 *  until the service answers: they are no longer listed, and what is left of the folder does not
 *  count them. */
export const leaving = $state({ list: /** @type {string[]} */ ([]) });

/** The keys of a folder's groups that are leaving. @param {number} proposal */
export const leavingOf = (proposal) => leaving.list.filter((k) => k.startsWith(`${proposal}/`)).map((k) => k.slice(`${proposal}/`.length));

/** What is left of a folder's groups, without those that are leaving. @param {number} proposal @param {Loose | null | undefined} l @returns {Loose} */
export function remaining(proposal, l) {
  const out = new Set(leavingOf(proposal));
  if (!out.size) return l ?? {};
  return { ...l, piles: (l?.piles ?? []).filter((p) => !out.has(p.key)), loose: out.has(SONGS) ? null : l?.loose };
}

/** How many files of a folder are on their way out of the lists. @param {number} proposal @param {Loose | null | undefined} l */
export function starting(proposal, l) {
  const out = new Set(leavingOf(proposal));
  return (l?.piles ?? []).filter((p) => out.has(p.key)).reduce((sum, p) => sum + p.files, 0) + (out.has(SONGS) ? (l?.loose?.files ?? 0) : 0);
}

/** Have some of it written. The groups in `out` leave their lists at the press, and are back if
 *  it is refused.
 *  @param {string} at @param {Record<string, any>} body @param {string} what what is said of it; of every folder, what the job took on is
 *  @param {{ proposal: number, keys: string[], folder: string, name: string }} [out] name: what its Undo calls what was written */
async function write(at, body, what, out) {
  const mine = out ? out.keys.map((k) => `${out.proposal}/${k}`) : [];
  leaving.list = [...leaving.list, ...mine];
  const result = await api(at, body);
  // The answer says what the folder is now; the lists are read in the background.
  if (isOk(result.status) && out && result.data.loose !== undefined) told(out.proposal, result.data.loose);
  leaving.list = leaving.list.filter((k) => !mine.includes(k));
  if (!isOk(result.status)) {
    failed(result, 'Nothing was written');
    void again();
    return false;
  }
  void pokeJobs();
  void again();
  // Where not every folder's could go, what does is the job's to say.
  const left = result.data.left;
  if (!out) what = `On the way: ${result.data.job.name.what}`;
  // Albums that go from another folder as well: they were counted on the button, and stay.
  const same = result.data.same;
  if (same && !out) {
    const rows = result.data.job.params?.rows;
    if (rows) what = `${rows.toLocaleString('en-GB')} ${rows === 1 ? 'album' : 'albums'} on their way`;
    what += `. ${same === 1 ? 'One more is the same album in another folder, and stays' : `${same.toLocaleString('en-GB')} more are the same albums in other folders, and stay`}`;
  }
  const gone = `${left === 1 ? 'One folder' : `${left} folders`} left out: use the albums there first`;
  if (left) what = same && !out ? `${what}. ${gone}` : `On the way: ${result.data.job.name.what}. ${gone}`;
  const [job, scope] = [result.data.job.id, out ? { folder: out.folder } : undefined];
  const name = out?.name ?? result.data.job.name.what;
  say(what, { label: 'Undo', go: () => takeBack(job, name, scope, !out || out.keys.length > 1) });
  return true;
}
/** Some of a folder's groups, each as it was seen (mark), or of its single songs; its Undo takes back what went from that folder alone. @param {number} proposal @param {string} folder @param {{ rows?: { key: string, mark?: number }[], songs?: string[], way?: Way, mark?: number }} body @param {string} what @param {string} name what its Undo says it puts back */
export const writeGroups = (proposal, folder, body, what, name) => write(`/api/proposals/${proposal}/sort`, body, what, { proposal, folder, name, keys: body.rows ? body.rows.map((r) => r.key) : [SONGS] });
/** Every complete album, or every song that was recognised, of a library's folders. @param {number} library @param {'albums' | 'songs'} which @param {string} what */
export const writeAll = (library, which, what) => write(`/api/libraries/${library}/sort`, { what: which }, what);

/** The songs of a folder that were left out, to do again. @param {number} proposal @param {string} name */
export async function listLeft(proposal, name) {
  const result = await api(`/api/proposals/${proposal}/sort?row=files`);
  if (!isOk(result.status)) return failed(result, 'The folder couldn’t be read');
  const files = result.data.files.filter((/** @type {{ kind: string }} */ f) => f.kind === 'left').map((/** @type {{ file: string }} */ f) => f.file);
  if (await tell(proposal, { files, as: null })) say(`${name} is to do again`);
}

/** Something of a group changed: what its files are from, the release of it, or the file on a
 *  track. The group as it is then, or none where nothing of it is to do that way; null where that
 *  wasn't kept, and why was said.
 *  @param {number} proposal @param {Record<string, any>} change @returns {Promise<{ row: Group | null } | null>} */
export async function choose(proposal, change) {
  const result = await api(`/api/proposals/${proposal}/sort/choose`, change);
  if (!isOk(result.status)) {
    failed(result, 'That wasn’t changed');
    return null;
  }
  told(proposal, result.data.loose);
  return { row: result.data.row };
}

/** What the user says of a folder. back: what takes it back, offered as Undo; of a group's files,
 *  that is worked out here.
 *  @param {number} proposal @param {Record<string, any>} said @param {string} [what] @param {Record<string, any>} [back] */
export async function tell(proposal, said, what = '', back) {
  const result = await api(`/api/proposals/${proposal}/sort/say`, said);
  if (!isOk(result.status)) {
    failed(result, 'That wasn’t kept');
    return false;
  }
  // One that was done with is listed again.
  if (folders.rows.some((r) => r.proposal === proposal && ['review', 'applying'].includes(r.state))) told(proposal, result.data.loose);
  else await again();
  if (said.row) back = { files: result.data.files, as: null };
  if (what) say(what, back ? { label: 'Undo', go: () => void tell(proposal, back, 'Undone') } : null);
  return true;
}
