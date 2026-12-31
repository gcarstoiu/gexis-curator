// SPDX-License-Identifier: GPL-3.0-or-later
// Home with the health report (Phase 13, option A on the canvas, version 98; decision 0042):
// what its meters, to-do list and latest changes are worked out from.

import { checkFailed } from '../../lib/library.svelte.js';

/** The area each health check belongs to, by the colour of its dot. @type {Record<string, string>} */
export const AREA = {
  untagged: 'is-tags',
  missing: 'is-tags',
  inconsistent: 'is-tags',
  tracks: 'is-tags',
  names: 'is-tags',
  unmatched: 'is-match',
  artwork: 'is-covers',
  split: 'is-files',
  unreadable: 'is-files',
  flaws: 'is-files',
  shorter: 'is-files',
  formats: 'is-files',
  parts: 'is-files',
  ignored: 'is-files',
};

/** @param {number} n @param {string} one @param {string} [many] */
export const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;

/** A change between two checks, as a meter's line says it. @param {number | null} change */
export function since(change) {
  if (change === null) return 'first check';
  if (!change) return 'unchanged since the last check';
  return `${change > 0 ? '+' : '−'}${Math.abs(change)} since the last check`;
}

// Fields an edit can change, as the latest changes name them.
const FIELDS = /** @type {Record<string, string>} */ ({
  album: 'album',
  albumartist: 'album artist',
  year: 'year',
  genre: 'genre',
  label: 'label',
  country: 'country',
  comp: 'compilation',
});

/** What each action did, and to what, as a finished one says it. */
const DID = /** @type {Record<string, [string, string]>} */ ({ covers: ['Looked for covers for', 'album'], clean: ['Cleaned up', 'album'], rename: ['Renamed', 'album'], lyrics: ['Looked up lyrics for', 'album'], sound: ['Analysed', 'album'], artists: ['Looked up', 'artist'] });
/** The same, as part of a refresh (decision 0131). */
const RENEWED = /** @type {Record<string, [string, string]>} */ ({ covers: ['Refreshed the covers of', 'album'], tags: ['Refreshed the titles, credits and dates of', 'album'], lyrics: ['Refreshed the lyrics of', 'album'], sound: ['Analysed again', 'album'], artists: ['Refreshed', 'artist'] });

/**
 * One finished job as the latest changes show it, or null for one they leave out.
 * @param {import('../../lib/library.svelte.js').Job} j
 */
export function change(j) {
  const o = j.outcomes ?? {};
  const albums = (/** @type {number} */ n) => count(n, 'album');
  if (j.kind === 'scan' && checkFailed(j)) return { title: 'Couldn’t check the library', meta: 'Its folder couldn’t be read', write: false };
  if (j.kind === 'scan') return { title: `Checked ${albums(j.units.done)}`, meta: 'Read every file · nothing written', write: false };
  if (j.kind === 'match') {
    const parts = [
      o.sure ? `${o.sure} sure, ${j.params?.apply ? 'written when it ended' : 'waiting for Use'}` : '',
      o.review ? `${o.review} to pick a release for` : '',
      o['up to date'] ? `${o['up to date']} up to date` : '',
      j.units.failed ? `${j.units.failed} to try again` : '',
    ].filter(Boolean);
    return { title: `Identified ${albums(j.units.total)}`, meta: parts.join(' · ') || 'Nothing found', write: false };
  }
  if (j.kind === 'health') {
    const not = (o.broken ?? 0) + j.units.failed;
    return { title: `Played ${albums(j.units.total)} from beginning to end`, meta: [not ? `${albums(not)} with files that don’t play` : '', o.hurt ? `${o.hurt.toLocaleString('en-GB')} damaged, but ${o.hurt === 1 ? 'it plays' : 'they play'}` : '', o.plays ? `${o.plays.toLocaleString('en-GB')} ${o.plays === 1 ? 'is' : 'are'} whole` : '', 'nothing written'].filter(Boolean).join(' · '), write: false };
  }
  const find = j.kind === 'artists' ? 'artists' : j.params?.find;
  if (find === 'sort' && j.came) {
    // Mixed folders: what came of each album asked for, not of each folder.
    const c = j.came;
    const did = j.params?.copies ? 'Copied' : j.params?.moves ? 'Moved' : 'Wrote';
    const not = j.params?.copies || j.params?.moves ? 'not copied' : 'not written';
    const trouble = [c.part ? `${c.part} of them not whole` : '', c.not ? `${c.not} ${j.params?.moves ? 'not moved' : not}` : ''].filter(Boolean).join(', ');
    const songs = c.songs ? ` and ${count(c.songs, 'single song')}` : '';
    return { title: `${did} ${albums(c.albums)}${songs}`, meta: trouble ? `${trouble}: open the folder in Identify to see why` : 'Every album went whole', write: c.albums + c.songs > 0 };
  }
  if (find) {
    // One of Library's actions, found and written in one go (decision 0107).
    const [did, one] = (j.params?.refresh ? RENEWED : DID)[find] ?? ['Wrote', 'album'];
    const written = (o.applied ?? 0) + (o.written ?? 0);
    const without = (o.nothing ?? 0) + (o['no old tags'] ?? 0) + (o['already named'] ?? 0);
    const kept = o.kept ?? 0;
    const not = Math.max(0, j.units.done + j.units.failed - written - without - kept);
    const parts = [`${count(written, one)} written`, without ? `${without} ${find === 'rename' ? 'named so already' : j.params?.refresh ? 'with nothing new' : 'with nothing to add'}` : '', kept ? `${kept} kept in the curator` : '', not ? `${not} not written` : ''];
    return { title: `${did} ${count(j.units.total, one)}`, meta: parts.filter(Boolean).join(' · '), write: written > 0 };
  }
  if (j.kind === 'apply') {
    const done = o.applied ?? 0;
    const left = (o['not applied'] ?? 0) + j.units.failed;
    if (j.params?.cover_only) {
      // A cover chosen by hand, written at once (decision 0064).
      return { title: done ? 'Wrote a cover chosen by hand' : 'A cover chosen by hand wasn’t written', meta: done ? 'It can be put back from its album’s Changes, in Library' : 'Its album is as it was', write: true };
    }
    return {
      title: j.params?.after ? `Wrote ${albums(done)} with a match when identifying ended` : `Wrote ${albums(done)}`,
      meta: `Each can be put back from its Changes, in Library${left ? ` · ${left} not written` : ''}`,
      write: true,
    };
  }
  if (j.kind === 'undo') {
    const back = (o.undone ?? 0) + (o['partly undone'] ?? 0);
    if (!back && o['not undone']) return { title: `${albums(o['not undone'])} not put back`, meta: o['not undone'] === 1 ? 'It stays as it was written' : 'They stay as they were written', write: true };
    return { title: `Put back ${albums(back)}`, meta: 'As they were before they were written', write: true };
  }
  if (j.kind === 'artist-files') {
    const n = (o.written ?? 0) + (o.removed ?? 0) + (o.undone ?? 0);
    // What a refresh brought, taken back (decision 0131).
    if (j.params?.action === 'undo') return { title: `Undid the refresh of ${count(n, 'artist')}`, meta: 'As they were before it', write: true };
    return j.params?.action === 'remove'
      ? { title: n === 1 ? 'Put back one artist’s files' : `Put back ${n} artists’ files`, meta: 'Removed what the curator wrote, where it was unchanged', write: true }
      : { title: `Wrote pictures and biographies for ${count(n, 'artist')}`, meta: 'Into each artist’s own folder · each can be put back', write: true };
  }
  if (j.kind === 'album-artist') {
    // Albums credited to several artists: the one shown with each (decision 0080).
    const n = (o.written ?? 0) + (o.removed ?? 0);
    return j.params?.action === 'remove'
      ? { title: `Put back the artist files of ${count(n, 'album')}`, meta: 'Removed what the curator wrote, where it was unchanged', write: true }
      : { title: `Wrote the artist shown with ${count(n, 'album')}`, meta: 'artist.jpg and artist.nfo in each album’s folder · each can be put back, on the artist’s page', write: true };
  }
  if (j.kind === 'edit' && j.params?.place) {
    // Where each album goes in the library, worked out before it is moved or copied (0092).
    const stay = (o['not edited'] ?? 0) + j.units.failed;
    return { title: `Worked out where ${albums(j.units.total)} go`, meta: [o.edited ? `${albums(o.edited)} ready to ${j.params.place}` : '', stay ? `${albums(stay)} ${stay === 1 ? 'stays' : 'stay'} where ${stay === 1 ? 'it is' : 'they are'}` : ''].filter(Boolean).join(' · '), write: false };
  }
  if (j.kind === 'edit') {
    const fields = Object.keys(j.params?.album ?? {}).map((f) => FIELDS[f] ?? f);
    const what = [...fields, ...(j.params?.cover ? ['cover'] : []), ...(Object.keys(j.params?.tracks ?? {}).length ? ['tracks'] : [])];
    return {
      title: j.units.total === 1 ? 'You edited an album' : `You edited ${j.units.total} albums together`,
      meta: `${what.length ? what.join(', ') + ' · ' : ''}written next`,
      write: false,
    };
  }
  return null;
}
