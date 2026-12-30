// SPDX-License-Identifier: GPL-3.0-or-later
// A mixed folder of Identify (decisions 0129 and 0130): the groups its files make, what the user
// changes of them, and writing them one by one. The service works the groups out (piles.py) and
// keeps what is said of them; nothing is written until a group is copied.
import { api, isOk } from './api.js';
import { failed, say } from './toast.svelte.js';
import { folders, loadFolders } from './folders.svelte.js';
import { loadProposals, region } from './matching.svelte.js';
import { pokeJobs } from './library.svelte.js';

/** @typedef {import('./loose.svelte.js').Way} Way */
/** A group in a folder's list: album, enough of one is there; ask, only a little of it, or a
 *  compilation; own, songs that go each to its own album; home, tracks an album in Library
 *  lacks; kept, the folder kept together. whole: every track is there, and nothing is left over.
 * @typedef {{ key: string, kind: 'album' | 'ask' | 'own' | 'home' | 'kept', title?: string, artist?: string, year?: number | null, type?: string | null, has: number, of: number, files: number, twice: number, whole: boolean, mark?: number, fault?: string | null }} Pile */
/** What is kept of a folder (loose_rows.py).
 * @typedef {{ again?: boolean, piles?: Pile[], loose?: { files: number, ready: number, look: number, fault?: string | null } | null, went?: number, already?: number, twice?: number, left?: number, aside?: number, on?: number, taken?: number }} Loose */
/** A single song: where it goes, if anywhere of its own (to), and the albums it is on.
 * @typedef {{ file: string, title: string | null, artist: string | null, album?: string | null, found?: boolean, asis?: boolean, to?: 'stay' | [Way, string] | null, albums?: { album: string, title: string, year: number | null }[], stray?: boolean, score?: number | null }} Song */
/** mark: the songs as they are shown, for what is asked of them.
 * @typedef {{ way: Way, mark: number, name: string, songs: Song[], look: Song[] }} Singles */
/** @typedef {{ album: string, title: string, artist: string, year: number | null, type: string | null, has: number }} Card */
/** @typedef {{ release: string, date: string, country: string, media: string, says: string }} Release */
/** @typedef {{ id: string, on: boolean[], rest: number, says: string, media: string, only: string, date: string, far: boolean, releases: Release[] }} Version */
/** near: where the folder has a missing track, under another group.
 * @typedef {{ disc: number, track: number, title: string, artist: string, file: string | null, twice: string[], near?: { file: string, under: string } | null }} Track */
/** A group opened. chosen: the album its files are taken to be from, or own or home; home: of
 *  tracks an album in Library lacks, what that one is called.
 * @typedef {{ key: string, kind: Pile['kind'], mark: number, files: number, title?: string, artist?: string, year?: number | null, cards: Card[], home?: string | null, own: { songs: number, albums: number } | null, chosen: string, release: string, version: string, versions: Version[], tracks: Track[], rest: string[], second: number, folder?: string, songs?: Song[], look?: Song[] }} Group */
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

/** Take back what a job wrote, once it has: a press on Undo can come before that.
 *  @param {number} job @param {string} what */
async function takeBack(job, what) {
  for (let tries = 0; tries < 600; tries += 1) {
    const result = await api(`/api/jobs/${job}/undo`, {});
    if (isOk(result.status)) {
      say(`${what}: put back`);
      await Promise.all([again(), pokeJobs()]);
      return;
    }
    if (result.data?.error !== 'running') return failed(result, `${what}: nothing was put back`);
    if (!tries) say(`${what}: put back once it is written`);
    await new Promise((go) => setTimeout(go, 700));
  }
  say(`${what}: still being written. Undo it in Jobs once it is done`);
}

/** Have some of it written. @param {string} at @param {Record<string, any>} body @param {string} what what is said of it; of every folder, what the job took on is */
async function write(at, body, what) {
  const result = await api(at, body);
  if (!isOk(result.status)) {
    failed(result, 'Nothing was written');
    await again();
    return false;
  }
  await Promise.all([again(), pokeJobs()]);
  // Where not every folder's could go, what does is the job's to say.
  const left = result.data.left;
  if (left) what = `On the way: ${result.data.job.name.what}. ${left === 1 ? 'One folder' : `${left} folders`} left out: use the albums there first`;
  say(what, { label: 'Undo', go: () => takeBack(result.data.job.id, what) });
  return true;
}
/** Some of a folder's groups, each as it was seen (mark), or of its single songs. @param {number} proposal @param {{ rows?: { key: string, mark?: number }[], songs?: string[], way?: Way, mark?: number }} body @param {string} what */
export const writeGroups = (proposal, body, what) => write(`/api/proposals/${proposal}/sort`, body, what);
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
