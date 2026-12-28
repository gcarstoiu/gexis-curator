// SPDX-License-Identifier: GPL-3.0-or-later
// Sort out (decision 0128): what becomes of each song of a folder of loose tracks, from what the
// curator offers (sorting.py's show) and what the user chose. Nothing is asked again meanwhile;
// with nothing chosen it comes to what choosing.by_default does, and the two are to agree.

/** @typedef {import('./loose.svelte.js').Way} Way */
/** A song: of, the album it is taken to be from, and own, its own album where that is a compilation. to: where it would go
 *  as a single track; song: the same number for two files of one song.
 * @typedef {{ file: string, title: string | null, artist: string | null, year: number | null, how: 'sound' | 'id' | 'tags' | 'found', score: number | null, unsure: boolean, of: string, own: string | null, to: { albums: string | null, artist: string | null }, song: number }} Song */
/** @typedef {{ release: string, date: string, country: string, media: string, says: string, tracks: number, files: string[], tagged: boolean }} Edition */
/** @typedef {{ title: string, artist: string, year: number | null, kinds: string[], editions: Edition[] }} Album */
/** @typedef {{ folder: string, release: string, title: string | null, artist: string | null, year: number | null, tracks: { file: string, track: number, disc: number }[] }} Home */
/** same: files of songs that went before; aside: those set aside as damaged; joins: whether what is kept together joins a
 *  collection there is already; ends: whether the rest can be left where it is for good.
 * @typedef {{ folder: string, name: string, joins: boolean, way: Way, ask: boolean, limits: { files: number, share: number, sure: number }, songs: Song[], albums: Record<string, Album>, compilations: { album: string, files: string[], own: boolean }[], homes: Home[], unknown: string[], aside: number, same: number, went: number, ends: boolean, lands: 'move' | 'copy' | null }} Plan */
/** What the user chose; what isn't in it is as it is to begin with.
 * @typedef {{ ticks: Record<string, boolean>, edition: Record<string, string>, own: Record<string, boolean>, sure: Record<string, boolean>, way: Way, each: Record<string, Way | 'stay'>, along: Record<string, boolean>, without: string[] }} Chosen */
/** An album in the list: its songs, whether it is ticked, whether it can give them back to their own albums, and does, and the edition chosen.
 * @typedef {{ key: string, album: Album, songs: Song[], on: boolean, switches: boolean, own: boolean, edition: Edition | null, has: number, of: number }} Row */

/** @param {Way} way @returns {Chosen} */
export const nothingYet = (way) => ({ ticks: {}, edition: {}, own: {}, sure: {}, way, each: {}, along: {}, without: [] });

/** One file of each song: a second one doesn't make an album fuller. @param {Song[]} songs @returns {Set<string>} */
const once = (songs) => {
  const seen = new Set();
  return new Set(songs.filter((s) => !seen.has(s.song) && seen.add(s.song)).map((s) => s.file));
};
/** How much of an edition these songs are. @param {Edition} e @param {Song[]} songs */
export function onIt(e, songs) {
  const files = once(songs);
  return e.files.reduce((sum, f) => sum + (files.has(f) ? 1 : 0), 0);
}

/** Of an album's many editions, the few to show first: the best of each number of tracks, as that
 *  is what tells them apart by the songs; then the best of the others.
 *  @param {Edition[]} editions @param {number} most */
export function brief(editions, most) {
  if (editions.length <= most) return editions;
  const lengths = new Set();
  const first = editions.filter((e) => !lengths.has(e.tracks) && lengths.add(e.tracks)).slice(0, most);
  const more = editions.filter((e) => !first.includes(e)).slice(0, most - first.length);
  return editions.filter((e) => first.includes(e) || more.includes(e));
}

/** Whose loose tracks a song goes with, by artist: its album's artist, or its own where that is by several.
 *  @param {Song} s @param {Album} album */
export const whose = (s, album) => (album.artist && album.artist !== 'Various Artists' ? album.artist : (s.artist ?? ''));

/** @param {Plan} plan @param {Chosen} chosen */
export function sortedOut(plan, chosen) {
  const homes = plan.homes.filter((h) => !chosen.without.includes(h.folder));
  const homeFiles = new Set(homes.flatMap((h) => h.tracks.map((t) => t.file)));
  // Those that are to go somewhere; one that is unsure once it is ticked.
  const live = plan.songs.filter((s) => !homeFiles.has(s.file) && (!s.unsure || chosen.sure[s.file]));
  /** The album each is taken to be from now. @type {Map<string, string>} */
  const at = new Map(live.map((s) => [s.file, s.of]));

  /** @type {Row[]} */
  const rows = [];
  /** The songs of albums of their own, and the edition each goes to; null while that isn't chosen. @type {Map<string, string | null>} */
  const apart = new Map();
  /** An album in the list. @param {string} key @param {Song[]} songs @param {{ own: boolean } | null} other */
  function list(key, songs, other) {
    const album = plan.albums[key];
    const few = once(songs).size < plan.limits.files;
    const enough = !few && album.editions.some((e) => onIt(e, songs) >= e.tracks * plan.limits.share);
    const on = chosen.ticks[key] ?? enough;
    const edition = album.editions.length === 1 ? album.editions[0] : (album.editions.find((e) => e.release === chosen.edition[key]) ?? null);
    const shown = edition ?? album.editions[0];
    const own = !!other?.own;
    if (songs.length) rows.push({ key, album, songs, on, switches: !!other, own, edition, has: shown ? onIt(shown, songs) : 0, of: shown?.tracks ?? 0 });
    if (on && !own) for (const s of songs) if (!edition || edition.files.includes(s.file)) apart.set(s.file, edition?.release ?? null);
  }
  for (const c of plan.compilations) {
    const its = new Set(c.files);
    const songs = live.filter((s) => its.has(s.file));
    const own = chosen.own[c.album] ?? c.own;
    if (own) for (const s of songs) at.set(s.file, s.own ?? s.of);
    list(c.album, songs, { own });
  }
  const offered = new Set(plan.compilations.map((c) => c.album));
  /** @type {Map<string, Song[]>} */
  const groups = new Map();
  for (const s of live) {
    const key = /** @type {string} */ (at.get(s.file));
    if (apart.has(s.file) || offered.has(key)) continue;
    const some = groups.get(key);
    if (some) some.push(s);
    else groups.set(key, [s]);
  }
  for (const [key, songs] of groups) if (once(songs).size >= plan.limits.files) list(key, songs, null);

  const singles = live.filter((s) => !apart.has(s.file)).map((s) => ({ ...s, album: /** @type {string} */ (at.get(s.file)), goes: chosen.each[s.file] ?? chosen.way }));
  // Of two files that would get one name the second stays (arranging.arranged): the same song on
  // the same album, or by the same artist, in the same format.
  const taken = new Set();
  /** @param {string} where @param {Song} s @param {string | number} what */
  const free = (where, s, what = s.song) => {
    const name = `${where}|${what}|${s.file.slice(s.file.lastIndexOf('.'))}`.toLowerCase();
    return !taken.has(name) && !!taken.add(name);
  };
  /** @type {Set<string>} */
  const doubles = new Set();
  /** @type {Map<string, string[]>} */
  const albums = new Map();
  /** @type {Map<string, string>} */
  const albumOf = new Map(Object.entries(plan.albums).flatMap(([key, a]) => a.editions.map((e) => [e.release, key])));
  const byFile = new Map(live.map((s) => [s.file, s]));
  for (const [file, release] of apart) {
    const s = byFile.get(file);
    if (!release || !s) continue;
    if (free(`album ${albumOf.get(release)}`, s)) albums.set(release, [...(albums.get(release) ?? []), file]);
    else doubles.add(file);
  }
  for (const s of singles) if (s.goes === 'albums' && !free(`album ${s.album}`, s)) doubles.add(s.file);
  for (const s of singles) if (s.goes === 'artist' && !free(`artist ${whose(s, plan.albums[s.album])}`, s, s.title ?? s.file)) doubles.add(s.file);

  const along = plan.unknown.filter((f) => chosen.along[f]);
  const going = singles.filter((s) => s.goes !== 'stay' && !doubles.has(s.file));
  const inAlbums = [...albums.values()].reduce((sum, files) => sum + files.length, 0);
  return {
    homes,
    homeFiles,
    rows,
    singles,
    going,
    along,
    doubles,
    waiting: rows.filter((r) => r.on && !r.own && !r.edition),
    inAlbums,
    nAlbums: albums.size,
    /** How many songs are written, and how many stay, by why. */
    goes: homeFiles.size + inAlbums + going.length + along.length,
    left: singles.filter((s) => s.goes === 'stay').length,
    unsure: plan.songs.filter((s) => s.unsure && !chosen.sure[s.file] && !homeFiles.has(s.file)).length,
    unknown: plan.unknown.length - along.length,
    /** What is sent to be written. */
    body: {
      albums: [...albums].map(([release, files]) => ({ release, files })),
      singles: Object.fromEntries(going.map((s) => [s.file, { way: s.goes, album: s.album }])),
      along,
      stay: singles.filter((s) => s.goes === 'stay').map((s) => s.file),
      homes: homes.map((h) => h.folder),
    },
  };
}
