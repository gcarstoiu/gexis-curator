// SPDX-License-Identifier: GPL-3.0-or-later
// A folder of loose tracks as rows of Identify (decision 0129): each album among its songs, and
// what is left of them, asked for one by one. The service works the rows out (piles.py); here is
// what they are called, and what is asked of them.
import { api, isOk } from './api.js';
import { failed, say } from './toast.svelte.js';
import { loadFolders } from './folders.svelte.js';
import { loadProposals } from './matching.svelte.js';
import { pokeJobs } from './library.svelte.js';

/** @typedef {import('./loose.svelte.js').Way} Way */
/** A row: album, enough of one is there; ask, the user is asked; home, tracks an album in Library lacks; kept, the folder kept together.
 * @typedef {{ key: string, kind: 'album' | 'ask' | 'home' | 'kept', title?: string, artist?: string, year?: number | null, type?: string | null, has: number, of: number, files: number, twice: number, names: string[], fault?: string | null }} Pile */
/** What a folder's rows say (loose_rows.py).
 * @typedef {{ again?: boolean, piles?: Pile[], loose?: { files: number, ready: number, look: number, names: string[], fault?: string | null } | null, broken?: { key: string, title: string }[], went?: number, already?: number, twice?: number, left?: number, aside?: number, on?: number, taken?: number }} Loose */

/** The rows of a folder a chip of Identify shows. @param {Loose | null | undefined} l @param {string} chip */
export function rowsUnder(l, chip) {
  const piles = l?.piles ?? [];
  return {
    piles: chip === 'todo' ? piles : piles.filter((p) => (chip === 'sure' ? p.kind !== 'ask' : chip === 'pick' && p.kind === 'ask')),
    loose: chip === 'todo' || chip === 'loose' ? (l?.loose ?? null) : null,
  };
}

/** The lists read again, as something of a folder changed. */
export const again = () => Promise.all([loadFolders(), loadProposals()]);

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
  if (left) what = `On the way: ${result.data.job.name.what}. ${left === 1 ? 'One folder' : `${left} folders`} left out: use or take apart the albums there first`;
  say(what, { label: 'Undo', go: () => takeBack(result.data.job.id, what) });
  return true;
}
/** Some of a folder's rows, or of its single songs. @param {number} proposal @param {{ rows?: { key: string, release?: string }[], songs?: string[], way?: Way }} body @param {string} what */
export const writeRows = (proposal, body, what) => write(`/api/proposals/${proposal}/sort`, body, what);
/** Every album that is sure, or every song that was recognised, of a library's folders. @param {number} library @param {'albums' | 'songs'} which @param {string} what */
export const writeAll = (library, which, what) => write(`/api/libraries/${library}/sort`, { what: which }, what);

/** The songs of a folder that were left out, to do again. @param {number} proposal @param {string} name */
export async function listLeft(proposal, name) {
  const result = await api(`/api/proposals/${proposal}/sort?row=files`);
  if (!isOk(result.status)) return failed(result, 'The folder couldn’t be read');
  const files = result.data.files.filter((/** @type {{ kind: string }} */ f) => f.kind === 'left').map((/** @type {{ file: string }} */ f) => f.file);
  if (await tell(proposal, { files, as: null })) say(`${name} is to do again`);
}

/** What the user says of a folder; undone by its opposite (back), or for a row by its files.
 *  @param {number} proposal @param {Record<string, any>} said @param {string} [what] @param {Record<string, any>} [back] */
export async function tell(proposal, said, what = '', back) {
  const result = await api(`/api/proposals/${proposal}/sort/say`, said);
  if (!isOk(result.status)) {
    failed(result, 'That wasn’t kept');
    return false;
  }
  await again();
  if (said.row) back = { files: result.data.files, as: null };
  if (what) say(what, back ? { label: 'Undo', go: () => void tell(proposal, back, 'Undone') } : null);
  return true;
}
