// SPDX-License-Identifier: GPL-3.0-or-later
// Damaged music in Identify (decisions 0125 and 0127): what loading and the health check found
// of each album, how likely it is heard, and what happens to it. What is set aside, or waits for
// a choice, doesn't go into the library.
import { api, isOk, tagged } from './api.js';
import { current, lib } from './library.svelte.js';
import { single } from './paced.js';

/**
 * waits: nothing chosen yet; copy: it goes as it is; tracks: without its damaged files; release:
 * all of it is set aside. at, aside: where its damaged files, and those that stay, are among its
 * tracks, from 1; numbers: its tracks’ own, where they aren’t 1, 2, 3; went: how many of its
 * files went before it was found damaged.
 * @typedef {'copy' | 'tracks' | 'release'} Choice
 * @typedef {{ folder: string, title: string, artist: string, loose: boolean, tracks: number, damaged: number,
 *   worst: number, how: Choice | 'waits', by_hand: boolean, at: number[], aside: number[], numbers?: number[], went?: number }} DamagedAlbum
 * @typedef {{ name: string, format: string, length: number, size: number, grade: number, why: string, how: 'copy' | 'aside' | null,
 *   stays: boolean, at_track: number, count?: number, lost?: number, longest?: number, at?: number, places?: [number, number][], of?: number, have?: number }} DamagedFile
 * @typedef {{ rows: DamagedAlbum[], levels: Record<string, Choice>, grades: Record<string, number>, albums: Record<string, number>,
 *   files: number, played: number, last: string | null, unplayed: number, goes: 'copy' | 'move' | null }} Damage
 */

/** How likely damage is heard: its words, what it means, and its colour. @type {Record<number, [string, string, string]>} */
export const GRADES = {
  1: ['Hardly audible', 'A few short dropouts, or some in near silence', '#7ed6bc'],
  2: ['Probably audible', 'Longer dropouts, or many of them', '#e0a758'],
  3: ['Clearly audible', 'Seconds missing, or loud noise', '#f2a48f'],
  4: ['Doesn’t play', 'Can’t be opened', '#d98cae'],
};

let data = $state.raw(/** @type {Damage | null} */ (null));
export const damage = $state({
  /** The library the figures are of. @type {number | null} */
  library: null,
  failed: false,
  get data() {
    return data;
  },
});

const ask = tagged();
export const loadDamage = single(async () => {
  const library = current();
  if (!library) return;
  const answer = await ask(`/api/libraries/${library.id}/damage`, damage.library === library.id && data !== null);
  if (current()?.id !== library.id) return;
  if (isOk(answer.status)) data = /** @type {any} */ (answer.data);
  if (answer.same || isOk(answer.status)) damage.library = library.id;
  damage.failed = !answer.same && !isOk(answer.status);
});

// By folder, for the rows and sheets that say it of an album.
const by = $derived(new Map((data?.rows ?? []).map((r) => [r.folder, r])));
/** What is damaged of an album, and what happens to it; null where nothing is. @param {string} folder @returns {DamagedAlbum | null} */
export const damageOf = (folder) => (damage.library === current()?.id ? (by.get(folder) ?? null) : null);
/** Whether an album is held back: set aside, or waiting for a choice. As the service said it with
 *  its row, until the page knows of it itself. @param {{ folder: string, damage?: { how: string | null } | null }} row */
export function heldBack(row) {
  const known = data && damage.library === current()?.id;
  const how = known ? (data?.goes ? by.get(row.folder)?.how : null) : row.damage?.how;
  return how === 'waits' || how === 'release';
}
/** What comes of it: one that goes without a file that can't be opened is one with a track set
 *  aside, whatever was chosen. @param {DamagedAlbum} r @returns {Choice | 'waits'} */
export const outcome = (r) => (r.how === 'copy' && r.aside.length ? 'tracks' : r.how);

/** The health check of a library's music that is under way. @param {number | undefined} library */
export const checking = (library) => lib.jobs.find((j) => j.kind === 'health' && j.library.split(':')[0] === String(library) && !j.params?.now && ['running', 'queued', 'paused'].includes(j.state)) ?? null;

/** What happens to a level of damage. @param {number} library @param {number} level @param {Choice} how */
export const chooseLevel = (library, level, how) => api(`/api/libraries/${library}/damage/levels`, { level, how });

/** What happens to one album, by its level again without how; or to one file of it.
 *  @param {number} library @param {string} folder @param {{ how?: Choice, name?: string, aside?: boolean }} what */
export const chooseFor = (library, folder, what) => api(`/api/libraries/${library}/damage/choices`, { folder, ...what });

/** 2:51, or 1:02:51. @param {number} seconds */
export function clock(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  const [hours, minutes, rest] = [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60), String(whole % 60).padStart(2, '0')];
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

/** How broken a file is, in a line. @param {DamagedFile} f */
export function broken(f) {
  const n = f.count ?? 0;
  const s = (/** @type {number | undefined} */ x) => `${(x ?? 0) < 0.95 ? Math.max(0.1, x ?? 0).toFixed(1) : (x ?? 0).toFixed(1)} s`;
  const inside = n === 1 ? `1 dropout · ${s(f.lost)} lost · at ${clock(f.at ?? 0)}` : n ? `${n.toLocaleString('en-GB')} dropouts · ${s(f.lost)} lost · the longest ${s(f.longest)} · first at ${clock(f.at ?? 0)}` : '';
  const end = f.of ? `Stops early: ${clock(f.have ?? 0)} of ${clock(f.of)} are there` : '';
  return [end, inside].filter(Boolean).join(' · ') || f.why;
}
