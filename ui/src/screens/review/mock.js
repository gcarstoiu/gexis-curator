// SPDX-License-Identifier: GPL-3.0-or-later
// Mock data and the matching helpers of design/screens/Main.dc.html (review layout A).

/** @type {(n: number | null, tag: string, pos: number, title: string, len: string, rel: string, fp?: string) => {n: number | null, tag: string, pos: number, title: string, len: string, rel: string, fp: string}} */
const R = (n, tag, pos, title, len, rel, fp) => ({ n, tag, pos, title, len, rel, fp: fp || 'match' });
const SPRING = 'Concerto no. 1 in E major, op. 8, RV 269, “La primavera”: ';
const SUMMER = 'Concerto no. 2 in G minor, op. 8, RV 315, “L’estate”: ';
const AUTUMN = 'Concerto no. 3 in F major, op. 8, RV 293, “L’autunno”: ';
const WINTER = 'Concerto no. 4 in F minor, op. 8, RV 297, “L’inverno”: ';
const KM = [['Winding Road', '2:26'], ['Age of Feminine', '4:25'], ['Story of Me', '4:54'], ['Yesterday', '2:59'], ['Raja', '3:23'], ['Please Remember', '4:12'], ['Hawk', '1:06'], ['Internal Trouble', '5:59'], ['Marchin', '0:48'], ['Struggle', '4:34'], ['412', '1:08']];
const VIV = ['Spring Mvt 1 Allegro', 'Spring Mvt 2 Largo', 'Spring Mvt 3 Allegro pastorale', 'Summer Mvt 1 Allegro non molto', 'Summer Mvt 2 Adagio', 'Summer Mvt 3 Presto', 'Autumn Mvt 1 Allegro', 'Autumn Mvt 2 Adagio molto', 'Autumn Mvt 3 Allegro', 'Winter Mvt 1 Allegro non molto', 'Winter Mvt 2 Largo', 'Winter Mvt 3 Allegro'];
const VLEN = ['3:35', '2:52', '4:14', '5:02', '1:48', '2:39', '5:04', '2:33', '3:21', '3:29', '2:12', '3:28'];
const VREL = ['3:35', '2:51', '4:14', '5:02', '1:47', '2:38', '5:04', '2:32', '3:21', '3:28', '2:12', '3:27'];
const VSHORT = ['Spring: I. Allegro', 'Spring: II. Largo', 'Spring: III. Allegro', 'Summer: I. Allegro non molto', 'Summer: II. Adagio', 'Summer: III. Presto', 'Autumn: I. Allegro', 'Autumn: II. Adagio molto', 'Autumn: III. Allegro', 'Winter: I. Allegro non molto', 'Winter: II. Largo', 'Winter: III. Allegro'];
const VLONG = [SPRING + 'I. Allegro', SPRING + 'II. Largo', SPRING + 'III. Allegro', SUMMER + 'I. Allegro non molto', SUMMER + 'II. Adagio', SUMMER + 'III. Presto', AUTUMN + 'I. Allegro', AUTUMN + 'II. Adagio molto', AUTUMN + 'III. Allegro', WINTER + 'I. Allegro non molto', WINTER + 'II. Largo', WINTER + 'III. Allegro'];
const VARTIST = 'Antonio Vivaldi; John Harrison, Wichita State University Chamber Players, Robert Turizziani';

export const ALBUMS = [
  { id: 'kellee', artist: 'Kellee Maize', title: 'Age of Feminine', nfiles: 11, fmt: 'MP3', why: 'Two editions within 0.002', warn: true,
    note: 'The 2014 edition is a little closer by distance, but it has the same recordings in another order: taking it would renumber 8 files. Fingerprints put every file at its own number on the 2007 release. Seven title tags name another track of the album; the fingerprints, not the tags, decide which recording each file holds.',
    cands: [
      { id: '721b133a', title: 'Age of Feminine', artist: 'Kellee Maize', date: '2014-07-27', country: 'Worldwide', tracks: 11, dist: 0.1462, diffs: ['track titles or lengths', 'year'],
        rows: [R(1, 'Winding Road', 4, 'Winding Road', '2:26', '2:26'), R(2, 'Age of Feminine', 2, 'Age of Feminine', '4:25', '4:25'), R(3, 'Story of Me', 3, 'Story of Me', '4:54', '4:54'), R(4, 'Yesterday', 5, 'Raja', '2:59', '2:59'), R(5, 'Raja', 1, 'Yesterday', '3:23', '3:23'), R(6, 'Please Remember', 6, 'Struggle', '4:12', '4:12'), R(7, 'Hawk', 11, 'Please Remember', '1:06', '1:06'), R(8, 'Internal Trouble', 7, 'Hawk', '5:59', '5:59'), R(9, 'Marchin', 8, 'Internal Trouble', '0:48', '0:48'), R(10, 'Struggle', 9, 'Marchin’', '4:34', '4:34'), R(11, '412', 10, 'Four One Two (412)', '1:08', '1:08')] },
      { id: 'a1aa577f', title: 'Age of Feminine', artist: 'Kellee Maize', date: '2007-06-29', country: 'United States', tracks: 11, dist: 0.1473, diffs: ['track titles or lengths', 'year'],
        rows: ['Winding Road', 'Age of Feminine', 'Story of Me', 'Raja', 'Yesterday', 'Struggle', 'Please Remember', 'Hawk', 'Internal Trouble', 'Marchin', '412'].map((t, i) => R(i + 1, KM[i][0], i + 1, t, KM[i][1], KM[i][1])) },
      { id: '75db6b44', title: 'Owl Time', artist: 'Kellee Maize', date: '2012-12-18', country: 'Worldwide', tracks: 11, dist: 0.431, diffs: ['album title', 'track titles or lengths'], rows: [] }
    ] },
  { id: 'geom', artist: 'Lalo', title: '.geom', nfiles: 5, fmt: 'MP3', why: 'Tags disagree with fingerprints', warn: true,
    note: 'Files 03 and 04 hold each other’s audio: their tags and names say LFNoise0 and BrownNoise, their fingerprints and lengths say the reverse. Applying this match moves them to the right track numbers.',
    files: ['01.mp3', '02.mp3', '03.mp3', '04.mp3', '05.mp3'],
    cands: [
      { id: '45375198', title: '.geom', artist: 'Lalo', date: '2008-09-10', country: 'Worldwide', tracks: 5, dist: 0.0495, diffs: ['track titles or lengths'],
        rows: [R(1, 'Crackle.ar', 1, 'Crackle', '7:14', '7:13'), R(2, 'Dust.ar', 2, 'Dusrt', '3:38', '3:37'), R(3, 'LFNoise0.ar', 4, 'BrownNoise', '3:49', '3:48'), R(4, 'BrownNoise.ar', 3, 'LFNoise0', '3:39', '3:38'), R(5, 'LFCLipNoise.ar', 5, 'LFClipNoise', '5:20', '5:19')] },
      { id: '0f7bf595', title: 'Geom', artist: 'Lalo', date: '2015-10-28', country: 'Worldwide', tracks: 5, dist: 0.4648, diffs: ['album title', 'track titles or lengths'], rows: [] }
    ] },
  { id: 'hydra', artist: 'Hydra feat. Stereorent', title: 'Improvisions', nfiles: 6, fmt: 'MP3', why: 'Every title tag reads tmp', warn: false,
    note: 'The files carry no artist or album tag, and every title tag reads “tmp”. The file names and the fingerprints agree with this release.',
    files: ['hr090_improvisions_01_on.mp3', 'hr090_improvisions_02_ion.mp3', 'hr090_improvisions_03_sion.mp3', 'hr090_improvisions_04_visions.mp3', 'hr090_improvisions_05_provisions.mp3', 'hr090_improvisions_06_improvisions.mp3'],
    cands: [
      { id: 'c96cf646', title: 'Improvisions', artist: 'Hydra feat. Stereorent', date: '2016', country: 'Worldwide', tracks: 6, dist: 0.55, diffs: ['artist', 'album title', 'track titles'],
        rows: [['On', '3:27'], ['Ion', '2:55'], ['Sion', '3:24'], ['Visions', '3:11'], ['Provisions', '3:47'], ['Improvisions', '15:38']].map((t, i) => R(i + 1, 'tmp', i + 1, t[0], t[1], t[1])) },
      { id: '2137b946', title: 'Electroclash Compilation', artist: 'Various Artists', date: '2004-03-15', country: 'Germany', tracks: 6, dist: 0.6661, diffs: ['artist', 'album title', 'track titles or lengths'], rows: [] }
    ] },
  { id: 'electro', artist: 'Electro Outlet', title: 'Urban Life', nfiles: 4, fmt: 'MP3', why: 'No tags', warn: false,
    note: 'The files have no tags at all. The match comes from the fingerprints, the file names and the lengths.',
    files: ['1- Electro Outlet - Urban Life (original version).mp3', '2- Electro Outlet - Urban Life (Gameboy version by Neotericz).mp3', '3- Electro Outlet - Urban Life (01b vocal remix).mp3', '4- Electro Outlet - Obsolete life.mp3'],
    cands: [
      { id: '4b9bf0be', title: 'Urban Life', artist: 'Electro Outlet', date: '2021-01-12', country: 'Worldwide', tracks: 4, dist: 0.5893, diffs: ['artist', 'album title', 'track titles'],
        rows: [R(null, '', 1, 'Urban Life (original version)', '4:14', '4:14'), R(null, '', 2, 'Urban Life (Gameboy version by Neotericz)', '3:29', '3:29'), R(null, '', 3, 'Urban Life (01b vocal remix)', '5:28', '5:28'), R(null, '', 4, 'Obsolete Life', '3:27', '3:27')] }
    ] },
  { id: 'vivaldi', artist: VARTIST, title: 'Vivaldi: The Four Seasons', nfiles: 12, fmt: 'MP3', why: 'Two releases, same recordings', warn: false,
    note: 'Both releases hold the same twelve recordings in the same order, so either is right. They differ in titles: the 2011 release spells out each concerto in full.',
    files: VIV.map((t, i) => 'John_Harrison_with_the_Wichita_State_University_Chamber_Players_-_' + String(i + 1).padStart(2, '0') + '_-_' + t.replace(/ /g, '_') + '.mp3'),
    cands: [
      { id: '502b3ce8', title: 'The Four Seasons', artist: VARTIST, date: '2000-02-06', country: 'Worldwide', tracks: 12, dist: 0.1329, diffs: ['artist', 'album title', 'year', 'track titles'], rows: VIV.map((t, i) => R(i + 1, t, i + 1, VSHORT[i], VLEN[i], VREL[i])) },
      { id: '19e2190e', title: 'Vivaldi: The Four Seasons', artist: VARTIST, date: '2011-11-03', country: 'Worldwide', tracks: 12, dist: 0.2783, diffs: ['year', 'track titles'], rows: VIV.map((t, i) => R(i + 1, t, i + 1, VLONG[i], VLEN[i], VREL[i])) }
    ] },
  { id: 'fahy', artist: 'Tom Fahy', title: '5 Minutes to Midnight', nfiles: 10, fmt: 'MP3', why: 'MusicBrainz busy · retry pending', warn: true, busy: true,
    note: 'Not matched yet. MusicBrainz refused all 280 requests for this album as busy, so there are no candidates to compare. It is retried in the next pass, or now.',
    cands: [] }
];

/** @param {string | null | undefined} s */
const norm = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
/** @param {string} a @param {string} b */
export const same = (a, b) => { const x = norm(a), y = norm(b); return !!x && !!y && (x.includes(y) || y.includes(x)); };

/** @param {unknown} album @param {{ rows: { fp: string, n: number | null, pos: number }[] }} c */
export function judge(album, c) {
  const fpOn = c.rows.filter((r) => r.fp === 'match').length;
  const moved = c.rows.filter((r) => r.n != null && r.pos !== r.n).length;
  return { fpOn, moved };
}
/** @param {{ cands: { dist: number, rows: { fp: string, n: number | null, pos: number }[] }[] }} album */
export function bestIndex(album) {
  let best = -1;
  /** @type {number[]} */
  let key = [];
  album.cands.forEach((c, i) => {
    const j = judge(album, c);
    const k = [j.fpOn, -j.moved, -c.dist];
    if (best < 0 || k[0] > key[0] || (k[0] === key[0] && (k[1] > key[1] || (k[1] === key[1] && k[2] > key[2])))) { best = i; key = k; }
  });
  return best;
}
