// SPDX-License-Identifier: GPL-3.0-or-later
// A library's folder and file names (ph-first-release): the default, the rules the service
// applies (matching.template_fault) and an example from the test sample.

// The same as the service's default (proposals.py).
export const TEMPLATE = '%albumartist%/%year% - %album%/%track% %title%';
const ALBUM = ['albumartist', 'album', 'year', 'original_year', 'albumtype', 'label', 'country'];
const FILE = ['artist', 'title', 'track', 'tracktotal', 'disc', 'disctotal'];
export const CHIPS = ['albumartist', 'album', 'year', 'original_year', 'disc', 'track', 'title', 'artist'];
// A track of the test sample: Star, track 1 of Galaxy Sleep by AAGSF, whose 7 files are in
// tests/sample/answers.json; the year as the approved design shows it. Fields the sample
// doesn't settle show their name.
const SONG = /** @type {Record<string, string>} */ ({
  albumartist: 'AAGSF',
  artist: 'AAGSF',
  album: 'Galaxy Sleep',
  year: '2009',
  original_year: '2009',
  albumtype: 'Album type',
  label: 'Label',
  country: 'Country',
  disc: '01',
  disctotal: '1',
  track: '01',
  tracktotal: '7',
  title: 'Star',
});

/** Why a template can't be used, in words, or ''. @param {string} t */
export function fault(t) {
  if (!t.trim() || t.startsWith('/') || t.includes('//')) return `Give the names a pattern, such as ${TEMPLATE}.`;
  const used = [...t.matchAll(/%(\w+)%/g)].map((m) => m[1]);
  const unknown = used.find((f) => !ALBUM.includes(f) && !FILE.includes(f));
  if (unknown) return `%${unknown}% isn’t a field the curator fills in.`;
  const parts = t.split('/');
  const wrong = [...parts.slice(0, -1).join('/').matchAll(/%(\w+)%/g)].map((m) => m[1]).find((f) => !ALBUM.includes(f));
  if (wrong) return `%${wrong}% differs between an album’s tracks, so it can’t name a folder: the album would be split.`;
  if (!/%(track|title)%/.test(parts[parts.length - 1])) return 'The file name needs %track% or %title%, so two tracks never get the same name.';
  return '';
}

/** What the template names the sample's first track. @param {string} t */
export const example = (t) => t.trim().replace(/%(\w+)%/g, (_, f) => SONG[f] ?? '') + '.mp3';

// matching._part's unsafe characters: replaced in each folder or file name.
const UNSAFE = /[\\/:*?"<>|\x00-\x1f]/g;
/** One folder or file name, as the service makes it. @param {string} text @param {string} fallback */
function part(text, fallback) {
  const clean = text.replace(UNSAFE, '_').replace(/^[ \-.]+|[ \-.]+$/g, '');
  return clean || fallback;
}

/**
 * Where a file goes by the naming template, as the service works it out
 * (matching.path_for): %field% replaced, track and disc in two digits, and the disc before
 * the track on albums of several discs.
 * @param {string} template @param {Record<string, any>} fields @param {string} extension
 */
export function pathFor(template, fields, extension) {
  // On several discs, each numbered from 1, the file name starts with the disc (rc.9 findings).
  const several = !template.includes('%disc%') && (Number(fields.disctotal) > 1 || Number(fields.disc) > 1);
  return (
    template
      .split('/')
      .map((piece) =>
        part(
          piece.replace(/%(\w+)%/g, (_, name) => {
            const raw = fields[name];
            if (name === 'track' && raw && several) return `${Number(fields.disc) || 1}-${String(Number(raw)).padStart(2, '0')}`;
            if ((name === 'track' || name === 'disc') && raw) return String(Number(raw)).padStart(2, '0');
            return raw === null || raw === undefined || raw === '' || raw === 0 ? '' : String(raw);
          }),
          'Unknown',
        ),
      )
      .join('/') + extension
  );
}

/** The fields names are made from (matching.NAMING). */
export const NAMING = [...ALBUM, ...FILE];
