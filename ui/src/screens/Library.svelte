<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Library page (design/screens/Library.dc.html, canvas version 82; decision 0040; named
     Library by George on 16 December 2026):
     every album of the library shown, by album, artist, genre, year or folder, as covers
     or a list, sorted, filtered and searched. A release and an artist each open on a page of
     their own, in the list's place (rc.23 findings; Find23.dc.html): what searches, sorts,
     filters or acts on the list, and New library, are on the list alone. Edit opens the
     editor; Select picks several to edit together or match again. Filters of saved conditions, the Artists view and an
     artist's page (Filters.dc.html, canvas version 127; decision 0053). Refresh, for all of it,
     the selected albums, one album or one artist (decision 0131). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { paced, follower } from '../lib/paced.js';
  import CheckSheet from './shared/CheckSheet.svelte';
  import ListWait from './shared/ListWait.svelte';
  import LoadingCard from './shared/LoadingCard.svelte';
  import MatchSheet from './shared/MatchSheet.svelte';
  import EmptyNotice from './shared/EmptyNotice.svelte';
  import { down } from '../lib/live.svelte.js';
  import EditSheet from './shared/EditSheet.svelte';
  import Held from './shared/Held.svelte';
  import BulkEditSheet from './shared/BulkEditSheet.svelte';
  import FindArtSheet from './shared/FindArtSheet.svelte';
  import { go, route, openHere, goBack, stayHere } from '../lib/router.svelte.js';
  import { say, failed } from '../lib/toast.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import { nameOrder, textOrder } from '../lib/sorting.js';
  import { lib, current, latestCheck, checkLibrary, checkSaid, when, newLibrary, loadReport, endedMark } from '../lib/library.svelte.js';
  import MovingCard from './library/MovingCard.svelte';
  import { sources, sourcesLost, loadMoving } from '../lib/moving.svelte.js';
  import { andList } from '../lib/players.svelte.js';
  import { match, region } from '../lib/matching.svelte.js';
  import { albums, loadAlbums, loadAlbum, loadTags, searchTracks, coverUrl, coverShown, coverMissed, status, hurtOf } from '../lib/albums.svelte.js';
  import { releaseFacts, LABELS, audioLine, loudnessLine, mmss, showDate, unshownLine } from '../lib/tags.js';
  import { shownLyrics } from '../lib/lyrics.svelte.js';
  import FilterBar from './library/FilterBar.svelte';
  import ActionPanel from './library/ActionPanel.svelte';
  import DuplicatesSheet from './library/DuplicatesSheet.svelte';
  import { copies, inLibrary, loadDuplicates } from '../lib/duplicates.svelte.js';
  import { standing, waiting } from '../lib/actions.js';
  import RunSheet from './library/RunSheet.svelte';
  import AlbumChanges from './shared/AlbumChanges.svelte';
  import AlbumArtists from './library/AlbumArtists.svelte';
  import NotWritten from './library/NotWritten.svelte';
  import { runs, sawRun, goesOn, ofRefresh } from '../lib/runs.svelte.js';
  import RefreshSheet from './library/RefreshSheet.svelte';
  import { refresh, findRefresh, unseen, over, news, percent } from '../lib/refresh.svelte.js';
  import { holdOnLibrary } from '../lib/jobs.svelte.js';
  import OneActionSheet from './library/OneActionSheet.svelte';
  import { COLOR, ACTIONS, icon, couldUse } from '../lib/actions.js';
  import { folded } from '../lib/search.js';
  import { lyrics, loadLyrics } from '../lib/lyrics.svelte.js';
  import ArtistGrid from './library/ArtistGrid.svelte';
  import ArtistPage from './library/ArtistPage.svelte';
  import { artists as artistInfo, loadArtists, creditsOf, creditedOf, keyOf, pictureIn, whoIn, byVarious } from '../lib/artists.svelte.js';
  import { filter, applied } from '../lib/filters.svelte.js';

  /** @typedef {import('../lib/albums.svelte.js').Album} Album */

  const VIEWS = /** @type {const} */ ([['albums', 'Albums'], ['artists', 'Artists'], ['genres', 'Genres'], ['years', 'Years'], ['folders', 'Folders']]);
  const SORTS = [['artist', 'Artist, then year'], ['album', 'Album title'], ['new', 'Newest first'], ['old', 'Oldest first'], ['added', 'Recently added']];
  const LAYOUT = 'curator.albums.layout';
  // How many albums show before "Show more": a library of thousands opens at once.
  const STEP = 240;

  const library = $derived(current());
  let q = $state('');
  /** @type {'albums' | 'artists' | 'genres' | 'years' | 'folders'} */
  let view = $state('albums');
  let sort = $state('artist');
  // A phone starts with the list, a wider screen with covers; the choice is kept.
  let layout = $state(localStorage.getItem(LAYOUT) ?? (matchMedia('(max-width: 640px)').matches ? 'list' : 'covers'));
  // What is open in the list's place: a release by its folder, or an artist (router).
  const sel = $derived(route.opened?.album ?? null);
  const artistOpen = $derived(route.opened?.artist ?? null);
  let picking = $state(false);
  // The folders ticked: looked up for every album shown, and replaced whole on each change.
  let picked = $state.raw(/** @type {ReadonlySet<string>} */ (new Set()));
  let cap = $state(STEP);
  let found = $state.raw(/** @type {Record<string, string>} */ ({}));
  /** @type {string[] | null} */
  let matching = $state(null);
  // Find a cover… for the album shown (decision 0063).
  let findingCover = $state(/** @type {Album | null} */ (null));
  // Find a picture… for the shown album's artist, and the album's other actions (0079).
  let findingPicture = $state(/** @type {{ name: string, mbid: string } | null} */ (null));
  let oneAct = $state(/** @type {{ action: 'rename' | 'clean' | 'sound' | 'lyrics' | 'health', album: Album } | null} */ (null));
  let asking = $state(false);
  /** @type {{ folder: string, browse: boolean, track?: string } | null} */
  let editing = $state(null);
  /** @type {string[] | null} */
  let together = $state(null);

  // Whether lyrics are looked up is each library's profile's.
  $effect(() => {
    void library?.id;
    untrack(loadLyrics);
  });
  // One of Library's actions for several albums, open (decision 0079).
  // An action's run for several albums, its sheet open (decision 0081): a new one with its
  // albums, or one already finding or ready.
  let acting = $state(/** @type {{ id: string, albums: Album[], run: string } | null} */ (null));
  // Those under way are in the row of actions; what ended and wasn't looked at is said here.
  const ended = $derived(runs().filter((r) => r.state === 'done'));
  // Refresh, its sheet open: with what it is to be over, or one going on or just ended.
  let refreshing = $state(/** @type {{ of: { scope: import('../lib/refresh.svelte.js').Scope, name: string } | null } | null} */ (null));
  const renewed = $derived(unseen());
  // The library's own, also one started elsewhere.
  const refreshJob = $derived(lib.jobs.find((j) => ofRefresh(j) && ['running', 'queued', 'paused'].includes(j.state) && String(j.library).split(':')[0] === String(library?.id))?.params?.refresh.group ?? '');
  $effect(() => {
    void library?.id;
    void refreshJob;
    untrack(findRefresh);
  });
  // Again when another library is shown, a check finishes, or a proposal changes.
  const check = $derived(latestCheck());
  // A cover written by hand shows once its job ends (decision 0064).
  const coversWritten = $derived(lib.facts.ended.covers);
  const reread = paced(
    () => {
      loadAlbums();
      loadDuplicates(dupes);
    },
    () => albums.list.length,
  );
  onMount(() => reread.stop);
  const asked = follower();
  $effect(() => {
    const due = asked(library?.id ?? null, lib.jobsLoaded ? `${check?.finished}|${coversWritten}` : null, match.mark);
    untrack(() => {
      if (due === 'now') {
        loadAlbums();
        loadDuplicates(dupes);
      } else if (due) reread.soon();
    });
  });
  // The list of the library shown is here; until then nothing is said about it.
  const here = $derived(albums.loaded && albums.library === library?.id);
  /** @type {number | null} */
  let shownId = null;
  $effect(() => {
    const id = library?.id ?? null;
    if (shownId !== null && id !== shownId) {
      untrack(() => {
        picked = new Set();
        picking = false;
        if (route.opened) stayHere(null);
      });
    }
    shownId = id;
  });
  // An album another screen asked for (the log's Open the album, decision 0061), once its library's albums are read.
  $effect(() => {
    const want = albums.open;
    if (!want || !library || !albums.loaded || albums.library !== library.id) return;
    untrack(() => {
      albums.open = null;
      // Always an album, or the reason why not.
      if (albums.list.some((a) => a.folder === want)) openHere({ album: want, from: 'Library' });
      else say('That album isn’t in the library now: it was renamed, moved or removed since.');
    });
  });
  // An action's sheet Home's To do asked for (decision 0083), for every album identified
  // that needs it, as Library's panel counts them, once they are read.
  $effect(() => {
    const id = albums.act;
    if (!id || !library || !albums.loaded || albums.library !== library.id) return;
    untrack(() => {
      albums.act = null;
      const s = standing(id, identified, needCtx, runs());
      acting = { id, albums: s.takes, run: s.run?.key ?? '' };
    });
  });
  // Track titles and file names are searched by the service, a moment after typing stops.
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  $effect(() => {
    const text = q;
    clearTimeout(timer);
    if (text.trim().length < 2) {
      found = {};
      return;
    }
    timer = setTimeout(async () => {
      const hits = await searchTracks(text);
      if (text === q) found = hits;
    }, 250);
  });
  $effect(() => {
    void q, view, sort, filter.conds;
    cap = STEP;
  });

  const want = $derived(folded(q.trim()));
  // Each album's words, once for each list: folding them all at every letter typed takes a while.
  const words = $derived(new Map(want ? albums.list.map((a) => [a, folded([a.title, a.artist, a.genre, a.folder].join('\n'))]) : []));
  /** Why an album matches the search: '' for its name, artist, genre or folder. @param {Album} a */
  function why(a) {
    if (!want) return '';
    if (words.get(a)?.includes(want)) return '';
    return found[a.folder] ?? null;
  }
  // Library holds the albums identified (decision 0079); Identify holds the rest.
  const identified = $derived(albums.list.filter((a) => (a.place ?? 'library') === 'library'));
  // Those ticked that are still there: what the panel counts and acts on.
  const ticked = $derived(identified.filter((a) => picked.has(a.folder)));
  const searched = $derived(identified.filter((a) => why(a) !== null));
  // The time Added is counted from, moved on once a minute while the page is open, so a
  // filter of the last few minutes keeps up (decision 0055).
  let clock = $state(Date.now());
  onMount(() => {
    const tick = setInterval(() => (clock = Date.now()), 60000);
    return () => clearInterval(tick);
  });
  // What the filters read beyond the album list: the health report's sections, and each
  // album artist's picture (decision 0053).
  const ctx = $derived.by(() => {
    /** @type {Map<string, Set<string>>} */
    const sections = new Map();
    /** @type {Map<string, string>} */
    const titles = new Map();
    for (const s of lib.report?.sections ?? []) {
      if (s.error) continue;
      titles.set(s.section, s.title);
      sections.set(s.section, new Set(s.findings.map((/** @type {{ album: string }} */ f) => f.album)));
    }
    return { sections, titles, picture: pictureIn(whoOf), now: clock };
  });
  // What Library's actions read of each album: the library's names, whether lyrics are on,
  // each artist's picture (decision 0079).
  const needCtx = $derived({ lyricsOn: lyrics.on, picture: ctx.picture, wait: waiting(library?.id) });
  /** @param {string} x @param {string} y */
  const text = (x, y) => (x === '' ? (y === '' ? 0 : 1) : y === '' ? -1 : nameOrder(x, y));
  const ORDER = /** @type {Record<string, (x: Album, y: Album) => number>} */ ({
    artist: (x, y) => text(x.artist, y.artist) || (x.year ?? 9999) - (y.year ?? 9999) || text(x.title, y.title),
    album: (x, y) => text(x.title, y.title),
    new: (x, y) => (y.year ?? -1) - (x.year ?? -1) || text(x.title, y.title),
    old: (x, y) => (x.year ?? 9999) - (y.year ?? 9999) || text(x.title, y.title),
    added: (x, y) => textOrder(y.added ?? '', x.added ?? '') || text(x.title, y.title),
  });
  const shown = $derived([...applied(searched, filter.conds, ctx)].sort(ORDER[sort]));

  const KEY = /** @type {Record<string, (a: Album) => string>} */ ({
    artists: (a) => a.artist || 'No artist tag',
    genres: (a) => a.genre || 'No genre',
    years: (a) => (a.year ? `${Math.floor(a.year / 10) * 10}s` : 'No year'),
    // Folders (decision 0079): the albums by the folder holding theirs. How folders make
    // albums, and what each is identified as, is Identify's.
    folders: (a) => (a.folder.includes('/') ? a.folder.slice(0, a.folder.lastIndexOf('/')) : library?.name ?? ''),
  });
  // Identify, from a row of an album not identified yet.
  let matchingNew = $state(false);
  // The album artists' pictures and biographies (Phase 15, 0044): for the Artists view, an
  // artist's page and the Artist picture condition.
  $effect(() => {
    void library?.id;
    untrack(loadArtists);
  });
  const whoOf = $derived(whoIn(artistInfo.list));
  // The groups, cut to what shows before "Show more".
  const groups = $derived.by(() => {
    /** @type {{ head: string, items: Album[] }[]} */
    let all;
    if (view === 'artists') return [];
    if (view === 'albums') all = [{ head: '', items: shown }];
    else {
      /** @type {Map<string, Album[]>} */
      const map = new Map();
      for (const a of shown) {
        const k = KEY[view](a);
        if (!map.has(k)) map.set(k, []);
        map.get(k)?.push(a);
      }
      const last = (/** @type {string} */ k) => (k.startsWith('No ') ? 1 : 0);
      all = [...map.keys()]
        .sort((x, y) => last(x) - last(y) || (view === 'years' ? y.localeCompare(x) : nameOrder(x, y)))
        .map((k) => ({ head: k, items: /** @type {Album[]} */ (map.get(k)) }));
    }
    let left = cap;
    const out = [];
    for (const g of all) {
      if (left <= 0) break;
      out.push({ ...g, total: g.items.length, items: g.items.slice(0, left) });
      left -= g.items.length;
    }
    return out;
  });
  const more = $derived(Math.max(0, shown.length - cap));

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : (many ?? one + 's')}`;
  /** Its title, with which edition it is where another album has its folder's name (0108). @param {Album} a */
  function titled(a) {
    return a.edition ? `${a.title} (${a.edition})` : a.title;
  }
  /** @param {Album} a */
  function meta(a) {
    return [a.artist || (a.error ? '' : 'No artist tag'), a.year].filter(Boolean).join(' · ');
  }
  const artists = $derived(new Set(identified.filter((a) => a.artist && !byVarious(a)).flatMap((a) => creditedOf(a).map((c) => keyOf(c, whoOf)))).size);
  const checkedAt = $derived(check?.finished ?? lib.report?.created ?? null);
  const unchecked = $derived(here && albums.list.length === 0 && !checkedAt);
  // Where its albums come from another folder (decision 0092).
  const from = $derived(sources()[0] ?? null);
  const headline = $derived(
    [
      !here ? (library?.name ?? '') : identified.length ? `${count(identified.length, 'album')} by ${count(artists, 'artist')}` : from ? `no album in ${library?.folder} yet` : 'no album identified yet',
      !here ? '' : checkedAt ? `checked ${when(checkedAt)}` : lib.jobsLoaded ? 'not checked yet' : '',
    ]
      .filter(Boolean)
      .join(' · '),
  );

  // Releases Library holds in more than one folder (decision 0087): the tile's words, for the
  // albums it acts on, and the mark on their covers.
  let dupes = $state(false);
  const double = $derived(copies.library === library?.id ? inLibrary(copies.releases) : []);
  const doubled = $derived(new Map(double.flatMap((r) => r.copies.map((c) => [c.folder, r.copies.length > 2 ? 'In Library more than once' : 'In Library twice']))));
  const twice = $derived.by(() => {
    // Not read yet, or not readable: its sheet then reads them again.
    if (copies.library !== library?.id || !copies.loaded) return copies.failed ? { says: 'Couldn’t be read', short: 'not read', off: false, n: 0 } : { says: 'Reading…', short: '…', off: true, n: 0 };
    if (!copies.offered) return { says: `Not offered: ${{ readonly: 'its folder is read-only', watched: 'its albums move into its library' }[copies.reason] ?? 'its originals are never touched'}`, short: 'off', off: true, n: 0 };
    const on = new Set((picking ? ticked : shown).map((a) => a.folder));
    const here = double.filter((r) => r.copies.some((c) => on.has(c.folder)));
    const spare = here.reduce((n, r) => n + r.copies.filter((c) => c.among).length, 0);
    const kept = copies.kept.length;
    if (!here.length) return { says: kept ? `Each in one folder, apart from ${kept} you keep` : 'Each release in one folder', short: 'none', off: !kept, n: 0 };
    return { says: `${count(here.length, 'release')} ${here.some((r) => r.copies.length > 2) ? 'more than once' : 'twice'}${spare ? ` · ${count(spare, 'copy', 'copies')} to choose from` : ''}`, short: '', off: false, n: here.length };
  });
  // What the page goes by and couldn't read: said, with Try again, not taken for none.
  const lost = $derived(
    /** @type {[boolean, string, () => unknown][]} */ ([
      [copies.failed && !copies.loaded, 'the duplicates', () => loadDuplicates()],
      [artistInfo.failed && artistInfo.library !== library?.id, 'the artists’ pictures', loadArtists],
      [lyrics.failed && lyrics.library !== library?.id, 'whether lyrics are looked up', loadLyrics],
      [lib.reportFailed && !lib.report, 'the health report', loadReport],
      [sourcesLost(), 'what is still to come into the library', loadMoving],
    ]).filter(([is]) => is),
  );

  // The album open. One missing from the list is shown as it was while something works on the
  // library: a rename undone puts its files into folders that are read a moment later.
  let held = $state.raw(/** @type {Album | null} */ (null));
  const listed = $derived(sel === null ? null : (albums.list.find((a) => a.folder === sel) ?? null));
  const album = $derived(listed ?? (held !== null && held.folder === sel ? held : null));
  /** @type {Set<string>} */
  let folders = new Set();
  $effect(() => {
    if (listed) {
      const now = listed;
      folders = new Set(albums.list.map((a) => a.folder));
      untrack(() => (held = now));
      return;
    }
    if (sel === null || !here) return;
    // Renamed while it is open, it has another folder, one the list didn't have: it stays
    // open there. One that is gone gives its place back to the list, not to another copy.
    const was = untrack(() => held);
    const now = was ? albums.list.filter((a) => !folders.has(a.folder) && a.title === was.title && a.artist === was.artist && a.files === was.files) : [];
    if (now.length === 1) untrack(() => stayHere({ from: 'Library', ...route.opened, album: now[0].folder }));
    else if (was?.folder !== sel) untrack(() => stayHere(null));
    else {
      const folder = sel;
      untrack(() => lookedFor(folder));
    }
  });
  let looking = '';
  /** @param {string} folder */
  async function lookedFor(folder) {
    if (looking === folder) return;
    looking = folder;
    for (let i = 0; i < 6 && sel === folder && !listed; i++) {
      await new Promise((r) => setTimeout(r, 800));
      const busy = lib.jobs.some((j) => ['queued', 'running'].includes(j.state));
      if (sel !== folder || listed) break;
      await loadAlbums();
      if (!busy) break;
    }
    looking = '';
    if (sel === folder && !listed) stayHere(null);
  }
  // Its release, read from the files when it opens (Phase 14, decision 0042).
  let release = $state(/** @type {{ folder: string, facts: string[][], release: string, files: any[] } | null} */ (null));
  // The track opened in the album's panel: every tag and its lyrics (decision 0056).
  let openTrack = $state(/** @type {string | null} */ (null));
  // Its tracks, or their tags, couldn't be read the last time they were asked for.
  let tracksLost = $state(false);
  let tagsLost = $state(false);
  /** @param {string} folder */
  function readTracks(folder) {
    loadAlbum(folder).then((read) => {
      if (sel === folder) tracksLost = !read;
    });
  }
  /** @param {string} folder */
  function readTags(folder) {
    loadTags(folder).then((files) => {
      if (sel !== folder) return;
      if (files) release = { folder, files, ...releaseFacts(files, region) };
      tagsLost = !files;
    });
  }
  $effect(() => {
    const a = album;
    void a?.state;
    void down.back; // read again once the curator is back
    if (!a) return;
    untrack(() => {
      if (release?.folder !== a.folder) openTrack = null;
      tracksLost = tagsLost = false;
      readTracks(a.folder);
      readTags(a.folder);
    });
  });
  const detail = $derived(album ? (albums.details[album.folder] ?? null) : null);
  const said = $derived(album ? status(album) : null);
  /** @param {number | null} s */
  const minutes = (s) => (s ? `${Math.max(1, Math.round(s / 60))} min` : '');
  // Each track with its tempo, key, moods and lyrics, from its tags as read now (George's rc.9
  // findings, decision 0056); the index's until they are read.
  const read = $derived(release && album && release.folder === album.folder ? Object.fromEntries(release.files.map((f) => [f.name, f])) : {});
  /** @param {any} v */
  const list = (v) => (Array.isArray(v) ? v : v ? String(v).split(/;\s*/) : []).filter(Boolean);
  // A collection's tracks by their number; the files not recognised after them (0097).
  const inOrder = $derived.by(() => {
    const files = detail?.files ?? [];
    if (!album?.loose || !files.some((f) => f.of)) return files;
    return [...files.filter((f) => f.of).sort((a, b) => (a.tags.track ?? 0) - (b.tags.track ?? 0)), ...files.filter((f) => !f.of)];
  });
  const tracks = $derived(
    inOrder.map((f) => {
      const t = read[f.name]?.tags ?? null;
      return {
        name: f.name,
        num: f.tags.track ? String(f.tags.track) : '·',
        title: f.error ? `${f.name}: can’t be read` : (t?.title || f.tags.title || f.name),
        bad: !!f.error,
        len: mmss(f.length),
        bpm: t?.bpm ? String(t.bpm) : '',
        key: t?.initial_key ?? '',
        moods: list(t?.mood),
        // In a collection of loose tracks, whose each is and the album it is from (0097).
        whose: album?.loose ? [t?.artist || f.tags.artist, f.of ? `from ${f.of[0]}${f.of[1] ? ` (${f.of[1]})` : ''}` : ''].filter(Boolean).join(' · ') : '',
        lyrics: /** @type {string} */ (read[f.name]?.lyrics ?? ''),
        file: read[f.name] ?? null,
      };
    }),
  );
  const soundLine = $derived.by(() => {
    const files = Object.values(read).filter((f) => f.audio);
    if (!files.length) return { audio: '', more: '' };
    const one = (/** @type {(f: any) => any} */ get) => {
      const v = [...new Set(files.map(get).filter(Boolean))];
      return v.length === 1 ? v[0] : '';
    };
    const depth = one((f) => f.audio.bitdepth);
    const rate = one((f) => f.audio.samplerate);
    const kbps = Math.round(files.reduce((n, f) => n + (f.audio.bitrate ?? 0), 0) / files.length / 1000);
    const audio = [[...new Set(files.map((f) => f.audio.format))].join(', '), [depth ? `${depth}-bit` : '', rate ? `${rate / 1000} kHz` : ''].filter(Boolean).join(' / '), kbps ? `about ${kbps.toLocaleString('en-GB')} kbps` : ''].filter(Boolean).join(' · ');
    const bpms = tracks.map((t) => Number(t.bpm)).filter(Boolean);
    const moods = [...new Set(tracks.flatMap((t) => t.moods))];
    const synced = tracks.filter((t) => t.lyrics === 'synced').length;
    const plain = tracks.filter((t) => t.lyrics === 'plain').length;
    const more = [
      bpms.length ? (Math.min(...bpms) === Math.max(...bpms) ? `Tempo ${bpms[0]} BPM` : `Tempo ${Math.min(...bpms)} to ${Math.max(...bpms)} BPM`) : 'No tempo',
      moods.length ? `moods: ${moods.slice(0, 4).join(', ').toLowerCase()}` : 'no moods',
      synced + plain ? `lyrics on ${synced + plain} of ${tracks.length}${synced ? ` (${synced} synced)` : ''}` : 'no lyrics',
    ].join(' · ');
    return { audio, more };
  });
  const NAMED = /** @type {Record<string, string>} */ ({
    comp: 'Part of a compilation',
    artists: 'Artists',
    albumartists: 'Album artists',
    mb_trackid: 'MusicBrainz recording',
    mb_releasetrackid: 'MusicBrainz track',
    mb_albumid: 'MusicBrainz release',
    mb_releasegroupid: 'Release group',
    mb_artistid: 'MusicBrainz artist',
    mb_artistids: 'MusicBrainz artists',
    mb_albumartistid: 'MusicBrainz album artist',
    mb_albumartistids: 'MusicBrainz album artists',
    acoustid_id: 'AcoustID',
  });
  // Shown together: the dates as one, the loudness values on their own line.
  const TOGETHER = ['month', 'day', 'original_month', 'original_day', 'rg_track_gain', 'rg_track_peak', 'rg_album_gain', 'rg_album_peak', 'r128_track_gain', 'r128_album_gain'];
  /** Every tag a track has, labelled, for its opened row. @param {any} file */
  function everyTag(file) {
    const t = file?.tags ?? {};
    const shown = Object.entries(t)
      .filter(([k, v]) => k !== 'lyrics' && !TOGETHER.includes(k) && v !== null && v !== '' && !(Array.isArray(v) && !v.length))
      .map(([k, v]) => {
        if (k === 'year') return ['Released', showDate(String(v), String(t.month ?? ''), String(t.day ?? ''))];
        if (k === 'original_year') return ['First released', showDate(String(v), String(t.original_month ?? ''), String(t.original_day ?? ''))];
        if (k === 'comp') return [NAMED.comp, v ? 'Yes' : 'No'];
        return [LABELS[k] ?? NAMED[k] ?? k, Array.isArray(v) ? v.join('; ') : String(v)];
      });
    if (file?.audio) shown.push(['Audio', audioLine(file.audio)]);
    const loud = loudnessLine(t);
    if (loud) shown.push(['Loudness', loud]);
    const other = Object.keys(file?.other ?? {});
    if (other.length) shown.push(['Old tags', other.join(', ')]);
    return shown;
  }
  // The panel's buttons follow what matching made of the album.
  const actions = $derived.by(/** @returns {{ label: string, ico?: string, go: () => unknown }[]} */ () => {
    const a = album;
    if (!a) return [];
    const again = { label: a.matched || a.state ? 'Identify again' : 'Identify', go: () => (matching = [a.folder]) };
    const edit = { label: 'Edit', go: () => (editing = { folder: a.folder, browse: false }) };
    if (['working', 'editing', 'applying'].includes(a.state ?? '')) return [];
    // What was found for it waits in Identify (decision 0079).
    if (['sure', 'picked', 'review'].includes(a.state ?? '')) return [{ label: 'Open Identify', go: () => go('identify') }, edit];
    return [edit, again, { label: 'Refresh', ico: 'refresh', go: () => (refreshing = { of: { scope: { of: 'album', folders: [a.folder] }, name: a.title } }) }];
  });
  // For this album (decision 0079; IdentLibAC.dc.html): each action, what the album has of
  // it, and its button; each writes what it finds, and shows it (0107).
  const SAYS = /** @type {Record<string, [string, string, string]>} */ ({
    rename: ['Named differently from the library’s pattern', 'Named by the library’s pattern', 'Rename'],
    covers: ['No front cover yet', 'Has a front cover', 'Find a cover…'],
    clean: ['Old tags left by other programs', 'No old tags left', 'Clean up…'],
    sound: ['Not analysed yet', 'Analysed', 'Analyse'],
    lyrics: ['Not looked up yet', 'Looked up for every track', 'Find lyrics'],
    artists: ['has no picture yet', 'has a picture', 'Find a picture…'],
    health: ['Not played through yet', 'Every file played from beginning to end', 'Check it'],
  });
  const ownActs = $derived.by(() => {
    const a = album;
    if (!a) return [];
    const busy = ['working', 'editing', 'applying'].includes(a.state ?? '');
    // The artist whose picture goes with the album: for one credited to several, the one
    // shown with it (decision 0080), never the credit as a whole (rc.20 findings).
    const shared = artistInfo.albums[a.folder];
    const name = (shared && shared.credits.find((c) => c.mbid === shared.shown)?.name) || a.artist || '';
    const who = name ? whoOf({ id: (shared && shared.shown) || a.mbartist || '', name }) : null;
    const mbid = (shared && shared.shown) || who?.mbid || a.mbartist || '';
    const pictured = !!who && (who.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg') || !!who.detail?.picture);
    return ACTIONS.map(([id, label]) => {
      const miss = id === 'artists' && shared ? !pictured : couldUse(a, id, needCtx);
      let [no, yes, btn] = SAYS[id];
      let says = miss ? no : yes;
      /** @type {(() => void) | null} */
      let go = () => (oneAct = { action: /** @type {'rename' | 'clean' | 'sound' | 'lyrics' | 'health'} */ (id), album: a });
      if (id === 'rename' && miss && (a.discs ?? 0) > 1) says = `In ${a.discs} disc folders; Rename puts them in one`;
      else if (id === 'rename' && miss && (a.strays ?? 0) > 0) says = `${a.strays === 1 ? '1 of its tracks is' : `${a.strays} of its tracks are`} in another album’s folder; Rename brings ${a.strays === 1 ? 'it' : 'them'} here`;
      else if (id === 'rename' && miss && a.twice) says = 'Its folder holds this album twice; Rename puts the second copy in a folder beside it';
      else if (id === 'rename' && miss && (a.split ?? 0) > 0) says = 'Its folder holds another album too; Rename puts each in its own folder';
      else if (id === 'rename' && miss && a.unsure) says = 'Not known yet: the next check reads what its names are made of';
      else if (id === 'rename' && miss) says = a.to ? `${no}: its folder becomes ${a.to}${a.beside ? ' (…), beside another copy' : ''}` : 'Its folder has the pattern’s name, its files don’t all';
      else if (id === 'rename' && a.stays) says = `Can’t get the pattern’s names: ${a.stays}`;
      if (a.loose && id === 'rename') [says, go] = ['Loose tracks keep their folder and their file names', null];
      if (a.loose && id === 'covers' && !a.cover_file && !a.embedded) says = 'A collection has no cover of its own; you can choose one';
      if (id === 'health' && a.wrong) says = `${count(a.wrong, 'file')} ${a.wrong === 1 ? 'doesn’t' : 'don’t'} play${a.played ? '' : ', by the first look at it'}`;
      if (id === 'clean' && !a.old_read) says = 'Its old tags aren’t read yet';
      // A run under way has yet to come to it.
      const coming = !!a.asked?.includes(id) && goesOn(id);
      if (coming) says = 'Its turn comes in the run under way';
      if (id === 'covers') go = () => (findingCover = a);
      const wait = needCtx.wait[id] ?? '';
      if (id === 'lyrics' && !wait && !lyrics.on) [says, go] = ['Turned off in the library’s profile', null];
      else if (id === 'lyrics' && a.looked && a.looked.instrumental >= a.files) [says, go] = ['Instrumental: none needed', null];
      if (id === 'artists') {
        says = name ? `${name} ${miss ? no : yes}` : 'No artist tag';
        go = name && mbid ? () => (findingPicture = { name, mbid }) : null;
        if (byVarious(a)) [says, go] = ['Its tracks are by different artists', null];
        else if (name && !mbid) says = 'Its files name no MusicBrainz artist';
      }
      if (wait) [says, go] = [wait, null];
      return { id, label, says, done: (!miss || go === null) && !(id === 'health' && a.wrong) && !(id === 'rename' && a.stays), btn, go, off: busy || coming };
    });
  });
  const NAMES = /** @type {Record<string, string>} */ ({ ...Object.fromEntries(ACTIONS.map(([id, label]) => [id, label])), edit: 'Edit together', names: 'One name', tags: 'Titles, credits and dates' });

  /** The artist's page: the album's, or one of those it is credited to (decision 0080). @param {string} [name] */
  function byArtist(name) {
    if (!album) return;
    const c = creditedOf(album).find((x) => !name || x.name === name) ?? { id: '', name: name ?? album.artist };
    openHere({ artist: whoOf(c)?.name || c.name, id: c.id, from: album.title });
  }
  // Its files that don't play, with why (decision 0113).
  const silent = $derived((album ? (albums.details[album.folder]?.files ?? []) : []).filter((f) => f.wrong && !f.ignored));
  const credited = $derived(album ? creditsOf(album.folder) : []);
  const artist = $derived(artistOpen ? whoOf({ id: route.opened?.id ?? '', name: artistOpen }) : null);
  /** Select an artist's albums, from its page. @param {string[]} folders */
  function selectThese(folders) {
    // Its albums, under whatever name of its they are, and nothing else in the way.
    q = artist?.ways ? '' : (artistOpen ?? '');
    view = 'albums';
    picking = true;
    picked = new Set(folders);
    openHere(null);
  }

  /** @param {Album} a */
  function tap(a) {
    if (!picking) {
      openHere({ album: a.folder, from: 'Library' });
      return;
    }
    const now = new Set(picked);
    if (!now.delete(a.folder)) now.add(a.folder);
    picked = now;
  }
  const allShown = $derived(shown.length > 0 && shown.every((a) => picked.has(a.folder)));
  function toggleAll() {
    picked = new Set(allShown ? [] : shown.map((a) => a.folder));
  }
  function togglePicking() {
    picking = !picking;
    picked = new Set();
  }
  /** @param {string} id */
  function headSort(id) {
    sort = id === 'new' && sort === 'new' ? 'old' : id;
  }
  /** @param {string} value */
  function setLayout(value) {
    layout = value;
    localStorage.setItem(LAYOUT, value);
  }
  async function checkNow() {
    const check = await checkLibrary();
    if (check) say(checkSaid(check));
  }
</script>

{#snippet needsOf(/** @type {Album} */ a)}
  {@const list = ACTIONS.filter(([id]) => couldUse(a, id, needCtx))}
  {#if list.length}<span class="lb-needs">{#each list as [id, label, lacks] (id)}<span class="lb-need" style="background: {COLOR[id]}26;" title="{label}: {lacks}">{@html icon(id)}<span class="cq-visually-hidden">{label}: {lacks}</span></span>{/each}</span>{/if}
{/snippet}
{#snippet markOf(/** @type {Album} */ a)}
  {@const mark = hurtOf(a)}
  {#if mark}<span class="lb-tag {mark.cls}" title={mark.line}>{mark.tag}</span>{/if}
{/snippet}
{#snippet cover(/** @type {Album} */ a, /** @type {string} */ none)}
  {@const url = coverShown(a, true)}
  <span class="lb-cover {url ? '' : 'is-none'}"
    >{#if url}<img src={url} alt="" loading="lazy" onerror={() => coverMissed(a, true)} />{:else}{none}{/if}{#if picking}<span
        class="lb-pick {picked.has(a.folder) ? 'is-on' : ''}"
        aria-hidden="true"><span class="cq-check__box"></span></span
      >{:else if doubled.has(a.folder)}<span class="lb-twice" title={doubled.get(a.folder)}>{@html icon('dupes')}<span class="cq-visually-hidden">{doubled.get(a.folder)}</span></span>{/if}</span
  >
{/snippet}

<!-- A refresh going on, or ended and not looked at (decision 0131). -->
{#snippet refreshChip()}
  {#if renewed}
    <button type="button" class="lb-run" onclick={() => (refreshing = { of: null })}>
      <span class="lb-actico" style="background: {COLOR.refresh}26;">{@html icon('refresh')}</span>
      <span class="lb-runtext"><strong>{renewed.state === 'going' ? 'Refreshing' : 'Refreshed'} {over(renewed)}</strong><em>{renewed.state === 'going' ? [`${percent(renewed)}%`, holdOnLibrary(refresh.library, refresh.group)].filter(Boolean).join(' · ') : `${renewed.state === 'stopped' ? 'stopped · ' : ''}${news(renewed).toLocaleString('en-GB')} new`}</em></span>
      <span class="lb-runopen">Open</span>
    </button>
  {/if}
{/snippet}

{#if artistOpen}
  <div class="cq-page" style="max-width: none;">
    {#if renewed}<div class="lb-runs">{@render refreshChip()}</div>{/if}
    {#if here && artistInfo.library !== library?.id}<ListWait line what="artists’ pictures" path="/artists" failed={artistInfo.failed} again={loadArtists} />{/if}
    {#if here}
      <ArtistPage
        name={artistOpen}
        albums={identified}
        id={route.opened?.id}
        who={artist ?? undefined}
        from={route.opened?.from ?? 'Library'}
        back={() => goBack()}
        openAlbum={(folder) => openHere({ album: folder, from: artistOpen ?? 'Library' })}
        select={(folders) => selectThese(folders)}
        refresh={(mbid) => (refreshing = { of: { scope: { of: 'artist', artist: mbid }, name: artist?.name || (artistOpen ?? '') } })}
      />
    {:else}
      <ListWait what="list of albums" path="/albums" covers failed={albums.failed} again={loadAlbums} />
    {/if}
  </div>
{:else if sel !== null && !album}
  <div class="cq-page" style="max-width: none;"><ListWait what="list of albums" path="/albums" covers failed={albums.failed} again={loadAlbums} /></div>
{:else if album}
  {@const url = coverShown(album)}
  <div class="cq-page" style="max-width: none;">
    {#if renewed}<div class="lb-runs">{@render refreshChip()}</div>{/if}
    <button type="button" class="lb-goback" onclick={() => goBack()}>‹ {route.opened?.from ?? 'Library'}</button>
    <article class="rl" aria-label={album.title}>
      <div class="lb-big {url ? '' : 'is-none'}">{#if url}<img src={url} alt="" onerror={() => album && coverMissed(album)} />{:else}No cover{/if}</div>
      <div class="rl-main">
        <div class="cq-stack" style="gap: 6px;">
          <h1 class="cq-h1" style="margin: 0; overflow-wrap: anywhere;">{titled(album)}</h1>
          {#if credited.length > 1}<AlbumArtists folder={album?.folder ?? ''} title={album?.title ?? ''} part="credits" open={byArtist} />{:else if album.artist}<button type="button" class="lb-artistlink" onclick={() => byArtist()}>{album.artist}</button>{:else if !album.error}<span class="cq-hint">No artist tag</span>{/if}
          <span class="cq-hint" style="overflow-wrap: anywhere;">{[album.year, album.genre, count(album.files, 'track'), minutes(album.seconds), album.formats.join(', ')].filter(Boolean).join(' · ')}</span>
        </div>
        <div class="cq-stack" style="gap: 6px;">
          <span class="lb-tag {said?.cls}">{said?.tag}</span>
          <span class="cq-hint" style="overflow-wrap: anywhere;">{said?.line}</span>
          {#if album.unwritten}<NotWritten {album} />{/if}
          {#each silent.slice(0, 3) as f (f.name)}<span class="cq-hint cq-warn" style="overflow-wrap: anywhere;">{f.name}: {f.wrong}</span>{/each}
          {#if silent.length > 3}<span class="cq-hint cq-warn">and {count(silent.length - 3, 'more file')} that {silent.length === 4 ? 'doesn’t' : 'don’t'} play.</span>{/if}
        </div>
        {#if credited.length > 1}<AlbumArtists folder={album?.folder ?? ''} title={album?.title ?? ''} part="shown" open={byArtist} />{/if}
        {#if !album.error}
        {#if actions.length}
          <div class="cq-actions">
            {#each actions as b, i (b.label)}
              <button type="button" class="cq-btn {i === 0 && !album.unwritten ? 'cq-btn--primary' : 'cq-btn--ghost'}" onclick={b.go}>{#if b.ico}<span class="cq-btnico">{@html icon(b.ico)}</span>{/if}{b.label}</button>
            {/each}
          </div>
        {/if}
        <div class="cq-stack" style="gap: 8px;">
          <span class="gx-label">For this album</span>
          <div class="lb-acts">
            {#each ownActs as p (p.id)}
              <div class="lb-act {p.done ? 'is-done' : ''}">
                <span class="lb-actico" style="background: {COLOR[p.id]}26;">{@html icon(p.id)}</span>
                <div><strong>{p.label}</strong><span>{p.says}</span></div>
                {#if p.go}<button type="button" class="cq-btn cq-btn--quiet" disabled={p.off} onclick={p.go}>{p.btn}</button>{/if}
              </div>
            {/each}
          </div>
          <p class="cq-hint" style="margin: 0;">Each writes what it finds for this album, and shows it; the health check writes nothing. Changes, below, can undo it.</p>
        </div>
        {/if}
        <AlbumChanges folder={album?.folder ?? ''} title={album?.title ?? ''} />
        <div class="cq-stack" style="gap: 2px;">
          <span class="gx-label">Tracks · {album.files}</span>
          {#if !detail}<ListWait line what="tracks" path="/album?" failed={tracksLost} again={() => album && readTracks(album.folder)} />{/if}
          <div class="lb-trkhead" aria-hidden="true"><span>No.</span><span>Title · moods</span><span>BPM</span><span class="lb-key">Key</span><span title="Lyrics">Ly</span><span class="lb-len">Time</span></div>
          <div class="lb-tracks">
            {#each tracks as t (t.name)}
              {@const isOpen = openTrack === t.name}
              <button type="button" class="lb-trk2 {isOpen ? 'is-open' : ''}" aria-expanded={isOpen ? 'true' : 'false'} disabled={t.bad} onclick={() => (openTrack = isOpen ? null : t.name)}>
                <span class="lb-num">{t.num}</span>
                <span class="lb-tt"><span class={t.bad ? 'cq-warn' : ''}>{t.title}</span>{#if t.whose}<small>{t.whose}</small>{/if}{#if t.moods.length}<small>{t.moods.join(', ').toLowerCase()}</small>{/if}</span>
                <span class="lb-num">{t.bpm}</span>
                <span class="lb-num lb-key">{t.key}</span>
                <span class="lb-ly {t.lyrics ? 'is-' + t.lyrics : 'is-none'}" title={!t.file ? 'Not read yet' : t.lyrics === 'synced' ? 'Synced lyrics' : t.lyrics === 'plain' ? 'Plain lyrics' : 'No lyrics'}>{!t.file ? '' : t.lyrics === 'synced' ? 'S' : t.lyrics === 'plain' ? 'P' : '–'}</span>
                <span class="lb-num lb-len">{t.len}</span>
              </button>
              {#if isOpen}
                <div class="lb-open">
                  {#if t.file}
                    <dl class="cq-facts">
                      {#each everyTag(t.file) as [k, v] (k)}<dt>{k}</dt><dd>{v}</dd>{/each}
                    </dl>
                    {#if t.file.unshown?.length}<p class="cq-hint cq-warn" style="margin: 0;">{unshownLine(t.file.unshown)}</p>{/if}
                    <!-- Those the track shows as having: in a file beside it, else in its tags. -->
                    {#if t.file.words}
                      <span class="gx-label">Lyrics</span>
                      <p class="cq-hint" style="margin: 0;">{t.file.words.from === 'SYLT' ? 'From its synced lyrics tag.' : `From the file beside it, ${t.file.words.from}.`}</p>
                      <p class="lb-lyrics">{shownLyrics(t.file.words.text)}</p>
                    {:else if t.file.tags?.lyrics}
                      <span class="gx-label">Lyrics</span>
                      <p class="lb-lyrics">{shownLyrics(String(t.file.tags.lyrics))}</p>
                    {/if}
                  {:else}
                    <ListWait line what="tags" path="/album/tags" failed={tagsLost || release?.folder === album.folder} again={() => album && readTags(album.folder)} />
                  {/if}
                  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => album && (editing = { folder: album.folder, browse: false, track: t.name })}>Edit this track</button></div>
                </div>
              {/if}
            {/each}
          </div>
          <div class="lb-legend"><span><span class="lb-ly is-synced">S</span>synced</span><span><span class="lb-ly is-plain">P</span>plain</span><span>Tap a track for every tag and its lyrics.</span></div>
        </div>
      </div>
      <div class="rl-side">
        {#if release && release.folder === album.folder && (release.facts.length || release.release)}
          <div class="lb-release">
            <span class="gx-label">Release</span>
            {#if release.facts.length}
              <dl class="cq-facts">
                {#each release.facts as [label, value] (label)}<dt>{label}</dt><dd>{value}</dd>{/each}
              </dl>
            {/if}
            {#if release.release}<a href={'https://musicbrainz.org/release/' + release.release} target="_blank" rel="noopener noreferrer">Open the release on MusicBrainz ↗</a>{/if}
          </div>
        {/if}
        <div class="cq-stack" style="gap: 4px;">
          <span class="gx-label">Folder</span>
          <span class="cq-path" style="overflow-wrap: anywhere;">{detail?.path ?? album.folder}</span>
          {#if credited.length > 1}<span class="ta-hint">Filed under {credited[0].name || 'the first credited artist'}, the first credited artist.</span>{/if}
          <button type="button" class="lb-artistlink" onclick={() => go('identify')}>Its folder and what it is identified as, in Identify ›</button>
        </div>
        {#if soundLine.audio}
          <div class="cq-stack" style="gap: 4px;">
            <span class="gx-label">Sound</span>
            <span class="cq-hint">{soundLine.audio}</span>
            <span class="cq-hint">{soundLine.more}</span>
          </div>
        {/if}
      </div>
    </article>
  </div>
{:else}
<div class="cq-page lb-page" style="max-width: none;">
  <div class="cq-pagehead lb-pagehead">
    <div class="cq-stack" style="gap: 4px;">
      <h1 class="cq-h1">Library</h1>
      <p class="cq-sub" style="margin: 0;">{headline}</p>
    </div>
    <!-- New library, from a profile (decision 0070). -->
    <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (newLibrary.open = true)}>New library</button>
  </div>
  <EmptyNotice />
  {#if ended.length || renewed}
    <!-- Actions that ended and weren't looked at (decision 0107). -->
    <div class="lb-runs" role="group" aria-label={ended.length ? 'Actions just done' : 'Refresh'}>
      {@render refreshChip()}
      {#each ended as r (r.key)}
        <button type="button" class="lb-run" onclick={() => (acting = { id: r.action, albums: [], run: r.key })}>
          <span class="lb-actico" style="background: {COLOR[r.action] ?? '#9fb4e8'}26;">{@html icon(r.action in COLOR ? r.action : 'apply')}</span>
          <span class="lb-runtext"><strong>{NAMES[r.action] ?? r.action} · {count(r.total, r.action === 'artists' ? 'artist' : 'album')}</strong><em>done · {r.action === 'health' ? `${r.written.toLocaleString('en-GB')} play${r.failed ? ` · ${r.failed.toLocaleString('en-GB')} with files that don’t` : ''}` : `${r.written.toLocaleString('en-GB')} written${r.failed ? ` · ${r.failed.toLocaleString('en-GB')} not` : ''}`}</em></span>
          <span class="lb-runopen">See</span>
        </button>
      {/each}
      {#if ended.length > 1}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => ended.forEach((r) => sawRun(r.job))}>Clear these</button>
      {/if}
    </div>
  {/if}

  <LoadingCard />

  <MovingCard />

  {#if here && lost.length}
    <div class="cq-row" role="alert"><span class="cq-hint cq-warn">Couldn’t be read: {andList(lost.map(([, what]) => what))}.</span><button type="button" class="cq-btn cq-btn--quiet" onclick={() => lost.forEach(([, , read]) => read())}>Try again</button></div>
  {/if}

  {#if !here}
    <ListWait what="list of albums" path="/albums" covers failed={albums.failed} again={loadAlbums} />
  {:else if unchecked}
    <div class="cq-empty">
      <h2 class="cq-h2" style="margin: 0;">Nothing to show yet</h2>
      <p class="cq-sub" style="margin: 0;">This page lists what the check reads from the library’s files. Check the library first: it only reads, and writes nothing.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = true)}>Check the library</button>
    </div>
  {:else if identified.length === 0 && from}
    <div class="cq-empty">
      <h2 class="cq-h2" style="margin: 0;">Nothing in the new folder yet</h2>
      <p class="cq-sub" style="margin: 0;">Library shows the albums in <span class="cq-path">{library?.folder}</span>. {from.ready ? `${from.mode === 'copy' ? 'Copy' : 'Move'} the ones that are ready, or use` : 'Use'} a release in Identify{from.ready ? '' : ` and the album is ${from.mode === 'copy' ? 'copied' : 'moved'} there`}.</p>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('identify')}>Open Identify</button>
    </div>
  {:else if identified.length === 0}
    <!-- Library holds the albums identified (decision 0079). -->
    <div class="cq-empty">
      <h2 class="cq-h2" style="margin: 0;">No album identified yet</h2>
      <p class="cq-sub" style="margin: 0;">Identify holds every folder the check found. Use a release there, or add an album you edited by hand, and it shows here.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => go('identify')}>Open Identify</button>
    </div>
  {:else}
    <div class="lb-browse">
        <!-- What finds and orders the albums, in two rows, and what they could use in one: the
             albums come first (decision 0095; Better25.dc.html). -->
        <div class="lb-tools">
          <label class="lb-search">
            <span class="cq-visually-hidden">Search</span>
            <input class="cq-input" type="search" bind:value={q} placeholder="Search albums, artists, tracks and file names" spellcheck="false" />
            {#if q}<button type="button" class="lb-clear" onclick={() => (q = '')}>Clear</button>{/if}
          </label>
          <div class="cq-seg lb-views" role="tablist" aria-label="View">
            {#each VIEWS as [id, label] (id)}
              <button type="button" role="tab" aria-selected={view === id ? 'true' : 'false'} class={view === id ? 'is-on' : ''} onclick={() => (view = id)}>{label}</button>
            {/each}
          </div>
        </div>
        <FilterBar albums={searched} {ctx}>
          {#if view !== 'artists'}
            <select class="lb-select" aria-label="Sort" bind:value={sort}>
              {#each SORTS as [id, label] (id)}<option value={id}>{label}</option>{/each}
            </select>
            <div class="cq-seg" role="group" aria-label="Layout">
              <button type="button" class={layout === 'covers' ? 'is-on' : ''} onclick={() => setLayout('covers')}>Covers</button>
              <button type="button" class={layout === 'list' ? 'is-on' : ''} onclick={() => setLayout('list')}>List</button>
            </div>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={togglePicking}>{picking ? 'Done' : 'Select'}</button>
          {/if}
        </FilterBar>
        {#if want || filter.conds.length}
          <p class="lb-found" role="status">{shown.length.toLocaleString('en-GB')} of {count(identified.length, 'album')}{want ? ` for “${q.trim()}”` : ''}</p>
        {/if}

        <!-- One place to act on several albums (decision 0079): the albums shown, or those selected. -->
        {#if shown.length || picking}
          <ActionPanel
            albums={picking ? ticked : shown}
            selecting={picking}
            filtered={!!want || filter.conds.length > 0}
            shown={shown.length}
            {allShown}
            ctx={needCtx}
            open={(id, list, run) => (acting = { id, albums: list, run })}
            {toggleAll}
            together={() => (together = ticked.map((a) => a.folder))}
            done={togglePicking}
            duplicates={twice}
            openDuplicates={() => (dupes = true)}
            refresh={() => (refreshing = { of: picking ? { scope: { of: 'some', folders: ticked.map((a) => a.folder) }, name: count(ticked.length, 'album') } : { scope: { of: 'all' }, name: 'the whole library' } })}
          />
        {/if}

        {#if shown.length === 0}
          <div class="cq-empty" style="margin: 24px auto;">
            <h2 class="cq-h2" style="margin: 0;">{want ? `Nothing matches “${q.trim()}”` : 'No albums here'}</h2>
            {#if want}
              <p class="cq-sub" style="margin: 0;">The search looks in album and artist names, track titles and file names, in the whole library.</p>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (q = '')}>Clear the search</button>
            {:else if filter.conds.length}
              <p class="cq-sub" style="margin: 0;">No album meets every condition of the filter.</p>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => ((filter.conds = []), (filter.name = null))}>Clear the filter</button>
            {/if}
          </div>
        {/if}

        {#if view === 'artists' && shown.length}
          <ArtistGrid albums={shown} {whoOf} open={(name, id) => openHere({ artist: name, id, from: 'Library' })} />
        {/if}

        {#each groups as g (g.head)}
          <section class="lb-group" aria-label={g.head || 'Albums'}>
            {#if view !== 'albums'}
              <div class="lb-ghead"><h3>{g.head}</h3><span>{count(g.total, 'album')}</span></div>
            {/if}
            {#if layout === 'covers'}
              <div class="lb-grid">
                {#each g.items as a (a.folder)}
                  {@const w = why(a)}
                  <button type="button" class="lb-card {picking && picked.has(a.folder) ? 'is-picked' : ''}" aria-pressed={picking ? (picked.has(a.folder) ? 'true' : 'false') : undefined} onclick={() => tap(a)}>
                    {@render cover(a, 'No cover')}
                    <span class="lb-t">{titled(a)}</span>
                    <span class="lb-m">{meta(a)}</span>
                    {@render markOf(a)}
                    {#if w}<span class="lb-why">{w}</span>{/if}
                    {@render needsOf(a)}
                  </button>
                {/each}
              </div>
            {:else}
              <div class="lb-rows">
                <div class="lb-row is-head">
                  <span></span>
                  <button type="button" class={sort === 'album' ? 'is-on' : ''} onclick={() => headSort('album')}>Album</button>
                  <button type="button" class={sort === 'artist' ? 'is-on' : ''} onclick={() => headSort('artist')}>Artist</button>
                  <button type="button" class={sort === 'new' || sort === 'old' ? 'is-on' : ''} onclick={() => headSort('new')}>Year</button>
                  <span>Genre</span><span>Tracks</span><span>Length</span><span>Could use</span>
                </div>
                {#each g.items as a (a.folder)}
                  {@const w = why(a)}
                  <button type="button" class="lb-row {picking && picked.has(a.folder) ? 'is-picked' : ''}" aria-pressed={picking ? (picked.has(a.folder) ? 'true' : 'false') : undefined} onclick={() => tap(a)}>
                    {@render cover(a, 'None')}
                    <span class="lb-cell">
                      <span class="lb-t">{titled(a)}</span>
                      <span class="lb-mob"><span class="lb-m">{meta(a)}</span>{@render needsOf(a)}</span>
                      {@render markOf(a)}
                      {#if w}<span class="lb-why">{w}</span>{/if}
                    </span>
                    <span class="lb-c">{a.artist || (a.error ? '' : 'No artist tag')}</span>
                    <span class="lb-c lb-num">{a.year ?? '—'}</span>
                    <span class="lb-c">{a.genre || '—'}</span>
                    <span class="lb-c lb-num">{a.files}</span>
                    <span class="lb-c lb-num">{minutes(a.seconds) || '—'}</span>
                    <span class="lb-c">{@render needsOf(a)}</span>
                  </button>
                {/each}
              </div>
            {/if}
          </section>
        {/each}
        {#if more && view !== 'artists'}
          <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += STEP)}>Show {Math.min(more, STEP)} more · {count(more, 'album')} not shown yet</button></div>
        {/if}

      </div>
  {/if}
</div>
{/if}

{#if asking}
  <CheckSheet go={checkNow} close={() => (asking = false)} />
{/if}
<Held of={editing}>
  {#snippet children(at)}
    <EditSheet folder={at.folder} browse={at.browse} track={at.track} close={() => (editing = null)} />
  {/snippet}
</Held>
<Held of={together}>
  {#snippet children(folders)}
    <BulkEditSheet folders={folders} close={() => (together = null)} done={() => ((picking = false), (picked = new Set()))} />
  {/snippet}
</Held>
<Held of={findingCover}>
  {#snippet children(a)}
    <FindArtSheet
      kind="cover"
      folder={a.folder}
      name={a.title}
      sub={[a.artist, a.year, 'every service asked at once'].filter(Boolean).join(' · ')}
      files={a.files}
      now={coverUrl(a)}
      close={() => (findingCover = null)}
      done={loadAlbums}
    />
  {/snippet}
</Held>

<Held of={findingPicture}>
  {#snippet children(who)}
    <FindArtSheet kind="artist" mbid={who.mbid} name={who.name} sub="Every service asked at once · it is written into the artist’s folder" close={() => (findingPicture = null)} done={loadArtists} />
  {/snippet}
</Held>
<Held of={oneAct}>
  {#snippet children(one)}
    <OneActionSheet action={one.action} album={one.album} close={() => ((oneAct = null), loadAlbums())} />
  {/snippet}
</Held>
{#if library}
  <Held of={matching}>
    {#snippet children(folders)}
      <MatchSheet library={library.id} folders={folders} close={() => (matching = null)} started={() => ((picking = false), (picked = new Set()))} />
    {/snippet}
  </Held>
{/if}
{#if matchingNew && library}
  <MatchSheet library={library.id} close={() => (matchingNew = false)} />
{/if}
<Held of={acting}>
  {#snippet children(run)}
    <RunSheet action={run.id} albums={run.albums} run={run.run} close={() => ((acting = null), (picking = false), (picked = new Set()))} show={(folders) => ((picking = true), (picked = new Set(folders)), openHere(null))} />
  {/snippet}
</Held>
<Held of={refreshing}>
  {#snippet children(it)}
    <RefreshSheet of={it.of} started={() => ((picking = false), (picked = new Set()))} close={() => (refreshing = null)} />
  {/snippet}
</Held>
{#if dupes}
  <DuplicatesSheet only={picking ? new Set(picked) : want || filter.conds.length ? new Set(shown.map((a) => a.folder)) : null} close={() => (dupes = false)} />
{/if}
