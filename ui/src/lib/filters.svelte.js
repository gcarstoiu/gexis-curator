// SPDX-License-Identifier: GPL-3.0-or-later
// The Library's filters (Filters.dc.html, canvas version 127; decision 0053): conditions on
// what the album list already holds, every one of which must hold; a condition with several
// values takes any of them. Saved filters are kept by the service, for every library.
import { textOrder } from './sorting.js';
import { api, isOk } from './api.js';
import { creditedOf, unpictured } from './artists.svelte.js';

/** @typedef {import('./albums.svelte.js').Album} Album */
/**
 * @typedef {{ field: string, values?: string[], from?: number | null, to?: number | null,
 *   how?: 'contains' | 'is' | 'not' | 'empty' | 'last' | 'before', text?: string, inside?: boolean,
 *   amount?: number, unit?: 'minutes' | 'hours' | 'days' | 'weeks' }} Cond
 * @typedef {{ name: string, conds: Cond[] }} Saved
 * @typedef {{ sections: Map<string, Set<string>>, titles: Map<string, string>,
 *   picture: (c: import('./artists.svelte.js').Credited) => string, now: number }} Context
 * @typedef {{ id: string, label: string, kind: 'text' | 'chips' | 'range' | 'folders' | 'since', note: string,
 *   options?: (albums: Album[], ctx: Context) => { value: string, label: string, n: number }[],
 *   test: (a: Album, c: Cond, ctx: Context) => boolean, files?: boolean, keepCase?: boolean }} Field
 */

export const filter = $state({
  /** @type {Cond[]} */
  conds: [],
  /** The saved filter these conditions came from, while unchanged. @type {string | null} */
  name: null,
  /** @type {Saved[]} */
  saved: [],
  loaded: false,
  /** The saved filters couldn't be read, the last time they were asked for. */
  failed: false,
});

export async function loadFilters() {
  const { status, data } = await api('/api/filters');
  if (isOk(status)) Object.assign(filter, { saved: data.filters, loaded: true });
  filter.failed = !isOk(status);
}

/**
 * Save, rename or delete one filter: the service changes its own list and gives it back, with
 * what was saved elsewhere meanwhile.
 * @param {'save' | 'rename' | 'delete'} what @param {{ name: string, conds?: Cond[], to?: string }} body
 */
export async function changeFilter(what, body) {
  const result = await api(`/api/filters/${what}`, body);
  if (result.data?.filters) Object.assign(filter, { saved: result.data.filters, loaded: true, failed: false });
  return result;
}

const DAY = 86400000;
// Added, in the last so many minutes to weeks, or longer ago than that (George's rc.8
// findings, decision 0055).
export const UNITS = /** @type {const} */ ([
  ['minutes', 'Minutes', 60000],
  ['hours', 'Hours', 3600000],
  ['days', 'Days', DAY],
  ['weeks', 'Weeks', 7 * DAY],
]);
/** @param {number} amount @param {string} unit */
export const spanWords = (amount, unit) => `${amount} ${amount === 1 ? unit.replace(/s$/, '') : unit}`;
/** Filters saved before (decision 0053) chose among these. @type {Record<string, Cond>} */
const OLD_ADDED = {
  7: { field: 'added', how: 'last', amount: 7, unit: 'days' },
  30: { field: 'added', how: 'last', amount: 30, unit: 'days' },
  90: { field: 'added', how: 'last', amount: 90, unit: 'days' },
  older: { field: 'added', how: 'before', amount: 90, unit: 'days' },
};
/** An Added condition's spans, a filter saved before included. @param {Cond} c @returns {Cond[]} */
export const spans = (c) => (c.values?.length ? c.values.map((v) => OLD_ADDED[v]).filter(Boolean) : [c]);
/** @param {Album} a @param {Cond} c @param {Context} ctx */
function sinceTest(a, c, ctx) {
  return spans(c).some((one) => {
    const span = (one.amount ?? 0) * (UNITS.find(([id]) => id === one.unit)?.[2] ?? 0);
    const age = a.added ? ctx.now - Date.parse(a.added) : Infinity;
    return one.how === 'before' ? age > span : age <= span;
  });
}
/** @param {Cond} c */
const sinceWords = (c) => spans(c).map((one) => (one.how === 'before' ? `more than ${spanWords(one.amount ?? 0, one.unit ?? 'days')} ago` : `in the last ${spanWords(one.amount ?? 0, one.unit ?? 'days')}`)).join(' or ');
/** @param {string} x */
const low = (x) => (x ?? '').toLocaleLowerCase();
/** @param {string} folder */
const parent = (folder) => (folder.includes('/') ? folder.slice(0, folder.lastIndexOf('/')) : '');
/** @param {Album} a */
const readable = (a) => a.files - a.unreadable;
/** @param {Album} a */
const lyricsOn = (a) => (a.lyrics?.synced ?? 0) + (a.lyrics?.plain ?? 0);
/** @param {string} value @param {Cond} c */
const textTest = (value, c) => {
  const v = low(value);
  const t = low(c.text ?? '').trim();
  if (c.how === 'empty') return v === '';
  if (c.how === 'is') return v === t;
  if (c.how === 'not') return v !== t;
  return t.split(/\s+/).every((w) => v.includes(w));
};
/** @param {number | null | undefined} v @param {Cond} c */
const inRange = (v, c) => v != null && (c.from == null || v >= c.from) && (c.to == null || v <= c.to);

/** Chips fields: the album matches when any chosen value holds for it. @param {[string, string, (a: Album, ctx: Context) => boolean][]} list */
function chips(list) {
  return {
    kind: /** @type {const} */ ('chips'),
    /** @param {Album[]} albums @param {Context} ctx */
    options: (albums, ctx) => list.map(([value, label, has]) => ({ value, label, n: albums.filter((a) => has(a, ctx)).length })),
    /** @param {Album} a @param {Cond} c @param {Context} ctx */
    test: (a, c, ctx) => (c.values ?? []).some((v) => list.find(([value]) => value === v)?.[2](a, ctx) ?? false),
  };
}

const QUALITY = /** @type {Record<string, string>} */ ({ OGG: 'Ogg Vorbis', OPUS: 'Opus', AAC: 'AAC', ASF: 'WMA' });

/** A sample rate as people say it. @param {number} hz */
export const khz = (hz) => `${(hz / 1000).toLocaleString('en-GB', { maximumFractionDigits: 1 })} kHz`;
/** The order bit-rate bands are listed in. */
const BANDS = ['320 kbps', '256 kbps', '192 to 249 kbps', 'Under 192 kbps'];

/** Chips from the values an album's files have (decision 0056): an album counts under each.
 * @param {(a: Album) => (string | number)[] | undefined} of @param {(v: string) => string} [label]
 * @param {(x: string, y: string) => number} [order] */
function valued(of, label = (v) => v, order) {
  return {
    kind: /** @type {const} */ ('chips'),
    files: true,
    /** @param {Album[]} albums */
    options: (albums) => {
      /** @type {Map<string, number>} */
      const n = new Map();
      for (const a of albums) for (const v of new Set((of(a) ?? []).map(String))) n.set(v, (n.get(v) ?? 0) + 1);
      const sorted = [...n.entries()].sort(order ? (x, y) => order(x[0], y[0]) : (x, y) => y[1] - x[1] || textOrder(x[0], y[0]));
      return sorted.map(([value, count]) => ({ value, label: label(value), n: count }));
    },
    /** @param {Album} a @param {Cond} c */
    test: (a, c) => (c.values ?? []).some((v) => (of(a) ?? []).map(String).includes(v)),
  };
}

/** @type {Field[]} */
export const FIELDS = [
  { id: 'artist', label: 'Artist', kind: 'text', note: 'The album’s artist, as its tags give it.', test: (a, c) => textTest(a.artist, c) },
  { id: 'albumartist', label: 'Album artist', kind: 'text', note: 'The album artist tag itself; empty where the files have none.', test: (a, c) => textTest(a.albumartist ?? '', c) },
  { id: 'title', label: 'Album title', kind: 'text', note: 'The album’s title, as its tags give it, else its folder’s name.', test: (a, c) => textTest(a.title, c) },
  {
    id: 'genre',
    label: 'Genre',
    kind: 'chips',
    note: 'The genres the library’s tags name.',
    options: (albums) => {
      /** @type {Map<string, number>} */
      const n = new Map();
      for (const a of albums) n.set(a.genre ?? '', (n.get(a.genre ?? '') ?? 0) + 1);
      return [...n.entries()].sort((x, y) => y[1] - x[1] || textOrder(x[0], y[0])).map(([value, count]) => ({ value, label: value || 'No genre', n: count }));
    },
    test: (a, c) => (c.values ?? []).some((v) => low(v) === low(a.genre ?? '')),
  },
  {
    id: 'year',
    label: 'Year',
    kind: 'range',
    note: 'The album’s year, as its tags give it. Either end may stay empty.',
    test: (a, c) => (c.from == null && c.to == null ? a.year != null : inRange(a.year, c)) || ((c.values ?? []).includes('none') && a.year == null),
  },
  {
    id: 'folder',
    label: 'Folder',
    kind: 'folders',
    note: 'Folders of this library. A folder condition only finds albums in the library it was made in.',
    test: (a, c) => (c.values ?? []).some((p) => (c.inside ? a.folder.startsWith(p + '/') : parent(a.folder) === p)),
  },
  {
    id: 'format',
    label: 'Format',
    kind: 'chips',
    keepCase: true,
    note: 'An album with several formats counts under each, and under Mixed.',
    options: (albums) => {
      const all = [...new Set(albums.flatMap((a) => a.formats))].sort();
      return [...all.map((f) => ({ value: f, label: QUALITY[f] ?? f, n: albums.filter((a) => a.formats.includes(f)).length })), { value: 'mixed', label: 'Mixed', n: albums.filter((a) => a.formats.length > 1).length }];
    },
    test: (a, c) => (c.values ?? []).some((v) => (v === 'mixed' ? a.formats.length > 1 : a.formats.includes(v))),
  },
  {
    id: 'quality',
    label: 'Lossless or lossy',
    note: 'Hi-res: lossless with more than 16 bits or above 48 kHz.',
    files: true,
    ...chips([
      ['lossless', 'Lossless', (a) => a.quality === 'lossless' || a.quality === 'hi-res'],
      ['hi-res', 'Hi-res', (a) => a.quality === 'hi-res'],
      ['lossy', 'Lossy', (a) => a.quality === 'lossy'],
      ['mixed', 'Both in one album', (a) => a.quality === 'mixed'],
    ]),
  },
  { id: 'tracks', label: 'Number of tracks', kind: 'range', note: 'Files in the album’s folder.', test: (a, c) => inRange(a.files, c) },
  { id: 'rate', label: 'Sample rate', keepCase: true, note: 'An album whose tracks differ counts under each rate.', ...valued((a) => a.rates, (v) => khz(Number(v)), (x, y) => Number(x) - Number(y)) },
  { id: 'depth', label: 'Bit depth', keepCase: true, note: 'Of its lossless tracks.', ...valued((a) => a.depths, (v) => `${v}-bit`, (x, y) => Number(x) - Number(y)) },
  { id: 'bitrate', label: 'Bit rate', keepCase: true, note: 'Of its lossy tracks.', ...valued((a) => a.bands, (v) => v, (x, y) => BANDS.indexOf(x) - BANDS.indexOf(y)) },
  {
    id: 'tempo',
    label: 'Tempo',
    kind: 'range',
    note: 'In BPM: albums with a track in the range. Either end may stay empty.',
    files: true,
    test: (a, c) => (a.bpms ?? []).some((b) => inRange(b, c)),
  },
  { id: 'key', label: 'Key', keepCase: true, note: 'Albums with a track in the key.', ...valued((a) => a.keys) },
  { id: 'mood', label: 'Mood', note: 'Albums with a track of the mood.', ...valued((a) => a.moods) },
  {
    id: 'old',
    label: 'Old tags',
    note: 'Tags other programs left that no player uses. Known once the library has been checked again since this update.',
    files: true,
    ...chips([
      ['any', 'Any', (a) => !!a.old_read && (a.old ?? 0) > 0],
      ['none', 'None', (a) => !!a.old_read && (a.old ?? 0) === 0],
    ]),
  },
  { id: 'added', label: 'Added', kind: 'since', note: 'When the check first found the album.', test: sinceTest },
  {
    id: 'cover',
    label: 'Cover',
    note: 'Where the album’s front cover is.',
    ...chips([
      ['none', 'None', (a) => !a.cover_file && !a.embedded],
      ['folder', 'A folder image only', (a) => !!a.cover_file && !a.embedded],
      ['files', 'In the files only', (a) => !a.cover_file && !!a.embedded],
      ['both', 'Both', (a) => !!a.cover_file && !!a.embedded],
    ]),
  },
  {
    id: 'lyrics',
    label: 'Lyrics',
    note: 'None: no track has lyrics. Plain or synced: every track has them.',
    files: true,
    ...chips([
      ['none', 'None', (a) => !!a.read && lyricsOn(a) === 0],
      ['plain', 'Plain', (a) => !!a.read && lyricsOn(a) === readable(a) && (a.lyrics?.plain ?? 0) > 0],
      ['synced', 'Synced', (a) => !!a.read && (a.lyrics?.synced ?? 0) === readable(a)],
      ['some', 'Some tracks', (a) => !!a.read && lyricsOn(a) > 0 && lyricsOn(a) < readable(a)],
      // Tracks without lyrics, by where they stand (rc.10 findings): no voice, by the lyrics
      // look-up or the sound analysis; found but not written yet; looked up and not found.
      ['instrumental', 'Instrumental', (a) => (a.words?.instrumental ?? a.looked?.instrumental ?? 0) > 0],
      ['waiting', 'Found, not written yet', (a) => (a.words?.waiting ?? 0) > 0],
      ['notfound', 'Not found', (a) => (a.words?.notfound ?? 0) > 0],
      ['notlooked', 'Not looked up yet', (a) => !a.looked],
    ]),
  },
  {
    id: 'sound',
    label: 'Tempo, key, moods',
    note: 'From the sound analysis, or the files’ own tags.',
    files: true,
    ...chips([
      ['analysed', 'Analysed', (a) => a.analysed != null],
      ['not', 'Not analysed', (a) => a.analysed == null],
      ['nobpm', 'No tempo tag', (a) => !!a.read && (a.bpm ?? 0) < readable(a)],
      ['nokey', 'No key tag', (a) => !!a.read && (a.key ?? 0) < readable(a)],
      ['nomood', 'No moods', (a) => !!a.read && (a.mood ?? 0) === 0],
    ]),
  },
  {
    id: 'plays',
    label: 'Whether it plays',
    note: 'From loading, which plays a file’s first seconds and looks for its end, and from the Health check, which plays it whole.',
    ...chips([
      ['whole', 'Played from beginning to end', (a) => !!a.played],
      ['not', 'Not played through yet', (a) => !a.played],
      ['wrong', 'With files that don’t play', (a) => (a.wrong ?? 0) + a.unreadable > 0],
    ]),
  },
  {
    id: 'picture',
    label: 'Artist picture',
    note: 'The album artist’s picture, in its own folder; kept in the curator for an artist without one.',
    ...chips([
      // Each artist an album is credited to, when several (decision 0080; rc.20 findings).
      ['saved', 'Saved', (a, ctx) => creditedOf(a).some((c) => ctx.picture(c) === 'saved')],
      ['kept', 'Kept in the curator', (a, ctx) => creditedOf(a).some((c) => ctx.picture(c) === 'kept')],
      ['none', 'None', (a, ctx) => unpictured(a, ctx.picture).length > 0],
    ]),
  },
  {
    id: 'written',
    label: 'Changed by the curator',
    note: 'Albums whose changes the curator has written.',
    ...chips([
      ['yes', 'Yes', (a) => !!a.written],
      ['week', 'In the last 7 days', (a, ctx) => !!a.written && ctx.now - Date.parse(a.written) <= 7 * DAY],
      ['no', 'No', (a) => !a.written],
    ]),
  },
];

/** The health report's sections, each a field (a plugin's check too). @param {Context} ctx @returns {Field[]} */
export function healthFields(ctx) {
  return [...ctx.titles.entries()].map(([id, title]) => ({
    id: `health:${id}`,
    label: title,
    note: 'Albums the last health report lists in this section.',
    ...chips([
      ['listed', 'Listed', (a, c) => c.sections.get(id)?.has(a.folder) ?? false],
      ['not', 'Not listed', (a, c) => !(c.sections.get(id)?.has(a.folder) ?? false)],
    ]),
  }));
}

export const GROUPS = [
  ['The album', ['artist', 'albumartist', 'title', 'genre', 'year', 'folder', 'format', 'quality', 'tracks', 'added', 'old']],
  ['The sound', ['rate', 'depth', 'bitrate', 'tempo', 'key', 'mood']],
  ['What the curator did', ['cover', 'lyrics', 'sound', 'plays', 'picture', 'written']],
];

/** @param {string} id @param {Context} ctx */
export const field = (id, ctx) => FIELDS.find((f) => f.id === id) ?? healthFields(ctx).find((f) => f.id === id);

/** The albums every condition holds for. @param {Album[]} albums @param {Cond[]} conds @param {Context} ctx */
export function applied(albums, conds, ctx) {
  const tests = conds.map((c) => ({ c, f: field(c.field, ctx) })).filter((t) => t.f);
  return tests.length ? albums.filter((a) => tests.every(({ c, f }) => f?.test(a, c, ctx))) : albums;
}

/** How a condition reads on its chip: its field, then its values. @param {Cond} c @param {Context} ctx @param {Album[]} albums */
export function describe(c, ctx, albums) {
  const f = field(c.field, ctx);
  if (!f) return { label: c.field, value: 'no longer known' };
  if (f.kind === 'text') {
    const how = /** @type {Record<string, string>} */ ({ contains: 'contains', is: 'is', not: 'is not', empty: 'is empty' })[c.how ?? 'contains'] ?? 'contains';
    return { label: f.label, value: c.how === 'empty' ? how : `${how} “${c.text ?? ''}”` };
  }
  if (f.kind === 'range') {
    const span = c.from != null && c.to != null ? `${c.from} to ${c.to}` : c.from != null ? `from ${c.from}` : c.to != null ? `up to ${c.to}` : '';
    const none = (c.values ?? []).includes('none') ? (f.id === 'year' ? 'no year' : '') : '';
    return { label: f.label, value: [span, none].filter(Boolean).join(' or ') || 'any' };
  }
  if (f.kind === 'folders') return { label: f.label, value: `in ${(c.values ?? []).map((p) => p + '/').join(' or ')}${c.inside ? ', and inside' : ''}` };
  if (f.kind === 'since') return { label: f.label, value: sinceWords(c) };
  const labels = f.options?.(albums, ctx) ?? [];
  const value = (c.values ?? []).map((v) => labels.find((o) => o.value === v)?.label ?? v).join(' or ');
  // Keys, rates and formats keep their case: Am is not am, kHz not khz.
  return { label: f.label, value: f.keepCase ? value : value.toLocaleLowerCase() };
}

/** Every folder holding albums, with how many albums are in it or below it. @param {Album[]} albums */
export function folderOptions(albums) {
  /** @type {Map<string, { here: number, below: number }>} */
  const n = new Map();
  for (const a of albums) {
    let p = parent(a.folder);
    let direct = true;
    while (p) {
      const e = n.get(p) ?? { here: 0, below: 0 };
      if (direct) e.here += 1;
      e.below += 1;
      n.set(p, e);
      direct = false;
      p = parent(p);
    }
  }
  return [...n.entries()].sort((x, y) => textOrder(x[0], y[0])).map(([path, e]) => ({ path, ...e }));
}

/** Two condition lists alike, for telling a saved filter from a changed one. @param {Cond[]} x @param {Cond[]} y */
export const same = (x, y) => JSON.stringify(x) === JSON.stringify(y);
