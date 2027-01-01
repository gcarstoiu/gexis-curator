// SPDX-License-Identifier: GPL-3.0-or-later
// Library's actions (decision 0079), as the design canvas draws them (IdentLibAC.dc.html):
// each one's icon and colour, its name, and which albums could use it. One album's actions
// show what they find and write it at once; several albums' are checked and written in their sheet (0081).
import { artists, keyOf, unpictured } from './artists.svelte.js';
import { lyrics } from './lyrics.svelte.js';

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
  health: '<path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z"/><path d="M7 12.6h2.6l1.4-2.4 2 4 1.3-1.6H17"/>',
  move: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M8 13.2h7.5M12.7 10.4l2.8 2.8-2.8 2.8"/>',
  apply: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
  edit: '<path d="M4 20l1-4.2L16.2 4.6a2 2 0 0 1 2.8 0l.4.4a2 2 0 0 1 0 2.8L8.2 19z"/><path d="M14.3 6.6l3.1 3.1"/>',
  dupes: '<rect x="8" y="8" width="12.5" height="12.5" rx="2.5"/><path d="M16 8V5.5a2 2 0 0 0-2-2H5.5a2 2 0 0 0-2 2V14a2 2 0 0 0 2 2H8"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.3-4L4 9"/><path d="M4 4v5h5"/><path d="M4 13a8 8 0 0 0 14.3 4l1.7-2"/><path d="M20 20v-5h-5"/>',
};
/** @type {Record<string, string>} */
export const COLOR = { check: '#8fc4d8', identify: '#7ed6bc', rename: '#c8a2d8', covers: '#f2a48f', artists: '#e8a0b4', lyrics: '#9fb4e8', sound: '#8fd9a8', clean: '#e0a758', health: '#8fd6b0', move: '#8fc4d8', apply: '#7ed6bc', dupes: '#a9d4e8', edit: '#7ed6bc', refresh: '#b5d18a' };

/** id, name, what an album that could use it lacks. */
export const ACTIONS = /** @type {const} */ ([
  ['rename', 'Rename', 'named differently'],
  ['covers', 'Covers', 'without a cover'],
  ['clean', 'Clean up', 'with old tags'],
  ['sound', 'Sound', 'not analysed'],
  ['lyrics', 'Lyrics', 'without lyrics'],
  ['artists', 'Artist pictures', 'whose artist has no picture'],
  ['health', 'Health check', 'not played through yet'],
]);

/** An action's icon, in its colour. @param {string} id */
export const icon = (id) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="${COLOR[id]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PATHS[id]}</svg>`;

/** What the actions read of each album beside the album itself.
 * @typedef {{ lyricsOn: boolean, picture: (c: import('./artists.svelte.js').Credited) => string, wait?: Record<string, string> }} Need */

/** The actions that can't say yet what they could do for a library, as what they go by isn't
 *  read, or couldn't be: each with that. @param {number | undefined} library @returns {Record<string, string>} */
export const waiting = (library) => ({
  ...(lyrics.library === library ? {} : { lyrics: lyrics.failed ? 'Couldn’t be read' : 'Reading…' }),
  ...(artists.library === library ? {} : { artists: artists.failed ? 'Couldn’t be read' : 'Reading…' }),
});

/**
 * Whether an album could use an action: whose folder or any file Rename would give another
 * name (the service says so, by the function that renames), without a cover, with old tags,
 * not analysed, with
 * tracks not looked up for lyrics, not played through,  an artist it is credited to without a picture: each of
 * them, when several (decision 0080), as the credit as a whole is no one artist (rc.20 findings).
 * @param {import('./albums.svelte.js').Album} a @param {string} id @param {Need} ctx
 */
export function couldUse(a, id, ctx) {
  if (ctx.wait?.[id]) return false;
  // Nothing is known of an album that couldn't be read: no action is suggested for it.
  if (a.error) return false;
  // Its disc folders, its tracks in other folders and a second album in its folder too.
  // Loose tracks kept together keep their folder and their names (decision 0097).
  // They have no cover of their own to look for either.
  if ((id === 'rename' || id === 'covers') && a.loose) return false;
  if (id === 'rename') return !!a.rename;
  // One of several albums in its folder may have one, and another none.
  if (id === 'covers') return !a.cover_file && (!a.embedded || !!a.bare);
  if (id === 'clean') return !!a.old_read && (a.old ?? 0) > 0;
  if (id === 'sound') return a.analysed == null;
  // Its files that can be read, played from beginning to end (decision 0113).
  if (id === 'health') return !a.played && a.files > a.unreadable;
  if (id === 'lyrics') return ctx.lyricsOn && (!a.looked || (a.words?.notlooked ?? 0) > 0);
  if (id === 'artists' && a.loose && a.artist === 'Various Artists') return false;
  if (id === 'artists') return unpictured(a, ctx.picture).length > 0;
  return false;
}

/**
 * What one of Library's actions could do for these albums, as its tile says it (decision
 * 0079): the albums that need it, or its run in place of the count (0107); artists counted
 * one by one (rc.20 findings). Home's To do says the same (decision 0083). takes: the albums
 * its sheet opens with.
 * @param {string} id @param {import('./albums.svelte.js').Album[]} albums @param {Need} ctx
 * @param {import('./runs.svelte.js').Run[]} all
 */
export function standing(id, albums, ctx, all) {
  const run = all.find((r) => r.action === id && r.state === 'going') ?? null;
  const takes = albums.filter((a) => couldUse(a, id, ctx));
  const k = id === 'artists' ? new Set(takes.flatMap((a) => unpictured(a, ctx.picture)).map((c) => keyOf(c))).size : takes.length;
  const wait = ctx.wait?.[id] ?? '';
  const silent = !wait && id === 'lyrics' && !ctx.lyricsOn;
  const lacks = ACTIONS.find(([x]) => x === id)?.[2] ?? '';
  const says = run
    ? `${run.paused ? 'Paused' : 'Under way'} · ${run.done.toLocaleString('en-GB')} of ${run.total.toLocaleString('en-GB')}`
    : wait
      ? wait
      : silent
        ? 'Turned off in the library’s profile'
        : k === 0
          ? 'All done'
          : id === 'artists'
            ? `${k} ${k === 1 ? 'artist' : 'artists'} without a picture`
            : `${k} ${lacks}`;
  return { run, k, wait, silent, says, takes, on: !!run || (!silent && takes.length > 0) };
}
