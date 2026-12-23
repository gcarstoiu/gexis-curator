// SPDX-License-Identifier: GPL-3.0-or-later
// Home with the health report (Phase 13, option A on the canvas, version 98; decision 0042):
// what its meters, to-do list and latest changes are worked out from.

/** The area each health check belongs to, by the colour of its dot. @type {Record<string, string>} */
export const AREA = {
  untagged: 'is-tags',
  missing: 'is-tags',
  inconsistent: 'is-tags',
  tracks: 'is-tags',
  unmatched: 'is-match',
  artwork: 'is-covers',
  split: 'is-files',
  unreadable: 'is-files',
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

/**
 * One finished job as the latest changes show it, or null for one they leave out.
 * @param {import('../../lib/library.svelte.js').Job} j
 */
export function change(j) {
  const o = j.outcomes ?? {};
  const albums = (/** @type {number} */ n) => count(n, 'album');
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
  if (j.kind === 'apply') {
    const done = o.applied ?? 0;
    const left = (o['not applied'] ?? 0) + j.units.failed;
    if (j.params?.cover_only) {
      // A cover chosen by hand, written at once (decision 0064).
      return { title: done ? 'Wrote a cover chosen by hand' : 'A cover chosen by hand wasn’t written', meta: done ? 'It can be put back from Jobs' : 'See Jobs for why', write: true };
    }
    return {
      title: j.params?.after ? `Wrote ${albums(done)} sure when identifying ended` : `Wrote ${albums(done)}`,
      meta: `Each can be put back from Jobs${left ? ` · ${left} not written` : ''}`,
      write: true,
    };
  }
  if (j.kind === 'undo') {
    const back = (o.undone ?? 0) + (o['partly undone'] ?? 0);
    return { title: `Put back ${albums(back)}`, meta: 'As they were before they were written', write: true };
  }
  if (j.kind === 'artists') {
    const found = o.found ?? 0;
    return { title: `Looked up ${count(j.units.total, 'artist')}`, meta: `${found} with a picture or biography, found · nothing written yet`, write: false };
  }
  if (j.kind === 'artist-files') {
    const n = (o.written ?? 0) + (o.removed ?? 0);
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
  if (j.kind === 'edit' && j.params?.clean && !j.params?.rename) {
    // Look up's old tags (decision 0056).
    const parts = [
      o.edited ? `${albums(o.edited)} to clear, found · not written yet` : '',
      o['no old tags'] ? `${o['no old tags']} without the tags ticked` : '',
      (o['not edited'] ?? 0) + j.units.failed ? `${(o['not edited'] ?? 0) + j.units.failed} left as they are: busy, or can’t be read` : '',
    ].filter(Boolean);
    return { title: `Worked out old tags to clear in ${albums(j.units.total)}`, meta: parts.join(' · ') || 'Nothing to clear', write: false };
  }
  if (j.kind === 'edit' && j.params?.rename) {
    // Look up's new file and folder names (decision 0055).
    const parts = [
      o.edited ? `${albums(o.edited)} to rename, found · not written yet` : '',
      o['already named'] ? `${o['already named']} already named so` : '',
      (o['not edited'] ?? 0) + j.units.failed ? `${(o['not edited'] ?? 0) + j.units.failed} left as they are: tags missing, or busy` : '',
    ].filter(Boolean);
    return { title: `Worked out new names for ${albums(j.units.total)}`, meta: parts.join(' · ') || 'Nothing to rename', write: false };
  }
  if (j.kind === 'edit') {
    const fields = Object.keys(j.params?.album ?? {}).map((f) => FIELDS[f] ?? f);
    const what = [...fields, ...(j.params?.cover ? ['cover'] : []), ...(Object.keys(j.params?.tracks ?? {}).length ? ['tracks'] : [])];
    return {
      title: j.units.total === 1 ? 'You edited an album' : `You edited ${j.units.total} albums together`,
      meta: `${what.length ? what.join(', ') + ' · ' : ''}found · not written yet`,
      write: false,
    };
  }
  return null;
}
