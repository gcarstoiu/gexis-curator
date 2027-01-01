// SPDX-License-Identifier: GPL-3.0-or-later
// Every album of the library by its folder (decisions 0073, 0079): the release it uses or
// would use, where it is shown (Identify or Library), its folders and the files that stay.
import { api, isOk, tagged } from './api.js';
import { numberOrder } from './sorting.js';
import { single } from './paced.js';
import { current } from './library.svelte.js';
import { match, loadProposals } from './matching.svelte.js';

/**
 * @typedef {{ release: string, source?: string, title: string, artist: string, year: number | null, distance: number,
 *   acoustid: { files: number, agree: number }, country?: string | null, tracks?: number, media?: string | null,
 *   missing_tracks?: number }} Shown
 * @typedef {{ folder: string, title: string, titled: boolean, artist: string, year: number | null, files: number, formats: string[],
 *   damage?: { files: number, worst: number, how: 'waits' | 'copy' | 'tracks' | 'release' | null, aside: number } | null,
 *   unread: string[], broken?: string[], proposal: number | null, state: string, place: 'identify' | 'library', hand: boolean, named: boolean,
 *   release: Shown | null, candidates: boolean, to: string[], mapped: number,
 *   extra: string[], copies: Record<string, number>, error: string | null, undo: boolean, pieces: string[], piece_files: number[], apart: string | null,
 *   pulls: { folder: string, file: string, track: number | null }[],
 *   gives: { to: string, title: string, file: string, track: number | null, into: string }[], leave: boolean,
 *   parts: { release: Shown, to: string[], mapped: number }[], whole: boolean,
 *   changed?: number, changed_all?: boolean, pick_failed?: string | null, look_failed?: string | null, odd?: string[], sound?: { asked: boolean, known: number }, strangers?: string[],
 *   pair: { with: string[], how: string, best: boolean, mode: string } | null, chose: boolean, keeps?: boolean, stays?: boolean, in_library?: string | null,
 *   goes?: 'move' | 'copy' | null, copied?: string | null, copy_gone?: boolean, copy_waits?: boolean, after?: string[], stuck?: { why: string, code: string, at: string, part?: boolean, there?: { files: number, formats: string[] } } | null, loose?: import('./mixed.svelte.js').Loose | null }} FolderRow
 */

// The rows as they came, replaced whole and never changed one by one: following each field of
// each of thousands of rows cost more than showing them (decision 0094).
let rows = $state.raw(/** @type {FolderRow[]} */ ([]));
export const folders = $state({
  loaded: false,
  /** The list couldn't be read, the last time it was asked for. */
  failed: false,
  get rows() {
    return rows;
  },
  set rows(found) {
    rows = found;
  },
  threshold: 0.04,
  /** The library the rows are of. @type {number | null} */
  library: null,
});

/** Which of Identify's chips a row counts under, by what it shows. @type {Record<string, string>} */
export const CHIP_OF = {
  new: 'new', looking: 'new', waiting: 'new',
  sure: 'sure', picked: 'sure',
  pick: 'pick', clash: 'pick',
  none: 'none', failed: 'failed',
  loose: 'loose',
  // Being looked up, written or copied, or waiting its turn: nothing is asked of it (0105).
  working: 'way', writing: 'way', editing: 'way', going: 'way',
  edited: 'edited',
  // A copy left as it is (0075) is no longer to do either.
  kept: 'kept', stays: 'kept', left: 'kept',
  // Identified, and still to go into the library from the folder its music comes from (0092).
  ready: 'ready',
  // Asked for, and couldn't be written or copied: it says why (0105).
  stuck: 'stuck',
  done: 'done',
  copyhand: 'done',
};

/** The chip a row counts under: one copied before, whose copy has left the library, has its own.
 *  @param {FolderRow} r */
export function chipOf(r) {
  const kind = stateOf(r);
  return kind === 'ready' && r.copy_gone ? 'gone' : CHIP_OF[kind];
}

/** What a row of Identify shows, from its proposal's state. @param {FolderRow} r */
export function stateOf(r) {
  // A mixed folder (0129): what is left of it, also while a job writes some of it; on its
  // way with nothing else to do; or left as it is, as all of it is in Library or was left.
  // Its groups couldn't be worked out: it says so, as a folder that failed does.
  if (r.place === 'identify' && r.loose?.broken && ['review', 'applying'].includes(r.state)) return 'failed';
  if (r.place === 'identify' && r.loose?.piles && ['review', 'applying'].includes(r.state))
    return r.loose.piles.length || r.loose.loose ? 'loose' : r.loose.on ? 'going' : 'stays';
  // Edited by hand and copied: the copy waits in the library's Identify, and the folder stays as it is.
  if (r.place === 'library' && !r.goes && r.copy_waits) return 'copyhand';
  if (r.place === 'library' && !r.goes) return 'done';
  if (r.place === 'library' && (r.state === 'applying' || r.state === 'editing')) return 'going';
  // Left where it is, as the user chose for one that couldn't go (0105).
  if (r.stuck) return r.stays ? 'stays' : 'stuck';
  if (r.place === 'library') return 'ready';
  // Kept beside a copy in Library, as the user chose (decision 0087): no longer to do.
  if (r.keeps) return 'kept';
  if (r.state === 'new') return 'new';
  if (r.hand) return 'edited';
  // Two copies that wait for the user's choice, however sure each is (decision 0075).
  if (r.pair?.how === 'wait' && ['sure', 'picked', 'review'].includes(r.state)) return 'clash';
  if (r.state === 'sure' || r.state === 'picked') return r.state;
  // Single tracks of many albums (decision 0097): no release is offered for them.
  if (r.state === 'review' && r.loose) return 'loose';
  if (r.state === 'review') return r.release ? 'pick' : 'none';
  if (r.state === 'empty' || r.state === 'skipped') return 'none';
  if (r.state === 'failed') return 'failed';
  if (r.state === 'left') return 'left';
  if (r.state === 'working') return 'working';
  if (r.state === 'applying') return 'writing';
  if (r.state === 'editing') return 'editing';
  // Changes made to it before it was identified, waiting to be written (from before 0079).
  if (r.state === 'edited') return 'waiting';
  return 'none';
}

/**
 * How many folders each of Identify's chips counts; todo: those to identify, which Home and
 * the menu count (decision 0083); all: with those ready to go into the library and those that
 * couldn't, everything that asks something of the user (decision 0105). One being looked up,
 * written or copied asks nothing. A damaged one is in none of them while it is set aside or
 * waits for a choice (decision 0127); decide: those that wait. held: which are, where the page
 * knows better than the rows. @param {FolderRow[]} rows @param {(row: FolderRow) => boolean} [held]
 */
export function identifyCounts(rows, held = (r) => r.damage?.how === 'waits' || r.damage?.how === 'release') {
  /** @type {Record<string, number>} */
  const out = { todo: 0, all: 0, done: 0, unread: 0, decide: 0 };
  for (const r of rows) {
    const chip = chipOf(r);
    out.unread += r.unread.length + (r.broken?.length ?? 0);
    if (!['done', 'kept', 'way'].includes(chip) && held(r)) {
      out.decide += r.damage?.how === 'waits' ? 1 : 0;
      continue;
    }
    if (chip === 'loose' && r.loose?.piles) {
      // One to do, whatever it holds, until nothing is left in it (0130).
      out.loose = (out.loose ?? 0) + 1;
      out.all += 1;
      out.todo += 1;
      if (r.loose.on) out.way = (out.way ?? 0) + 1;
      continue;
    }
    out[chip] = (out[chip] ?? 0) + 1;
    if (['done', 'kept', 'way'].includes(chip)) continue;
    out.all += 1;
    if (!['ready', 'gone'].includes(chip) && !(chip === 'stuck' && r.place === 'library')) out.todo += 1;
  }
  return out;
}

/**
 * Identify's rows grouped by artist, or by the folder theirs sit in (decision 0084). The
 * artist is what the files' own tags say, as nothing is identified yet; spellings that
 * differ only in capitals or spaces are one group, named as most of its folders spell it.
 * Folders without an artist come last.
 * @template T @param {T[]} rows @param {(row: T) => FolderRow} of
 * @param {'artist' | 'folder'} by @param {string} root the name of the library's own folder
 * @returns {{ key: string, name: string, rows: T[] }[]}
 */
export function grouped(rows, of, by, root) {
  /** @type {Map<string, { key: string, names: Map<string, number>, rows: T[] }>} */
  const groups = new Map();
  for (const row of rows) {
    const { artist, folder } = of(row);
    const cut = folder.lastIndexOf('/');
    const name = by === 'artist' ? (artist ?? '').trim().replace(/\s+/g, ' ') : cut < 0 ? '' : folder.slice(0, cut);
    const key = by === 'artist' ? name.toLowerCase() : name;
    let group = groups.get(key);
    if (!group) groups.set(key, (group = { key, names: new Map(), rows: [] }));
    group.names.set(name, (group.names.get(name) ?? 0) + 1);
    group.rows.push(row);
  }
  const none = by === 'artist' ? 'No artist in the tags' : root;
  return [...groups.values()]
    .map(({ key, names, rows: own }) => ({ key, name: [...names].sort((a, b) => b[1] - a[1])[0][0] || none, rows: own }))
    .sort((a, b) => Number(!a.key && by === 'artist') - Number(!b.key && by === 'artist') || numberOrder(a.name, b.name));
}

const ask = tagged();
export const loadFolders = single(async () => {
  const library = current();
  if (!library) return;
  const { status, data, same } = await ask(`/api/libraries/${library.id}/matches`, folders.loaded && folders.library === library.id);
  if (current()?.id !== library.id) return;
  if (isOk(status)) {
    folders.rows = data.rows;
    folders.threshold = data.threshold;
    folders.library = library.id;
    folders.loaded = true;
    // Waiting for you says the same as this list (decision 0083), also while it grows.
    match.identify = identifyCounts(folders.rows).todo;
  }
  if (same) match.identify = identifyCounts(folders.rows).todo;
  folders.failed = !same && !isOk(status);
});

/** Disc folders matched each on its own (on), or joined again (decision 0076): the folders
 *  the next match takes for them come back. @param {string} folder @param {boolean} on */
export async function discsApart(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'apart', on });
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}

/** A folder holding two albums matched as one (on), or split again (decision 0077): the
 *  album to match again comes back. @param {string} folder @param {boolean} on */
export async function asOne(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'whole', on });
  await loadFolders();
  return result;
}

/** A folder said to hold several albums (on): it is identified song by song, as a mixed
 *  folder; or taken back (off). The folder to identify again comes back. @param {string} folder @param {boolean} on */
export async function asSeveral(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'several', on });
  await loadFolders();
  return result;
}

/** An album's tracks in other folders left where they are (on), or gathered again (decision
 *  0078): the album to match again comes back. @param {string} folder @param {boolean} on */
export async function leaveTracks(folder, on) {
  const result = await api(`/api/libraries/${current()?.id ?? 0}/hints`, { folder, hint: 'leave', on });
  await loadFolders();
  return result;
}

/** What happens to two copies bound for one folder, chosen while Same new folder waits for
 *  the user ('wait' undoes it; decision 0075). @param {number} id @param {string} how */
export async function choosePair(id, how) {
  const result = await api(`/api/proposals/${id}/pair`, { how });
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}

/** Keep the MusicBrainz ID an album's files have, after it was looked up all the same.
 *  @param {number} id */
export async function keepId(id) {
  const result = await api(`/api/proposals/${id}/keep-id`, {});
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}

/** Undo a pick: the album uses what it did before it. @param {number} id */
export async function undoPick(id) {
  const result = await api(`/api/proposals/${id}/unpick`, {});
  await Promise.all([loadFolders(), loadProposals()]);
  return result;
}
