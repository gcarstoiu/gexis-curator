// SPDX-License-Identifier: GPL-3.0-or-later
// Library's actions (decision 0079), as the design canvas draws them (IdentLibAC.dc.html):
// each one's icon and colour, its name, and which albums could use it. One album's actions
// show what they find and write it at once; several albums' are checked and written in their sheet (0081).
import { pathFor, TEMPLATE } from './names.js';
import { creditedNames } from './artists.svelte.js';
import { waitsOn } from './jobNames.js';

/** @type {Record<string, string>} */
export const PATHS = {
  check: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L20 20"/><path d="M7.8 10.6l2 2 3.6-3.8"/>',
  identify: '<path d="M6.5 17.5c1-1.6 1.5-3.4 1.5-5.5a4 4 0 0 1 8 0c0 2.6-.5 5-1.6 7"/><path d="M12 12c0 3-.8 5.7-2.3 8"/><path d="M4.5 14c.3-.7.5-1.4.5-2a7 7 0 0 1 12.6-4.2"/><path d="M19 11.2c.1.3.1.5.1.8 0 1.7-.2 3.3-.6 4.8"/>',
  rename: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M10.5 16l5-5 2 2-5 5h-2z"/>',
  covers: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><circle cx="9" cy="9" r="1.8"/><path d="M20.5 15l-4.5-4.5L6 20.5"/>',
  artists: '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20c1.2-3.6 4.2-5.5 7.5-5.5s6.3 1.9 7.5 5.5"/>',
  lyrics: '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v2.5"/>',
  sound: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3"/>',
  clean: '<path d="M12 3.5l1.7 4.8 4.8 1.7-4.8 1.7L12 16.5l-1.7-4.8-4.8-1.7 4.8-1.7z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
  move: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M8 13.2h7.5M12.7 10.4l2.8 2.8-2.8 2.8"/>',
  apply: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
  dupes: '<rect x="8" y="8" width="12.5" height="12.5" rx="2.5"/><path d="M16 8V5.5a2 2 0 0 0-2-2H5.5a2 2 0 0 0-2 2V14a2 2 0 0 0 2 2H8"/>',
};
/** @type {Record<string, string>} */
export const COLOR = { check: '#8fc4d8', identify: '#7ed6bc', rename: '#c8a2d8', covers: '#f2a48f', artists: '#e8a0b4', lyrics: '#9fb4e8', sound: '#8fd9a8', clean: '#e0a758', move: '#8fc4d8', apply: '#7ed6bc', dupes: '#a9d4e8' };

/** id, name, what an album that could use it lacks. */
export const ACTIONS = /** @type {const} */ ([
  ['rename', 'Rename', 'named differently'],
  ['covers', 'Covers', 'without a cover'],
  ['clean', 'Clean up', 'with old tags'],
  ['sound', 'Sound', 'not analysed'],
  ['lyrics', 'Lyrics', 'without lyrics'],
  ['artists', 'Artist pictures', 'whose artist has no picture'],
]);

/** An action's icon, in its colour. @param {string} id */
export const icon = (id) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="${COLOR[id]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PATHS[id]}</svg>`;

/** The folder an album's names would give it, by the library's pattern. @param {import('./albums.svelte.js').Album} a @param {string | null | undefined} template */
export function namedFolder(a, template) {
  // An album credited to several artists is filed under the first, as Rename files it
  // (matching.path_for, decision 0062).
  const credited = a.albumartists ?? [];
  const fields = { albumartist: credited.length > 1 ? credited[0] : a.albumartist || a.artist, artist: a.artist, album: a.title, year: a.year ?? '', original_year: a.year ?? '', genre: a.genre, track: '1', title: 'x', disc: '1' };
  const path = pathFor(template || TEMPLATE, fields, '.flac');
  return path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
}

/**
 * Whether an album could use an action: named differently from the library's pattern (its
 * folder, as the album list knows it), without a cover, with old tags, not analysed, with
 * tracks not looked up for lyrics, an artist it is credited to without a picture: each of
 * them, when several (decision 0080), as the credit as a whole is no one artist (rc.20 findings).
 * @param {import('./albums.svelte.js').Album} a @param {string} id
 * @param {{ template?: string | null, lyricsOn: boolean, picture: (name: string) => string }} ctx
 */
export function couldUse(a, id, ctx) {
  // Its disc folders, its tracks in other folders and a second album in its folder too.
  // Loose tracks kept together keep their folder and their names (decision 0097).
  // They have no cover of their own to look for either.
  if ((id === 'rename' || id === 'covers') && a.loose) return false;
  if (id === 'rename') return namedFolder(a, ctx.template) !== a.folder || (a.discs ?? 0) > 1 || (a.strays ?? 0) > 0 || (a.split ?? 0) > 0;
  if (id === 'covers') return !a.cover_file && !a.embedded;
  if (id === 'clean') return !!a.old_read && (a.old ?? 0) > 0;
  if (id === 'sound') return a.analysed == null;
  if (id === 'lyrics') return ctx.lyricsOn && (!a.looked || (a.words?.notlooked ?? 0) > 0);
  if (id === 'artists' && a.loose && a.artist === 'Various Artists') return false;
  if (id === 'artists') return unpictured(a, ctx).length > 0;
  return false;
}

// An album in these states waits to be written, or is being worked out or written now.
const HELD = ['edited', 'editing', 'applying'];
// The actions that keep the albums they leave out, and take them up by themselves (asked.py).
export const KEEPS = ['sound', 'lyrics'];

/** How many of these albums wait, by the action whose finds they wait for. @param {import('./albums.svelte.js').Album[]} albums @returns {Record<string, number>} */
export function waitsOf(albums) {
  /** @type {Record<string, number>} */
  const out = {};
  for (const a of albums) out[a.waits ?? 'edit'] = (out[a.waits ?? 'edit'] ?? 0) + 1;
  return out;
}

/** Whether an album waits to be written with what an action found. @param {import('./albums.svelte.js').Album} a */
export const isHeld = (a) => HELD.includes(a.state ?? '');

/**
 * What one of Library's actions could do for these albums, as its tile says it (decision
 * 0079): the albums that need it, apart from those whose finds wait to be written (0081),
 * which it says too (more) rather than leaving them out in silence (rc.21 findings);
 * artists counted one by one (rc.20 findings); a run finding, or waiting to be written,
 * said in place of the count. Home's To do says the same (decision 0083). takes: the albums
 * its sheet opens with.
 * @param {string} id @param {import('./albums.svelte.js').Album[]} albums
 * @param {{ template?: string | null, lyricsOn: boolean, picture: (name: string) => string }} ctx
 * @param {import('./runs.svelte.js').Run[]} all
 */
export function standing(id, albums, ctx, all) {
  const run = all.find((r) => r.action === id && r.state === 'finding') ?? all.find((r) => r.action === id) ?? null;
  const could = albums.filter((a) => couldUse(a, id, ctx));
  const need = could.filter((a) => !isHeld(a));
  const keeps = KEEPS.includes(id);
  // While it looks, the albums it has yet to come to aren't left out: only those kept for later.
  const looking = keeps && run?.state === 'finding';
  const wait = could.filter((a) => isHeld(a) && (a.waits ?? 'edit') !== id && (!looking || a.asked?.includes(id)));
  // Asked for already: they follow without another click.
  const asked = wait.filter((a) => a.asked?.includes(id));
  const k = id === 'artists' ? new Set(need.flatMap((a) => unpictured(a, ctx))).size : need.length;
  const silent = id === 'lyrics' && !ctx.lyricsOn;
  const lacks = ACTIONS.find(([x]) => x === id)?.[2] ?? '';
  const on = waitsOn(waitsOf(wait));
  const are = /Lyrics|Covers| and /.test(on) ? 'are' : 'is';
  const first = keeps ? `once ${on} ${are} written` : `left out: write ${on} first`;
  // Artists counted one by one, those not counted already.
  const names = new Set(id === 'artists' ? need.flatMap((a) => unpictured(a, ctx)) : []);
  const w = id === 'artists' ? new Set(wait.flatMap((a) => unpictured(a, ctx)).filter((n) => !names.has(n))).size : wait.length;
  const more = silent || !w ? '' : keeps ? `${w} more ${first}` : `${w} ${first}`;
  const says = run
    ? run.state === 'finding'
      ? `${run.paused ? 'Paused' : 'Finding'} · ${run.done} of ${run.total}`
      : `${run.total} found · not written`
    : silent
      ? 'Turned off in the library’s profile'
      : k === 0 && w
        ? keeps
          ? `${w} ${asked.length === wait.length ? (id === 'sound' ? 'to analyse' : 'to look up') : lacks}, ${first}`
          : `${w} ${first}`
      : k === 0
        ? 'All done'
        : id === 'artists'
          ? `${k} ${k === 1 ? 'artist' : 'artists'} without a picture`
          : `${k} ${lacks}`;
  const takes = [...need, ...(keeps ? wait.filter((a) => !asked.includes(a)) : need.length ? wait : [])];
  return { run, need, k, w: silent ? 0 : w, silent, says, more: run || k > 0 ? more : '', takes, on: !!run || (!silent && takes.length > 0) };
}

/**
 * The artists an album is credited to who have no picture yet: each, when several (decision 0080).
 * @param {import('./albums.svelte.js').Album} a @param {{ picture: (name: string) => string }} ctx
 */
export function unpictured(a, ctx) {
  return creditedNames(a).filter((n) => !!n && ctx.picture(n) === 'none');
}
