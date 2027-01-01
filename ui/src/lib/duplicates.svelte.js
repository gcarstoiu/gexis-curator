// SPDX-License-Identifier: GPL-3.0-or-later
// Releases a library holds in more than one folder, and deleting a copy from the disk
// (decision 0087; design/screens/Dupes3.dc.html, take A). Which folders are copies, what each
// holds and what deleting one would lose is the service's to say; here it is put in words,
// and the user's choice of the copy to keep is followed.
import { api, isOk } from './api.js';
import { current, pokeJobs } from './library.svelte.js';
import { startedOf } from './jobNames.js';
import { say, fail, failed } from './toast.svelte.js';
import { size } from './applying.svelte.js';
import { andList } from './players.svelte.js';
import { isCurators } from './live.svelte.js';

/**
 * @typedef {{ tracks: number, extras: string[], unreadable?: string[], cover: { px: number, kept: number | null } | null, move: { files: number, bytes: number } }} Lost
 * @typedef {{ folder: string, place: 'identify' | 'library', instead: string | null, among: string | null, beside: string | null,
 *   formats: string[], lossless: boolean, depth: number, rate: number, kbps: number, tracks: number,
 *   missing: number[][], silent?: string[], unsure?: string[], couldnt?: boolean, how: string | null, why: string, unkeepable: string,
 *   disk?: { files: number, bytes: number, cover: number | null, extras: string[], own: string[] } | null, wrote?: string[],
 *   against?: Record<string, Lost>, pair?: { how: string | null, best: boolean }, to?: (string | null)[] }} Copy
 * @typedef {{ release: string, title: string, artist: string | null, year: number | null, media: string | null, tracks: number, copies: Copy[] }} Release
 * @typedef {{ release: string, title: string, folders: string[] }} Kept
 * @typedef {{ folder: string, keep: string, move: boolean }} Item
 * @typedef {{ folder: string, keep: string, why?: string, place: string, files: number, bytes: number, links: number, leave: string[],
 *   locked: string[], broken: string[], silent?: string[], unsure?: string[], keep_silent?: string[], keep_unsure?: string[], own: string[], lost: Lost, moves: string[], cover: boolean, aside: string[], written: boolean, mark: string }} Planned
 */

export const copies = $state({
  /** The library these are of. @type {number | null} */
  library: null,
  /** Whether they were read, and whether they couldn't be, the last time they were asked for. */
  loaded: false,
  failed: false,
  offered: true,
  /** Why nothing can be deleted there: 'copy', 'watched' or 'readonly', and in words. */
  reason: '',
  why: '',
  /** @type {Release[]} */
  releases: [],
  /** Those the user keeps beside each other. @type {Kept[]} */
  kept: [],
  /** The same with what each folder holds, read from the disk; null until asked for. @type {Release[] | null} */
  detail: null,
});

/** Read which releases are in more than one folder; detail: what each copy's folder holds too. @param {boolean} [detail] */
export async function loadDuplicates(detail = false) {
  const library = current();
  if (!library) return;
  if (copies.library !== library.id) Object.assign(copies, { library: library.id, loaded: false, failed: false, releases: [], kept: [], detail: null, offered: true, reason: '', why: '' });
  copies.failed = false;
  const { status, data } = await api(`/api/libraries/${library.id}/duplicates${detail ? '?detail=1' : ''}`);
  if (current()?.id !== library.id) return;
  copies.failed = !isOk(status);
  if (copies.failed) return;
  Object.assign(copies, { loaded: true, offered: data.offered, reason: data.reason, why: data.why, releases: data.releases, kept: data.kept });
  if (detail) copies.detail = data.releases;
}

/** Whether one of these has files the disk failed for, so that which to keep can't be told. @param {Copy[]} of */
export const isUnsure = (of) => of.some((c) => c.unsure?.length);

/** Whether one of these couldn't be compared with the others: it is listed, and can't go. @param {Copy[]} of */
export const isUncompared = (of) => of.some((c) => c.couldnt);

/** The releases Library holds more than once, each with those copies only. @param {Release[]} releases */
export const inLibrary = (releases) => ofPlace(releases, 'library');
/** The releases Identify holds more than once and Library doesn't. @param {Release[]} releases */
export const pairsInIdentify = (releases) => [
  ...ofPlace(releases.filter((r) => !isUncompared(r.copies) && !r.copies.some((c) => c.beside)), 'identify'),
  // A release whose copies couldn't be compared is shown with all of them, wherever they are.
  ...releases.filter((r) => isUncompared(r.copies) && r.copies.some((c) => c.place === 'identify')),
];

/** @param {Release[]} releases @param {'library' | 'identify'} place @returns {Release[]} */
function ofPlace(releases, place) {
  return releases
    .map((r) => {
      const here = r.copies.filter((c) => c.place === place);
      if (isUncompared(here)) return { ...r, copies: here };
      const taking = new Set(here.flatMap((c) => (c.among ? [c.folder, c.among] : [])));
      // With one that couldn't be read, none is chosen to go: they are shown, to say so.
      return { ...r, copies: isUnsure(here) ? here : here.filter((c) => taking.has(c.folder)) };
    })
    .filter((r) => r.copies.length > 1);
}

/** The folders in Identify whose release Library has too, each with that copy. @param {Release[]} releases */
export const besideLibrary = (releases) =>
  releases.flatMap((r) =>
    r.copies
      .filter((c) => c.place === 'identify' && c.beside)
      .map((c) => ({ release: r, mine: c, theirs: /** @type {Copy} */ (r.copies.find((o) => o.folder === c.beside)) })),
  );

/** How many folders in Identify are copies: what its chip counts. @param {Release[]} releases */
export const foldersInIdentify = (releases) => besideLibrary(releases).length + pairsInIdentify(releases).reduce((n, r) => n + r.copies.filter((c) => c.place === 'identify').length, 0);

// ── In words ─────────────────────────────────────────────────────────────────

/** @param {number} n @param {string} one @param {string} [many] */
export const count = (n, one, many) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : (many ?? one + 's')}`;
/** @param {string} path */
export const leaf = (path) => path.split('/').pop() || path;
/** @param {Copy} c */
export const quality = (c) => (c.lossless ? [c.depth ? `${c.depth}-bit` : '', c.rate ? `${(c.rate / 1000).toLocaleString('en-GB')} kHz` : ''].filter(Boolean).join(' · ') : c.kbps ? `${c.kbps} kbps` : '');
/** @param {Copy} c */
export const format = (c) => c.formats.join(' + ') || 'Unknown format';
/** @param {Copy} c */
const sound = (c) => [format(c), quality(c)].filter(Boolean).join(' ');

/** @param {Release} r @param {Copy} c */
export function trackLine(r, c) {
  const discs = new Set(c.missing.map(([d]) => d)).size > 1 || c.missing.some(([d]) => d > 1);
  const names = c.missing.map(([d, n]) => (discs ? `${d}-${n}` : String(n)));
  const missing = names.length > 3 ? count(names.length, 'track') + ' missing' : names.length ? `track${names.length === 1 ? '' : 's'} ${andList(names)} missing` : '';
  return `${c.tracks} of ${count(r.tracks, 'track')}${missing ? ` (${missing})` : ''}`;
}

const HOW = /** @type {Record<string, string>} */ ({ sure: 'match found', picked: 'release picked by you' });
/** A copy in one line. @param {Release} r @param {Copy} c */
export const facts = (r, c) =>
  [
    [format(c), quality(c)].filter(Boolean).join(' · '),
    trackLine(r, c),
    c.disk ? `${size(c.disk.bytes)} · ${count(c.disk.files, 'file')}` : '',
    c.disk?.cover ? `cover ${c.disk.cover} px` : '',
    c.how && HOW[c.how] ? `identified: ${HOW[c.how]}` : '',
  ]
    .filter(Boolean)
    .join(' · ');

/** Files by name, those of one folder together, the first few. @param {string[]} files */
export const named = (files) => andList(namesOf(files));
/** @param {string[]} files */
function namesOf(files) {
  /** @type {Map<string, number>} */
  const inside = new Map();
  const out = [];
  for (const f of files) {
    const cut = f.indexOf('/');
    if (cut < 0) out.push(f);
    else inside.set(f.slice(0, cut), (inside.get(f.slice(0, cut)) ?? 0) + 1);
  }
  for (const [folder, n] of inside) out.push(`${folder} (${count(n, 'file')})`);
  return out.length > 4 ? [...out.slice(0, 3), `${out.length - 3} more`] : out;
}
/** What moves into the copy kept, by name: files, then the cover. @param {string[]} files @param {number | boolean} covers */
export const moving = (files, covers) => andList([...namesOf(files), ...(covers ? ['its cover'] : [])]);

/** What is said of a copy's tracks that are known not to play. @param {string[] | undefined} silent */
export const silentLine = (silent) => (silent?.length ? `${count(silent.length, 'track')} ${silent.length === 1 ? 'doesn’t' : 'don’t'} play: ${named(silent)}` : '');
/** What is said of a copy's files that the disk, or their rights, kept from being read. @param {string[] | undefined} unsure */
export const unsureLine = (unsure) => (unsure?.length ? `${named(unsure)} couldn’t be read, so whether ${unsure.length === 1 ? 'it plays' : 'they play'} isn’t known. Open the files that don’t play, on Home, to look again` : '');

/**
 * What a copy to be deleted has that the kept one lacks: red where it is the better copy, amber
 * for files that can move. @param {Copy} d @param {Copy} k @param {Lost | undefined} lost
 */
export function flagsOf(d, k, lost) {
  const out = /** @type {{ cls: string, text: string }[]} */ ([]);
  if (lost?.tracks) out.push({ cls: 'is-red', text: `Has ${count(lost.tracks, 'track')} the kept copy lacks` });
  if (d.lossless && !k.lossless) out.push({ cls: 'is-red', text: `Lossless; the copy kept is ${sound(k)}` });
  else if (d.lossless && k.lossless && (d.depth > k.depth || (d.depth === k.depth && d.rate > k.rate))) out.push({ cls: 'is-red', text: `Higher resolution, ${quality(d)}; the copy kept is ${quality(k)}` });
  else if (!d.lossless && !k.lossless && d.kbps > k.kbps) out.push({ cls: 'is-red', text: `Higher bit rate, ${quality(d)}; the copy kept is ${quality(k)}` });
  if (lost?.extras.length) out.push({ cls: 'is-warn', text: `Only this copy has ${named(lost.extras)}` });
  if (lost?.unreadable?.length) out.push({ cls: 'is-warn', text: `${named(lost.unreadable)} couldn’t be read to compare, so ${lost.unreadable.length === 1 ? 'it counts' : 'they count'} as different` });
  if (lost?.cover) out.push({ cls: 'is-warn', text: lost.cover.kept ? `A larger cover, ${lost.cover.px} px; the kept copy’s is ${lost.cover.kept} px` : `Only this copy has a cover, ${lost.cover.px} px` });
  return out;
}

/** Why one copy is better than the other: "lossless, 24-bit · 96 kHz"; '' when it isn't. @param {Copy} a @param {Copy} b */
export function betterFor(a, b) {
  if (a.tracks > b.tracks) return `${count(a.tracks - b.tracks, 'track')} more`;
  if (a.tracks < b.tracks) return '';
  if (a.lossless !== b.lossless) return a.lossless ? ['lossless', quality(a)].filter(Boolean).join(', ') : '';
  if (a.lossless) return a.depth > b.depth || (a.depth === b.depth && a.rate > b.rate) ? quality(a) : '';
  return a.kbps > b.kbps ? quality(a) : '';
}

const WROTE = /** @type {Record<string, string>} */ ({ identify: 'tags', tags: 'tags', rename: 'names', covers: 'cover', lyrics: 'lyrics', sound: 'tempo, key and moods', edit: 'edits', clean: 'old tags removed' });
/** What the curator wrote to a copy that can still be undone. @param {Copy} c */
export function writtenLine(c) {
  const words = [...new Set((c.wrote ?? []).map((w) => WROTE[w] ?? 'changes'))];
  const said = andList(words);
  return said ? said[0].toUpperCase() + said.slice(1) : c.place === 'identify' ? 'Nothing yet' : 'Nothing to undo';
}

// ── Which copy to keep ───────────────────────────────────────────────────────

/** The user's choices, by release: the folders kept, and whether files move first. */
export const chosen = $state({
  /** @type {Record<string, string[]>} */
  keep: {},
  /** @type {Record<string, boolean>} */
  stay: {},
});

/**
 * A release's copies as its cards show them: which stay and which go, and what each that goes
 * would lose. @param {Release} r
 */
export function viewOf(r) {
  const picked = (chosen.keep[r.release] ?? []).filter((f) => r.copies.some((c) => c.folder === f));
  const keep = picked.length ? picked : r.copies.filter((c) => !c.among).map((c) => c.folder);
  const kept = r.copies.filter((c) => keep.includes(c.folder));
  // Its tracks that don't play, or may not, on the copy kept too.
  const silent = (/** @type {Copy} */ c) => [silentLine(c.silent), unsureLine(c.unsure)].filter(Boolean).map((text) => ({ cls: 'is-warn', text }));
  const cards = r.copies.map((c) => {
    if (c.couldnt) return { copy: c, stays: true, blocked: `This copy ${c.why}`, instead: null, lost: undefined, flags: [{ cls: 'is-warn', text: `This copy ${c.why}` }] };
    if (keep.includes(c.folder)) return { copy: c, stays: true, blocked: '', instead: null, lost: undefined, flags: silent(c) };
    // In favour of the copy suggested for it, while that one is kept; else of the best kept.
    const instead = kept.find((k) => !picked.length && k.folder === c.among) ?? kept[0];
    const lost = c.against?.[instead.folder];
    const blocked = c.why ? `This copy ${c.why}` : instead.unkeepable ? `This copy can’t go yet: the copy kept ${instead.unkeepable}` : '';
    const flags = [...(blocked ? [{ cls: 'is-warn', text: blocked }] : flagsOf(c, instead, lost)), ...silent(c)];
    return { copy: c, stays: !!blocked, blocked, instead, lost, flags };
  });
  const going = cards.filter((x) => !x.stays && x.instead);
  const move = !chosen.stay[r.release];
  return {
    cards,
    going,
    move,
    movable: moving([...new Set(going.flatMap((x) => x.lost?.extras ?? []))], going.filter((x) => x.lost?.cover).length),
    items: going.map((x) => ({ folder: x.copy.folder, keep: /** @type {Copy} */ (x.instead).folder, move })),
    files: going.reduce((n, x) => n + (x.copy.disk?.files ?? 0) - (move ? (x.lost?.move.files ?? 0) : 0), 0),
    bytes: going.reduce((n, x) => n + (x.copy.disk?.bytes ?? 0) - (move ? (x.lost?.move.bytes ?? 0) : 0), 0),
  };
}

/**
 * Tap a copy: of two, it is the one kept and the other goes; of more, it is kept too, or no
 * longer, and one is always kept. @param {Release} r @param {string} folder
 */
export function pick(r, folder) {
  const now = viewOf(r).cards.filter((x) => !x.instead).map((x) => x.copy.folder);
  if (r.copies.length === 2) chosen.keep[r.release] = [folder];
  else if (!now.includes(folder)) chosen.keep[r.release] = [...now, folder];
  else if (now.length > 1) chosen.keep[r.release] = now.filter((f) => f !== folder);
}

/** Keep both, or list them again. @param {string} release @param {boolean} on @param {string} text what to say of it */
export async function keepBoth(release, on, text) {
  const library = current();
  if (!library) return false;
  const result = await api(`/api/libraries/${library.id}/duplicates/keep`, { release, on });
  if (!isOk(result.status)) failed(result, on ? 'They weren’t kept' : 'They aren’t listed again');
  else say(text);
  await loadDuplicates(!!copies.detail);
  return isOk(result.status);
}

// ── Deleting ─────────────────────────────────────────────────────────────────

/** What deleting these takes, read from the disk now; nothing is touched. @param {Item[]} items */
export async function planDeletion(items) {
  return api(`/api/libraries/${current()?.id ?? 0}/duplicates/plan`, { items });
}

const DOING = 'curator.deleting';

/**
 * Delete these copies, as they were shown and with the box ticked: the service looks at each
 * again. @param {(Item & { mark: string })[]} items @param {boolean} confirmed
 */
export async function deleteCopies(items, confirmed) {
  const library = current();
  const result = await api(`/api/libraries/${library?.id ?? 0}/duplicates/delete`, {
    items,
    confirmed,
  });
  if (isOk(result.status) && library) {
    const doing = { library: library.id, job: result.data.job.id };
    // Told once it ends, on whichever page, and after a reload too.
    try {
      localStorage.setItem(DOING, JSON.stringify(doing));
    } catch {
      // Told while this page stays open, not after a reload.
    }
    say(`${startedOf(result.data.job)} · progress in Jobs`);
    void followed(doing);
  }
  await pokeJobs();
  return result;
}

/** A delete asked for before the page was reloaded is still told when it ends. */
export function carryOn() {
  try {
    const doing = JSON.parse(localStorage.getItem(DOING) ?? 'null');
    if (typeof doing?.library === 'number' && typeof doing?.job === 'number') void followed(doing);
  } catch {
    try {
      localStorage.removeItem(DOING);
    } catch {
      // Not kept in the first place.
    }
  }
}

let following = 0;

/** Once a delete ends, what came of it: what went, or, in a message that stays, what didn't and why. @param {{ library: number, job: number }} doing */
async function followed(doing) {
  if (following === doing.job) return;
  following = doing.job;
  for (;;) {
    const { status, data } = await api(`/api/libraries/${doing.library}/duplicates/deleted/${doing.job}`);
    if (status === 404 && isCurators(data)) break; // a proxy's 404 is no word of the curator's
    if (isOk(status) && data.ended) {
      tell(data.copies);
      break;
    }
    if (status === 401) {
      following = 0; // logged out: told after the next login
      return;
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
  if (following === doing.job) following = 0;
  try {
    localStorage.removeItem(DOING);
  } catch {
    // Not kept in the first place.
  }
  await loadDuplicates(!!copies.detail);
}

/** @param {{ folder: string, keep: string, result: any }[]} done */
function tell(done) {
  const whole = done.filter((d) => d.result?.state === 'deleted');
  const lines = done
    .filter((d) => d.result?.state !== 'deleted')
    .map((d) => {
      const r = d.result;
      if (!r) return { head: `${d.folder}:`, text: 'not deleted: it was cancelled before its turn.' };
      if (r.state === 'refused') return { head: `${d.folder}:`, text: `not deleted: ${r.reason}` };
      if (r.state === 'interrupted') return { head: `${d.folder}:`, text: `not known: ${r.reason}` };
      const stays = r.stays.length > 5 ? [...r.stays.slice(0, 4), { file: count(r.stays.length - 4, 'more file'), why: '' }] : r.stays;
      const which = andList(stays.map((/** @type {{ file: string, why: string }} */ s) => (s.why ? `${s.file} (${s.why})` : s.file)));
      return { head: `${d.folder}:`, text: `${count(r.deleted, 'file')} deleted, ${count(r.stays.length, 'stays', 'stay')}: ${which}.${r.reason ? ` ${r.reason[0].toUpperCase()}${r.reason.slice(1)}` : ''}` };
    });
  if (whole.length) {
    const freed = whole.reduce((n, d) => n + d.result.bytes, 0);
    const moved = whole.filter((d) => d.result.moved.length);
    const files = moved.reduce((n, d) => n + d.result.moved.length, 0);
    const into = [...new Set(moved.map((d) => d.keep))];
    const first = !files ? '' : into.length === 1 ? ` ${count(files, 'file')} moved into ${into[0]} first.` : ` ${count(files, 'file')} moved into the copies kept first.`;
    // Of two in Identify, the one kept waits there as before.
    const waits = whole.length === 1 && whole[0].result.waits ? ` ${whole[0].keep} stays in Identify, ready for Use.` : '';
    say(`Deleted ${count(whole.length, 'folder')} · ${size(freed)} freed.${first}${waits}`);
  }
  if (lines.length) fail(lines);
}
