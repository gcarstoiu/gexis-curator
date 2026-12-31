// SPDX-License-Identifier: GPL-3.0-or-later
// Artist pictures and biographies (Phase 15, decision 0044): every album artist of the
// library, what was found for it, and the look-ups and writes, from the service.
import { api, isOk, tagged } from './api.js';
import { single } from './paced.js';
import { current } from './library.svelte.js';
import { loadProfiles, profileQuery } from './profiles.svelte.js';

/**
 * @typedef {{ staged: string, source: string, page: string, author: string, licence: string, width?: number, height?: number }} Found
 * @typedef {{ text?: string, source: string, page: string, licence: string }} Bio The list has it without its text.
 * @typedef {{ name: string, own: boolean }} First The picture in an artist's folder players look for first, and whether it is the user's.
 * @typedef {{ mbid: string, name: string, folder: string | null, albums: string[], shared?: string[], shown?: string[], wrote?: string[],
 *   has: string[], own?: string[], first?: First | null, id: number | null,
 *   state: string | null, error?: string, detail: { facts?: Record<string, string>, picture?: Found, background?: Found,
 *   bio?: Bio, bios?: Bio[], written?: { name: string, sha256: string }[], written_in?: string | null, former?: { name: string, folder: string }[],
 *   replaced?: { name: string, folder: string }[], skipped?: string[],
 *   write_error?: string | null, changed_since?: string[], waiting?: Topic[] } | null,
 *   ways?: { name: string, albums: number, known: boolean, apart: string }[] }} Artist
 * @typedef {{ id: string, name: string }} Credited One of an album's artists: its MusicBrainz artist, where its files name one, and its name in them.
 * @typedef {{ release: string, credits: { mbid: string, name: string }[], shown: string, picked: boolean,
 *   written: { name: string, mbid: string }[] }} Shared
 * @typedef {'picture' | 'background' | 'bio'} Topic
 */

/** What can wait to be written for an artist, each on its own (decision 0064). */
export const TOPICS = /** @type {Topic[]} */ (['picture', 'background', 'bio']);
/** The files each writes into the artist's folder. */
export const TOPIC_FILES = /** @type {Record<Topic, string[]>} */ ({ picture: ['folder.jpg', 'artist.jpg'], background: ['fanart.jpg'], bio: ['artist.nfo'] });

/** What of an artist still waits to be written: its own list, or every topic found while
 * it waits, for one kept before decision 0064. @param {Artist} a */
export function waitingOf(a) {
  const d = a.detail ?? {};
  if (d.waiting) return TOPICS.filter((t) => d.waiting?.includes(t) && d[t]);
  return a.state === 'found' ? TOPICS.filter((t) => d[t]) : [];
}

// The rows as they came, replaced whole and never changed one by one: following each field of
// each of thousands of rows cost more than showing them (decision 0094).
let list = $state.raw(/** @type {Artist[]} */ ([]));
export const artists = $state({
  /** The library the list is of, once one was read. @type {number | null} */
  library: null,
  /** The list couldn't be read, the last time it was asked for. */
  failed: false,
  get list() {
    return list;
  },
  set list(rows) {
    list = rows;
  },
  /** Albums credited to several artists, by folder, with the one shown with each (decision 0080). @type {Record<string, Shared>} */
  albums: {},
});

const ask = tagged();
export const loadArtists = single(async () => {
  const library = current();
  if (!library) return;
  const listed = await ask(`/api/libraries/${library.id}/artists`, artists.library === library.id);
  if (isOk(listed.status)) {
    artists.list = listed.data.artists;
    artists.albums = listed.data.albums ?? {};
    artists.library = library.id;
  }
  artists.failed = !listed.same && !isOk(listed.status);
});

/** The request, then the list read again without waiting for it: on a large library the
 * list takes a while, and a sheet waiting for it looked stuck (rc.9 findings).
 * @param {string} path @param {any} [body] */
async function act(path, body = {}) {
  const { status, data } = await api(path, body);
  loadArtists();
  return { status, data };
}

/** One artist as listed, with its biographies' text, the user's own pictures in its folder (own),
 * and the one players look for first there. @param {string} mbid @returns {Promise<Artist | null>} */
export async function loadArtist(mbid) {
  const { status, data } = await api(`/api/libraries/${current()?.id}/artists/one?${new URLSearchParams({ mbid })}`);
  return isOk(status) ? data.artist : null;
}

/** run: the job of an Artist pictures run, to put back only what it wrote. @param {number[]} [ids] @param {number} [run] */
export const putBackArtists = (ids, run) => act(`/api/libraries/${current()?.id}/artists/put-back`, { ...(ids ? { artists: ids } : {}), ...(run ? { run } : {}) });
/** The artist shown with an album credited to several (decision 0080). @param {string} folder @param {string} mbid */
export const pickAlbumArtist = (folder, mbid) => act(`/api/libraries/${current()?.id}/album/artist`, { folder, mbid });
/** One way to write an artist's name on all of its albums (rc.30 findings). @param {string} mbid @param {string} name */
export const writeOneName = (mbid, name) => act(`/api/libraries/${current()?.id}/artists/name`, { mbid, name });
/** The biography shown for an artist, among those found (decision 0080), or found for another looked for in its place (0112). @param {string} mbid @param {string} source @param {string} [as] */
export const pickBio = (mbid, source, as) => act(`/api/libraries/${current()?.id}/artists/bio`, { mbid, source, ...(as ? { as } : {}) });

/** @param {string} name */
const low = (name) => (name ?? '').toLocaleLowerCase();

/** Who an album credits: by its MusicBrainz artist, which is one whatever its albums' tags
 *  write (rc.30 findings), else by name, in any of the ways they write it.
 * @param {Artist[]} rows @returns {(c: Credited) => Artist | null} */
export function whoIn(rows) {
  const byId = new Map(rows.map((a) => [a.mbid, a]));
  /** @type {Map<string, Artist>} */
  const byName = new Map();
  for (const a of rows) for (const n of [a.name, ...(a.ways ?? []).map((w) => w.name)]) if (n && !byName.has(low(n))) byName.set(low(n), a);
  return (c) => byId.get(c.id) ?? byName.get(low(c.name)) ?? null;
}

/**
 * An artist's picture, as Library's filters and actions read it (decisions 0053, 0080):
 * 'saved' in its folder, 'kept' in the curator for one without a folder of its own (0107), or
 * 'none'. @param {(c: Credited) => Artist | null} whoOf
 */
export const pictureIn = (whoOf) => (/** @type {Credited} */ c) => {
  const who = whoOf(c);
  if (!who) return 'none';
  if (who.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg')) return 'saved';
  return who.detail?.picture && ['kept', 'written', 'writing'].includes(who.state ?? '') ? 'kept' : 'none';
};

/** The artists an album is credited to, in order, when several (decision 0080). @param {string} folder */
export const creditsOf = (folder) => artists.albums[folder]?.credits ?? [];

/** The album artists an album is credited to: each, when several (decision 0080), else its
 * album artist. @param {{ artist?: string, albumartists?: string[], mbartist?: string, mbartists?: string[] }} a @param {string} [none] @returns {Credited[]} */
export function creditedOf(a, none = '') {
  const names = a.albumartists ?? [];
  if (names.length < 2) return [{ id: a.mbartist ?? '', name: a.artist || none }];
  const ids = a.mbartists?.length === names.length ? a.mbartists : [];
  return names.map((name, i) => ({ id: ids[i] ?? '', name }));
}
/** What tells one credited artist from another. @param {Credited} c @param {(c: Credited) => Artist | null} [whoOf] */
export const keyOf = (c, whoOf) => whoOf?.(c)?.mbid || c.id || `~${low(c.name)}`;

/** Credited to nobody in particular, so to no artist a picture could be found of: MusicBrainz's
 * Various Artists. @param {{ artist?: string, mbartist?: string }} a */
export const byVarious = (a) => a.mbartist === '89ad4ac3-39f7-470e-963a-56509c546377' || a.artist === 'Various Artists';

/** The artists an album is credited to who have no picture yet: each, when several (decision
 * 0080). @param {{ artist?: string, albumartists?: string[], mbartist?: string, mbartists?: string[] }} a @param {(c: Credited) => string} picture */
export const unpictured = (a, picture) => (byVarious(a) ? [] : creditedOf(a).filter((c) => !!c.name && picture(c) === 'none'));

/** The artists these albums are credited to who have no picture yet, each once, by name.
 * @param {{ artist?: string, albumartists?: string[], mbartist?: string, mbartists?: string[] }[]} albums */
export function unpicturedOf(albums) {
  const whoOf = whoIn(list);
  const picture = pictureIn(whoOf);
  return [...new Map(albums.flatMap((a) => unpictured(a, picture)).map((c) => [keyOf(c, whoOf), whoOf(c)?.name || c.name])).values()];
}

/** Initials for an artist without a picture (the Artists view, decision 0053). @param {string} name */
export const initials = (name) =>
  name
    .split(/\s+/)
    .filter((w) => w && !/^(the|a|an)$/i.test(w))
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toLocaleUpperCase() || '?';
const SHADES = ['#2f5566', '#6b4a7a', '#7a6a3a', '#3a6b5a', '#7a3f3a', '#3d4f7d', '#5d6b3a', '#46607a'];
/** The colour behind an artist's initials, the same each time. @param {string} name */
export const shade = (name) => SHADES[[...name].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7) % SHADES.length];

/** @param {Artist} a @param {'picture' | 'background'} [kind] */
export const pictureUrl = (a, kind = 'picture') => (a.id && a.detail?.[kind]?.staged ? `/api/artists/${a.id}/${kind}?v=${a.detail[kind].staged.slice(0, 8)}` : null);

/** The picture to show for an artist: the one a look-up found, else the one already in its
 * folder (the Library's Artists view, decision 0053). @param {Artist} a @param {boolean} [small] as a list shows it */
export function artistPicture(a, small = false) {
  const size = small ? '&size=small' : '';
  const found = pictureUrl(a);
  if (found) return found + size;
  const library = current();
  if (!library || !a.folder || !a.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg')) return null;
  return `/api/libraries/${library.id}/artists/folder-picture?${new URLSearchParams({ folder: a.folder })}${size}`;
}

/** An artist's release groups in MusicBrainz, without bootlegs: for its page.
 * @param {string} mbid
 * @returns {Promise<{ groups?: { id: string, title: string, year: string, type: string, secondary: string[] }[], total?: number, error?: string }>} */
export async function discography(mbid) {
  const library = current();
  if (!library) return { error: 'No library' };
  const { status, data } = await api(`/api/libraries/${library.id}/artists/discography?${new URLSearchParams({ mbid })}`);
  // Read a hundred at a time, one can come twice where MusicBrainz's list changed meanwhile.
  return isOk(status) ? { ...data, groups: [...new Map(data.groups.map((/** @type {{ id: string }} */ g) => [g.id, g])).values()] } : { error: data?.error ?? 'MusicBrainz couldn’t be asked' };
}

/** Who and what to credit, in one line. @param {Artist} a */
export function credits(a) {
  const d = a.detail ?? {};
  /** @param {Found | undefined} f */
  const by = (f) => (f ? [f.author, f.licence, f.source].filter(Boolean).join(', ') : '');
  return [
    d.picture ? `Picture: ${by(d.picture)}` : '',
    d.background ? `Background: ${by(d.background)}` : '',
    d.bio ? `Biography: ${[d.bio.source, d.bio.licence].filter(Boolean).join(', ')}` : '',
    'Facts: MusicBrainz',
  ].filter(Boolean).join(' · ');
}

/** The facts as one line. @param {Artist} a @param {number} albums how many it has in Library */
export function factsLine(a, albums) {
  const f = a.detail?.facts ?? {};
  const years = f.begin ? `${f.begin.slice(0, 4)} to ${f.end ? f.end.slice(0, 4) : 'now'}` : '';
  return [f.type, f.area, years, `${albums} ${albums === 1 ? 'album' : 'albums'} in this library`].filter(Boolean).join(' · ');
}

// The release types an artist's page lists (George's rc.8 findings, decision 0055): kept by
// the service for every library. MusicBrainz's spoken kinds share one choice.
export const PRIMARY = /** @type {const} */ ([['Album', 'Albums'], ['EP', 'EPs'], ['Single', 'Singles'], ['Broadcast', 'Broadcasts'], ['Other', 'Other']]);
/** @type {[string[], string][]} */
export const SECONDARY = [
  [['Live'], 'Live'],
  [['Compilation'], 'Compilations'],
  [['Soundtrack'], 'Soundtracks'],
  [['Remix'], 'Remixes'],
  [['DJ-mix'], 'DJ-mixes'],
  [['Mixtape/Street'], 'Mixtapes'],
  [['Demo'], 'Demos'],
  [['Spokenword', 'Interview', 'Audiobook', 'Audio drama'], 'Spoken word, interviews, audiobooks, audio drama'],
  [['Field recording'], 'Field recordings'],
];
/** @typedef {{ types: string[], extras: string[], unofficial: boolean }} ReleaseTypes */
export const releaseTypes = $state({ loaded: false, failed: false, /** @type {ReleaseTypes} */ chosen: { types: ['Album', 'EP'], extras: ['Live', 'Compilation'], unofficial: false } });

/** The shown library's profile's release types (decision 0070). */
export async function loadReleaseTypes() {
  const { status, data } = await api('/api/artists/release-types' + profileQuery(current()?.profile?.id));
  if (isOk(status)) Object.assign(releaseTypes, { chosen: /** @type {ReleaseTypes} */ (data), loaded: true });
  releaseTypes.failed = !isOk(status);
}

/** A profile's release types: the one given, else the shown library's. @param {ReleaseTypes} chosen @param {number} [profile] */
export async function keepReleaseTypes(chosen, profile = current()?.profile?.id) {
  const result = await api('/api/artists/release-types' + profileQuery(profile), chosen);
  if (!isOk(result.status)) return result;
  if (profile === current()?.profile?.id) releaseTypes.chosen = /** @type {ReleaseTypes} */ (result.data);
  await loadProfiles();
  return result;
}

const KNOWN = new Set(SECONDARY.flatMap(([ids]) => ids));
/** A release group shows when its type and each of its other kinds are chosen; one without a
 * type counts as Other, and a kind MusicBrainz adds later hides nothing.
 * @param {{ type: string, secondary: string[] }} g @param {ReleaseTypes} chosen */
export const listed = (g, chosen) => chosen.types.includes(g.type || 'Other') && g.secondary.every((x) => !KNOWN.has(x) || chosen.extras.includes(x));

/** How the chosen types read in Settings. @param {ReleaseTypes} chosen */
export function typesLine(chosen) {
  const words = [...PRIMARY.filter(([id]) => chosen.types.includes(id)).map(([, l]) => l), ...SECONDARY.filter(([ids]) => ids.every((x) => chosen.extras.includes(x))).map(([, l]) => l.toLocaleLowerCase())];
  if (chosen.unofficial) words.push('unofficial too');
  return words.length ? words.join(', ').replace(/^./, (c) => c.toLocaleUpperCase()) : 'None: only its albums in your library';
}
