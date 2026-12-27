// SPDX-License-Identifier: GPL-3.0-or-later
// Damaged music in Identify (decision 0125): what loading and the health check found of each
// album, how likely it is heard, and what is marked, which isn't copied into the library.
import { api, isOk, tagged } from './api.js';
import { current, lib } from './library.svelte.js';
import { single } from './paced.js';

/**
 * @typedef {{ folder: string, title: string, artist: string, loose: boolean, tracks: number, damaged: number,
 *   worst: number, marked: 'all' | 'tracks' | 'none', names: number, by_hand: boolean }} DamagedAlbum
 * @typedef {{ name: string, format: string, length: number, size: number, grade: number, why: string, marked: boolean,
 *   count?: number, lost?: number, longest?: number, at?: number, places?: [number, number][], of?: number, have?: number }} DamagedFile
 * @typedef {{ rows: DamagedAlbum[], from: number, grades: Record<string, number>, files: number, played: number,
 *   last: string | null, unplayed: number, marked: { albums: number, files: number }, goes: 'copy' | 'move' | null }} Damage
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
/** What is damaged of an album, and marked; null where nothing is. @param {string} folder @returns {DamagedAlbum | null} */
export const damageOf = (folder) => (damage.library === current()?.id ? (by.get(folder) ?? null) : null);
/** Whether an album stays where it is, marked as damaged as a whole. @param {string} folder */
export const isHeld = (folder) => !!data?.goes && damageOf(folder)?.marked === 'all';

/** The health check of a library's music that is under way. @param {number | undefined} library */
export const checking = (library) => lib.jobs.find((j) => j.kind === 'health' && j.library.split(':')[0] === String(library) && !j.params?.now && ['running', 'queued', 'paused'].includes(j.state)) ?? null;

/** @param {number} library @param {number} from */
export const markFrom = (library, from) => api(`/api/libraries/${library}/damage/from`, { from });

/** @param {number} library @param {string[]} folders @param {{ how?: 'all' | 'tracks' | 'none', name?: string, on?: boolean }} how */
export const mark = (library, folders, how) => api(`/api/libraries/${library}/damage/marks`, { folders, ...how });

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
