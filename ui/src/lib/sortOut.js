// SPDX-License-Identifier: GPL-3.0-or-later
// Sort out (decision 0128): what becomes of each song of a folder of loose tracks, from what the
// curator offers (sorting.py's show) and what the user chose. Nothing is asked again meanwhile;
// choosing.by_default is what stands here until something is chosen.

/** @typedef {import('./loose.svelte.js').Way} Way */
/** A song: of, the album it is taken to be from, and own, its own album where that is a compilation. to: where it would go; twice: whether it would stay instead, as the same track as another.
 * @typedef {{ file: string, title: string | null, artist: string | null, year: number | null, how: 'sound' | 'id' | 'tags' | 'found', score: number | null, unsure: boolean, of: string, own: string | null, to: { albums: string | null, artist: string | null }, twice: { albums: boolean, artist: boolean } }} Song */
/** @typedef {{ release: string, date: string, country: string, media: string, says: string, tracks: number, files: string[], tagged: boolean }} Edition */
/** @typedef {{ title: string, artist: string, year: number | null, kinds: string[], first: string, editions: Edition[] }} Album */
/** @typedef {{ folder: string, release: string, title: string | null, artist: string | null, year: number | null, tracks: { file: string, track: number, disc: number }[] }} Home */
/** @typedef {{ folder: string, name: string, way: Way, ask: boolean, limits: { files: number, share: number, sure: number }, songs: Song[], albums: Record<string, Album>, compilations: { album: string, files: string[], own: boolean }[], homes: Home[], unknown: string[], aside: number, went: number, lands: 'move' | 'copy' | null }} Plan */
/** What the user chose; what isn't in it is as it is to begin with.
 * @typedef {{ ticks: Record<string, boolean>, edition: Record<string, string>, own: Record<string, boolean>, sure: Record<string, boolean>, way: Way, each: Record<string, Way | 'stay'>, along: Record<string, boolean>, without: string[] }} Chosen */
/** An album in the list: its songs, whether it is ticked, whether it can give them back to their own albums, and does, and the edition chosen.
 * @typedef {{ key: string, album: Album, songs: Song[], on: boolean, switches: boolean, own: boolean, edition: Edition | null, has: number, of: number }} Row */

/** @param {Way} way @returns {Chosen} */
export const nothingYet = (way) => ({ ticks: {}, edition: {}, own: {}, sure: {}, way, each: {}, along: {}, without: [] });

/** How much of an edition these files are. @param {Edition} e @param {Set<string>} files */
const on = (e, files) => e.files.reduce((sum, f) => sum + (files.has(f) ? 1 : 0), 0);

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

/** @param {Plan} plan @param {Chosen} chosen */
export function sortedOut(plan, chosen) {
  const homes = plan.homes.filter((h) => !chosen.without.includes(h.folder));
  const homeFiles = new Set(homes.flatMap((h) => h.tracks.map((t) => t.file)));
  // Those that are to go somewhere; one that is unsure once it is ticked.
  const live = plan.songs.filter((s) => !homeFiles.has(s.file) && (!s.unsure || chosen.sure[s.file]));

  /** Whether an album is ticked: as the user left it, else by how much of it is here. @param {string} key @param {Song[]} songs */
  const ticked = (key, songs) => {
    if (key in chosen.ticks) return chosen.ticks[key];
    const files = new Set(songs.filter((s) => !s.twice.albums).map((s) => s.file));
    return files.size >= plan.limits.files && plan.albums[key].editions.some((e) => on(e, files) >= e.tracks * plan.limits.share);
  };

  /** Each song's album now. @type {Map<string, string>} */
  const at = new Map(live.map((s) => [s.file, s.of]));
  /** @type {Map<string, { on: boolean, own: boolean, songs: Song[] }>} */
  const switches = new Map();
  for (const c of plan.compilations) {
    const its = new Set(c.files);
    const songs = live.filter((s) => its.has(s.file));
    const own = chosen.own[c.album] ?? c.own;
    const is = ticked(c.album, songs);
    switches.set(c.album, { on: is, own, songs });
    if (own) for (const s of songs) at.set(s.file, s.own ?? s.of);
    else if (is) for (const s of songs) at.set(s.file, c.album);
  }

  /** @type {Map<string, Song[]>} */
  const groups = new Map();
  for (const s of live) {
    const key = /** @type {string} */ (at.get(s.file));
    const some = groups.get(key);
    if (some) some.push(s);
    else groups.set(key, [s]);
  }

  /** @type {Row[]} */
  const rows = [];
  /** Where each song of an album of its own goes: its edition; null while that isn't chosen. @type {Map<string, string | null>} */
  const apart = new Map();
  /** Those that stay as another is the same track of that album. @type {Set<string>} */
  const doubles = new Set();
  const listed = new Set([...switches.keys(), ...[...groups].filter(([, songs]) => songs.filter((s) => !s.twice.albums).length >= plan.limits.files).map(([key]) => key)]);
  for (const key of listed) {
    const album = plan.albums[key];
    const given = switches.get(key);
    const songs = given ? given.songs : (groups.get(key) ?? []);
    const files = new Set(songs.filter((s) => !s.twice.albums).map((s) => s.file));
    const is = given ? given.on : ticked(key, songs);
    const own = !!given?.own;
    const one = album.editions.length === 1 ? album.editions[0] : (album.editions.find((e) => e.release === chosen.edition[key]) ?? null);
    const shown = one ?? album.editions[0];
    if (songs.length) rows.push({ key, album, songs, on: is, switches: !!given, own, edition: one, has: shown ? on(shown, files) : 0, of: shown?.tracks ?? 0 });
    if (is && !own) for (const s of songs) if (!one || one.files.includes(s.file)) (one && s.twice.albums ? doubles.add(s.file) : apart.set(s.file, one?.release ?? null));
  }

  const singles = live.filter((s) => !apart.has(s.file) && !doubles.has(s.file)).map((s) => ({ ...s, album: /** @type {string} */ (at.get(s.file)), goes: chosen.each[s.file] ?? chosen.way }));
  const along = plan.unknown.filter((f) => chosen.along[f]);
  /** @type {Map<string, string[]>} */
  const albums = new Map();
  for (const [file, release] of apart) if (release) albums.set(release, [...(albums.get(release) ?? []), file]);
  /** Whether a single song stays as another goes there already. @param {typeof singles[number]} s */
  const twice = (s) => (s.goes === 'albums' || s.goes === 'artist') && s.twice[s.goes];
  const going = singles.filter((s) => s.goes !== 'stay' && !twice(s));
  const waiting = rows.filter((r) => r.on && !r.own && !r.edition && r.songs.length);
  const inAlbums = [...apart.values()].filter(Boolean).length;
  return {
    homes,
    homeFiles,
    rows,
    singles,
    going,
    along,
    waiting,
    inAlbums,
    nAlbums: albums.size,
    /** How many songs are written, and how many stay. */
    goes: homeFiles.size + inAlbums + going.length + along.length,
    waits: [...apart.values()].filter((r) => !r).length,
    left: singles.filter((s) => s.goes === 'stay').length,
    twice: doubles.size + singles.filter(twice).length,
    isTwice: twice,
    unsure: plan.songs.filter((s) => s.unsure && !chosen.sure[s.file]).length,
    unknown: plan.unknown.length - along.length,
    /** What is sent to be written. */
    body: {
      albums: [...albums].map(([release, files]) => ({ release, files })),
      singles: Object.fromEntries(going.map((s) => [s.file, { way: s.goes, album: s.album }])),
      along,
      homes: homes.map((h) => h.folder),
    },
  };
}
