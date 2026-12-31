// SPDX-License-Identifier: GPL-3.0-or-later
// Every tag shown and editable (Phase 14, decision 0042; design/screens/EveryTag.dc.html,
// canvas version 100): the fields, by mediafile's names, as Edit groups and labels them.

/** The album's own fields at the top of Edit. */
export const TOP = /** @type {const} */ (['album', 'albumartist', 'year', 'genre']);
/** The release, for the whole album. `date` and `original` are each a year, month and day. */
export const RELEASE = /** @type {const} */ (['label', 'catalognum', 'barcode', 'date', 'original', 'country', 'media', 'albumtype', 'albumstatus', 'language', 'script', 'albumdisambig', 'asin']);
/** Written on every track. */
export const MORE = /** @type {const} */ (['albumartist_sort', 'grouping', 'comments', 'copyright', 'url']);
/** Every album-wide field as the service takes it. */
export const ALBUM = [
  'album', 'albumartist', 'year', 'month', 'day', 'genre', 'original_year', 'original_month', 'original_day',
  'label', 'catalognum', 'barcode', 'country', 'media', 'albumtype', 'albumstatus', 'language', 'script',
  'albumdisambig', 'asin', 'comp', 'albumartist_sort', 'grouping', 'comments', 'copyright', 'url',
];
/** Each track's fields in its row, and once opened. */
export const ROW = /** @type {const} */ (['disc', 'track', 'title', 'artist']);
export const TRACK_MORE = /** @type {const} */ (['artist_sort', 'tracktotal', 'disctotal', 'composer', 'composer_sort', 'lyricist', 'arranger', 'disctitle', 'subtitle', 'bpm', 'initial_key', 'mood', 'isrc', 'lyrics']);
export const TRACK = [...ROW, ...TRACK_MORE];
/** Numbers, typed with the number keyboard. */
export const NUMBERS = ['year', 'month', 'day', 'original_year', 'original_month', 'original_day', 'track', 'tracktotal', 'disc', 'disctotal', 'bpm'];

export const LABELS = /** @type {Record<string, string>} */ ({
  album: 'Album',
  albumartist: 'Album artist',
  year: 'Year',
  genre: 'Genre',
  label: 'Label',
  catalognum: 'Catalogue number',
  barcode: 'Barcode',
  date: 'Release date',
  original: 'First released',
  country: 'Country',
  media: 'Format',
  albumtype: 'Release type',
  albumstatus: 'Status',
  language: 'Language',
  script: 'Script',
  albumdisambig: 'Disambiguation',
  asin: 'ASIN',
  albumartist_sort: 'Album artist, for sorting',
  grouping: 'Grouping',
  comments: 'Comments',
  copyright: 'Copyright',
  url: 'Web address',
  disc: 'Disc',
  track: 'No.',
  title: 'Title',
  artist: 'Artist',
  artist_sort: 'Artist, for sorting',
  tracktotal: 'Tracks on the disc',
  disctotal: 'Discs',
  composer: 'Composer',
  composer_sort: 'Composer, for sorting',
  lyricist: 'Lyricist',
  arranger: 'Arranger',
  disctitle: 'Disc title',
  subtitle: 'Subtitle',
  bpm: 'BPM',
  initial_key: 'Key',
  mood: 'Mood',
  isrc: 'ISRC',
  lyrics: 'Lyrics',
});
/** Fields that take a whole row of the grid. */
export const WIDE = ['album', 'albumartist', 'label', 'albumdisambig', 'albumartist_sort', 'grouping', 'comments', 'copyright', 'url', 'artist_sort', 'composer', 'composer_sort', 'lyrics'];

/** A date as typed: 2012, 2012-05 or 2012-05-04; else null. @param {string} text */
export function parseDate(text) {
  const m = /^\s*(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?\s*$/.exec(text);
  if (!m) return null;
  const [y, mo, d] = [m[1], m[2] ?? '', m[3] ?? ''];
  if ((mo && (+mo < 1 || +mo > 12)) || (d && (+d < 1 || +d > 31))) return null;
  return { year: String(+y), month: mo ? String(+mo) : '', day: d ? String(+d) : '' };
}
/** @param {string} y @param {string} m @param {string} d */
export function showDate(y, m, d) {
  if (!y) return '';
  return [y, m && m.padStart(2, '0'), m && d && d.padStart(2, '0')].filter(Boolean).join('-');
}

/** The fields a naming template uses. @param {string} template */
export const usedBy = (template) => [...template.matchAll(/%(\w+)%/g)].map((m) => m[1]);

/** A length as people say it, minutes:seconds, rounded once to the second: 239.7 s is 4:00,
 *  never 3:60. '' where there is none. @param {number | null | undefined} seconds */
export function mmss(seconds) {
  if (!seconds || !(seconds > 0)) return '';
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** What a file's audio is, in one line. @param {Record<string, any>} a */
export function audioLine(a) {
  const length = mmss(a.length);
  return [
    a.format,
    length,
    a.bitrate ? `${Math.round(a.bitrate / 1000)} kbps` : '',
    a.samplerate ? `${a.samplerate / 1000} kHz` : '',
    a.bitdepth ? `${a.bitdepth} bit` : '',
    a.channels ? `${a.channels} ${a.channels === 1 ? 'channel' : 'channels'}` : '',
    a.size ? `${(a.size / 1e6).toFixed(1)} MB` : '',
  ].filter(Boolean).join(' · ');
}

/** Loudness values, in one line, or ''. @param {Record<string, any>} t */
export function loudnessLine(t) {
  const db = (/** @type {number} */ v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)} dB`;
  const parts = [];
  if (t.rg_track_gain !== undefined) parts.push(`ReplayGain track ${db(t.rg_track_gain)}${t.rg_track_peak !== undefined ? `, peak ${(+t.rg_track_peak).toFixed(3)}` : ''}`);
  if (t.rg_album_gain !== undefined) parts.push(`album ${db(t.rg_album_gain)}`);
  if (t.r128_track_gain !== undefined) parts.push(`R128 track ${t.r128_track_gain}`);
  if (t.r128_album_gain !== undefined) parts.push(`R128 album ${t.r128_album_gain}`);
  return parts.join(' · ');
}

/** What a file's tags hold that can't be shown: said as it is, and left as it is. @param {string[] | undefined} fields */
export function unshownLine(fields) {
  const names = [...new Set((fields ?? []).map((f) => (LABELS[f] ?? f).toLocaleLowerCase()))];
  if (!names.length) return '';
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
  const said = list.charAt(0).toLocaleUpperCase() + list.slice(1);
  return `${said} can’t be shown: kept as ${names.length > 1 ? 'they are' : 'it is'}.`;
}

/** The one value every file shares, else null (and whether they differ). @param {Record<string, any>[]} all @param {string} field */
export function shared(all, field) {
  const values = [...new Set(all.map((t) => (t[field] === undefined || t[field] === null ? '' : String(t[field]))))];
  return { value: values.length === 1 ? values[0] : '', mixed: values.length > 1 };
}

/**
 * The release as the Library page shows it, from every file's tags: what all of them share.
 * @param {{ tags?: Record<string, any> }[]} files
 * @param {(code: string) => string} region
 */
export function releaseFacts(files, region) {
  const all = files.filter((f) => f.tags).map((f) => /** @type {Record<string, any>} */ (f.tags));
  const one = (/** @type {string} */ k) => (all.length ? shared(all, k).value : '');
  const date = showDate(one('year'), one('month'), one('day'));
  const first = showDate(one('original_year'), one('original_month'), one('original_day'));
  const facts = [
    ['Label', one('label')],
    ['Catalogue no.', one('catalognum')],
    ['Released', [date, one('country') ? region(one('country')) : ''].filter(Boolean).join(' · ')],
    ['First released', first && first !== date ? first : ''],
    ['Format', [one('media'), one('albumtype'), one('albumstatus')].filter(Boolean).join(' · ')],
    ['Barcode', one('barcode')],
    ['Disambiguation', one('albumdisambig')],
  ].filter(([, v]) => v);
  return { facts, release: one('mb_albumid') };
}
