<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Home, the library first (option C on the design canvas, version 136; decision 0056): the
     library's facts fill the page, each opening its albums in the Library; what runs, what to
     do and the health checks sit in a rail beside them, above them on a phone; the full
     health report folded below. The health report's old address opens it here. -->
<script>
  import { tick, untrack } from 'svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, current, identifyIn, sourcesOf, latestCheck, checkLibrary, checkSaid, checkFailed, describeLibrary, showLibrary, when, loadReport, endedMark } from '../lib/library.svelte.js';
  import { size } from '../lib/applying.svelte.js';
  import CheckSheet from './shared/CheckSheet.svelte';
  import ListWait from './shared/ListWait.svelte';
  import RunningNow from './shared/RunningNow.svelte';
  import { lyrics, loadLyrics } from '../lib/lyrics.svelte.js';
  import { artists, loadArtists, pictureIn, whoIn } from '../lib/artists.svelte.js';
  import { albums, loadAlbums } from '../lib/albums.svelte.js';
  import { folders, loadFolders, identifyCounts } from '../lib/folders.svelte.js';
  import { sources, sourcesLost, loadMoving } from '../lib/moving.svelte.js';
  import { ACTIONS, COLOR, icon, standing, waiting } from '../lib/actions.js';
  import { runs } from '../lib/runs.svelte.js';
  import { follower } from '../lib/paced.js';
  import { lasting } from '../lib/lasting.js';
  import Report from './home/Report.svelte';
  import EmptyNotice from './shared/EmptyNotice.svelte';
  import MovingCard from './library/MovingCard.svelte';
  import { count } from './home/home.js';
  import { filter, khz } from '../lib/filters.svelte.js';

  /** @type {{ report?: boolean }} */
  let { report: atReport = false } = $props();

  let sheet = $state(/** @type {'' | 'check'} */ (''));
  /** Which checks of the report are open. @type {Record<string, boolean>} */
  let open = $state({});

  const library = $derived(current());
  const described = $derived(library ? describeLibrary(library) : null);
  const check = $derived(latestCheck());
  const report = $derived(lib.report);

  // What Identify and Library count (decision 0083), and what isn't about albums: the
  // AcoustID key, plugin updates and undo's space. Asked again when a job ends.
  /** @type {Record<string, number> | null} */
  let incoming = $state(null);
  /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
  let upkeep = $state([]);
  // The folders to identify where the library's music comes from another folder (0092).
  let theirs = $state(/** @type {{ library: number, rows: import('../lib/folders.svelte.js').FolderRow[], failed: boolean }} */ ({ library: 0, rows: [], failed: false }));
  async function loadSources() {
    const id = library?.id ?? 0;
    const found = await Promise.all(sourcesOf(library).map((s) => api(`/api/libraries/${s.id}/matches`)));
    if (id !== library?.id) return;
    if (found.some((r) => !isOk(r.status))) theirs.failed = true;
    else theirs = { library: id, rows: found.flatMap((r) => r.data.rows), failed: false };
  }
  // What to do that isn't about the library's albums couldn't be read.
  let upkeepLost = $state(false);
  const loadLists = () => Promise.all([loadFolders(), loadSources(), loadAlbums(), loadArtists(), loadLyrics()]);
  async function loadAside() {
    if (!library) return;
    // The figures first, which fill the page; the long lists after them.
    const first = loadFacts();
    const [keys, plugins, undo] = await Promise.all([
      api('/api/keys'),
      api('/api/plugins'),
      api('/api/undo'),
    ]);
    // Albums that came into the watched folder (decision 0056): what waits for them.
    const watched = library.watch?.library;
    const came = watched ? await api(`/api/libraries/${watched}/proposals?counts=1`) : null;
    incoming = came && isOk(came.status) ? came.data.counts : null;
    upkeepLost = [keys, plugins, undo, came].some((r) => r && !isOk(r.status));
    await first;
    const lists = loadLists();
    /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
    const items = [];
    if (isOk(keys.status) && !keys.data.acoustid?.set) {
      items.push({ title: 'Add your AcoustID key', meta: 'Files with wrong or missing tags can’t be identified by their sound until a key is added.', page: 'settings', action: 'Settings' });
    }
    if (isOk(plugins.status)) {
      for (const p of plugins.data.plugins.filter((/** @type {any} */ p) => p.update && !p.blocked)) {
        items.push({ title: `${p.name} ${p.update} is out`, meta: `You have ${p.version}, from the plugin catalogue.`, page: 'plugins', action: 'Plugins' });
      }
    }
    if (isOk(undo.status) && undo.data.albums) {
      items.push({ title: `Undo records use ${size(undo.data.bytes)}`, meta: `For ${count(undo.data.albums, 'album')} written, kept until you clear them.`, page: 'settings', action: 'Settings' });
    }
    upkeep = items;
    await lists;
  }
  // Again when another library is shown, or a job ends, also by being cancelled.
  const jobsEnded = $derived(`${lib.facts.ended.finished}|${lib.facts.ended.cancelled}|${endedMark()}`);
  const asked = follower();
  $effect(() => {
    if (asked(library?.id ?? null, lib.jobsLoaded ? jobsEnded : null, null)) untrack(loadAside);
  });
  // The health report's address opens Home at the report.
  $effect(() => {
    if (!atReport || !report) return;
    untrack(() => tick().then(() => document.getElementById('report')?.scrollIntoView({ block: 'start' })));
  });

  /** Open one check of the report and bring it into view. @param {string} section */
  async function show(section) {
    open = { ...open, [section]: true };
    await tick();
    document.getElementById('report-' + section)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // The report's checks by name, for the to-dos only a person can fix.
  const sections = $derived(Object.fromEntries((report?.sections ?? []).map((x) => [x.section, x])));

  /** The albums the report lists under any check. */
  const flaggedAll = $derived(new Set((report?.sections ?? []).flatMap((x) => x.findings.map((f) => f.album))));
  /** The recycle bins and snapshots the check left out. */
  const leftOut = $derived(report?.outside?.find((o) => o.section === 'bins'));
  const checks = $derived((report?.sections ?? []).map((x) => ({ id: x.section, title: x.title, n: new Set(x.findings.map((f) => f.album)).size, error: !!x.error })));
  const healthy = $derived(report ? Math.max(0, report.summary.albums - flaggedAll.size) : 0);
  const ring = $derived(report?.summary.albums ? (2 * Math.PI * 30 * healthy) / report.summary.albums : 0);

  // The library's facts (decision 0056), from the check's index; read again when a job ends.
  // They go as another library is shown, and an answer that comes after is dropped.
  let figures = $state.raw(/** @type {{ library: number, facts: any, failed: boolean }} */ ({ library: 0, facts: null, failed: false }));
  const ours = $derived(figures.library === library?.id);
  const facts = $derived(ours ? figures.facts : null);
  async function loadFacts() {
    if (!library) return;
    const { id } = library;
    const { status, data } = await api(`/api/libraries/${id}/facts`);
    if (id !== library?.id) return;
    figures = { library: id, facts: isOk(status) ? data : facts, failed: !isOk(status) };
  }
  const fmt = (/** @type {number} */ n) => n.toLocaleString('en-GB');
  // Nothing is in the library yet, and albums wait to go into it (decision 0092): that is
  // what there is to say, not a report of no albums.
  const waitsOutside = $derived(sources().length > 0 && !!facts && !facts.tracks && !library?.counts.files);
  const share = (/** @type {number} */ n, /** @type {number} */ of) => (of ? `${Math.round((100 * n) / of)}%` : '0%');
  /** Opens the Library with one condition. @param {import('../lib/filters.svelte.js').Cond} cond */
  function openLibrary(cond) {
    filter.conds = [cond];
    filter.name = null;
    go('library');
  }
  const FORMAT = /** @type {Record<string, string>} */ ({ OGG: 'Ogg Vorbis', OPUS: 'Opus', ASF: 'WMA' });
  /** @typedef {{ label: string, value: string, pct: string, cond: import('../lib/filters.svelte.js').Cond, color?: string }} Row
   *  @typedef {{ name: string, up: string, down: string, major: string, minor: string, majorCond: import('../lib/filters.svelte.js').Cond, minorCond: import('../lib/filters.svelte.js').Cond }} KeyCol
   *  @typedef {{ label: string, pct: string, x: string, y: string, anchor: string, cond: import('../lib/filters.svelte.js').Cond }} Spoke
   *  @typedef {{ title: string, note: string, kind: 'bars' | 'cols' | 'chips' | 'keys' | 'radar' | 'lyrics', rows: Row[], split?: string, empty?: string, keys?: KeyCol[], legend?: [string, string][], spokes?: Spoke[], rings?: string[], shape?: string, points?: [string, string][], ends?: [string, string][], stack?: { n: number, color: string }[] }} Card */
  /**
   * A decade as the Years card names it: "90s", or "1920s" and "2020s" for all of them when
   * two would read alike. @param {number} d @param {{ decade: number }[]} all
   */
  function decade(d, all) {
    const short = all.map((x) => String(x.decade).slice(-2));
    return new Set(short).size < short.length ? `${d}s` : `${String(d).slice(-2)}s`;
  }
  /** @param {[string, number, import('../lib/filters.svelte.js').Cond, number?][]} list @returns {Row[]} */
  function rows(list) {
    const top = Math.max(1, ...list.map(([, n, , of]) => (of ? 0 : n)));
    return list.map(([label, n, cond, of]) => ({ label, value: of ? `${fmt(n)} of ${fmt(of)}` : fmt(n), pct: `${Math.max(2, Math.round((100 * n) / (of || top)))}%`, cond }));
  }
  // Key (rc.10 findings): every key from C up to B, major above the line, minor below; a
  // bar opens the albums with a track in that key, in whatever spellings their files use.
  const MAJOR = '#00a888';
  const MINOR = '#9887ef';
  /** @param {any} f @param {string} later @returns {Card} */
  function keyCard(f, later) {
    const grid = /** @type {any[]} */ (f.keygrid ?? []);
    const both = f.major + f.minor;
    const top = Math.max(1, ...grid.map((c) => Math.max(c.major, c.minor)));
    const px = (/** @type {number} */ n) => `${n ? Math.max(2, Math.round((76 * n) / top)) : 0}px`;
    const odd = f.keys_other ? ` ${fmt(f.keys_other)} ${f.keys_other === 1 ? 'track has a key' : 'tracks have keys'} in no notation the curator knows.` : '';
    return {
      title: 'Key',
      note: both ? `From C up to B: major above the line, minor below. Keys in other notations (8A, 1m, A minor) count under their key.${odd} ${later}` : `No track has a key yet: the sound analysis finds it. ${later}`,
      kind: 'keys',
      rows: [],
      keys: both
        ? grid.map((c) => ({
            name: c.name,
            up: px(c.major),
            down: px(c.minor),
            major: `${c.name} major, ${fmt(c.major)} ${c.major === 1 ? 'track' : 'tracks'}`,
            minor: `${c.name} minor, ${fmt(c.minor)} ${c.minor === 1 ? 'track' : 'tracks'}`,
            majorCond: { field: 'key', values: c.spelt.major },
            minorCond: { field: 'key', values: c.spelt.minor },
          }))
        : [],
      legend: both ? [[MAJOR, `Major ${share(f.major, both)}`], [MINOR, `Minor ${share(f.minor, both)}`]] : [],
    };
  }

  // Moods (rc.10 findings): the library's mood profile, each point the share of analysed
  // tracks with that mood; opposite moods face each other, others the curator doesn't
  // write come after them.
  const AXES = ['Happy', 'Relaxed', 'Acoustic', 'Danceable', 'Sad', 'Aggressive', 'Electronic', 'Party'];
  const MOST_AXES = 12;
  /** @param {any} f @param {string} later @returns {Card} */
  function moodCard(f, later) {
    const by = new Map(/** @type {any[]} */ (f.moods).map((x) => [x.mood, x.n]));
    const others = /** @type {any[]} */ (f.moods).map((x) => x.mood).filter((m) => !AXES.includes(m));
    const names = [...AXES, ...others].slice(0, MOST_AXES);
    const left = AXES.length + others.length - names.length;
    const empty = { title: 'Moods', note: `No track has moods yet: the sound analysis finds them, once its models are downloaded. ${later}`, kind: /** @type {const} */ ('radar'), rows: [] };
    if (!by.size || !f.analysed) return empty;
    const shares = names.map((m) => (by.get(m) ?? 0) / f.analysed);
    const top = Math.max(0.1, Math.ceil(Math.max(...shares) * 10) / 10);
    // In a 100 by 100 box: the chart's rim at 26 from the middle, the labels just outside,
    // so that none leaves the card.
    const RIM = 26;
    const at = (/** @type {number} */ i, /** @type {number} */ r) => {
      const a = (Math.PI * 2 * i) / names.length;
      return [50 + r * Math.sin(a), 50 - r * Math.cos(a)];
    };
    const poly = (/** @type {number[]} */ v) => v.map((x, i) => at(i, RIM * x).map((n) => n.toFixed(2)).join(',')).join(' ');
    const more = left ? ` ${left} more ${left === 1 ? 'mood isn’t' : 'moods aren’t'} drawn.` : '';
    return {
      title: 'Moods',
      note: `How much of the library has each mood: the share of the ${fmt(f.analysed)} analysed ${f.analysed === 1 ? 'track' : 'tracks'}. A track can have several.${more} ${later}`,
      kind: 'radar',
      rows: [],
      rings: [0.25, 0.5, 0.75, 1].map((r) => poly(names.map(() => r))),
      shape: poly(shares.map((x) => x / top)),
      points: shares.map((x, i) => /** @type {[string, string]} */ (at(i, (RIM * x) / top).map((n) => n.toFixed(2)))),
      ends: names.map((_, i) => /** @type {[string, string]} */ (at(i, RIM).map((n) => n.toFixed(2)))),
      spokes: names.map((m, i) => {
        const [x, y] = at(i, RIM + 3);
        const a = (Math.PI * 2 * i) / names.length;
        const sx = Math.sin(a);
        const anchor = sx > 0.3 ? 'translate(0, -50%)' : sx < -0.3 ? 'translate(-100%, -50%)' : Math.cos(a) > 0 ? 'translate(-50%, -100%)' : 'translate(-50%, 0)';
        return { label: m, pct: share(by.get(m) ?? 0, f.analysed), x: `${x.toFixed(1)}%`, y: `${y.toFixed(1)}%`, anchor, cond: { field: 'mood', values: [m] } };
      }),
    };
  }

  // Lyrics (rc.10 findings): tracks by where they stand, instrumental ones apart, so the
  // tracks without lyrics aren't taken for missing ones.
  /** @param {any} f @returns {Card} */
  function lyricsCard(f) {
    const l = f.lyrics;
    /** @type {[string, number, import('../lib/filters.svelte.js').Cond, string][]} */
    const list = [
      ['Synced', l.synced, { field: 'lyrics', values: ['synced', 'some'] }, '#00a888'],
      ['Plain only', l.plain, { field: 'lyrics', values: ['plain', 'some'] }, '#7ed6bc'],
      ['Instrumental', l.instrumental, { field: 'lyrics', values: ['instrumental'] }, '#9887ef'],
      ...(l.waiting ? [/** @type {[string, number, any, string]} */ (['Found, not written yet', l.waiting, { field: 'lyrics', values: ['waiting'] }, '#8fc4d8'])] : []),
      ['Not found', l.notfound, { field: 'lyrics', values: ['notfound'] }, 'rgba(233, 238, 242, 0.55)'],
      ['Not looked up yet', l.notlooked, { field: 'lyrics', values: ['notlooked'] }, 'rgba(233, 238, 242, 0.25)'],
    ];
    const all = list.reduce((n, [, x]) => n + x, 0);
    const words = all - l.instrumental;
    const top = Math.max(1, ...list.map(([, n]) => n));
    return {
      title: 'Lyrics',
      note: 'Tracks by the lyrics they carry, in their tags or beside them. Instrumental: the lyrics look-up or the sound analysis found no voice.',
      kind: 'lyrics',
      rows: list.map(([label, n, cond, color]) => ({ label, value: fmt(n), pct: `${n ? Math.max(2, Math.round((100 * n) / top)) : 0}%`, cond, color })),
      stack: list.filter(([, n]) => n).map(([, n, , color]) => ({ n, color })),
      split: words ? `${share(l.synced + l.plain, words)} of the tracks with words have lyrics` : '',
    };
  }

  // The graphs count Library's albums: until there is one, each says when it shows.
  const GRAPHS = ['Formats', 'Sample rate', 'Bit depth', 'Bit rate', 'Tempo', 'Key', 'Moods', 'Lyrics', 'Covers and pictures', 'Years'];
  const cards = $derived.by(() => {
    const f = facts;
    if (!f || !(f.tracks || library?.counts.files)) return /** @type {Card[]} */ ([]);
    if (!f.formats.length) return GRAPHS.map((title) => /** @type {Card} */ ({ title, note: 'Shows once the first album is in Library.', kind: 'bars', rows: [] }));
    const unread = f.tracks - f.unreadable - f.read;
    const later = unread > 0 ? `${fmt(unread)} ${unread === 1 ? 'track is' : 'tracks are'} read at the next check.` : '';
    // Of the albums in Library, as every graph is (decision 0079).
    const here = new Set(identified.map((a) => a.folder));
    const known = artists.library === library?.id ? artists.list.filter((a) => a.folder && a.albums.some((f) => here.has(f))) : [];
    const withPicture = known.filter((a) => a.has.some((x) => x === 'folder.jpg' || x === 'artist.jpg')).length;
    const withFolder = known.length;
    /** @type {Card[]} */
    const out = [
      { title: 'Formats', note: 'Tracks by file type.', kind: 'bars', rows: rows(f.formats.map((/** @type {any} */ x) => [FORMAT[x.format] ?? x.format, x.n, { field: 'format', values: [x.format] }])), split: `${share(f.lossless, f.tracks)} lossless` },
      { title: 'Sample rate', note: 'Tracks by sample rate.', kind: 'bars', rows: rows(f.samplerates.map((/** @type {any} */ x) => [khz(x.hz), x.n, { field: 'rate', values: [String(x.hz)] }])) },
      // Two things, each with a graph of its own (rc.30 findings).
      ...(f.bitdepths.length
        ? [
            {
              title: 'Bit depth',
              note: 'Lossless tracks, by the bits of each sample.',
              kind: /** @type {const} */ ('bars'),
              rows: rows(f.bitdepths.map((/** @type {any} */ x) => [`${x.bits}-bit`, x.n, { field: 'depth', values: [String(x.bits)] }])),
              split: `${share(f.hires, f.tracks)} of all tracks are hi-res: more than 16 bits or above 48 kHz`,
            },
          ]
        : []),
      ...(f.bitrates.length
        ? [
            {
              title: 'Bit rate',
              note: 'Lossy tracks, by the data they hold for each second.',
              kind: /** @type {const} */ ('bars'),
              rows: rows(f.bitrates.map((/** @type {any} */ x) => [x.band, x.n, { field: 'bitrate', values: [x.band] }])),
              split: `${share(f.bitrates.reduce((/** @type {number} */ n, /** @type {any} */ x) => n + x.n, 0), f.tracks)} of all tracks are lossy`,
            },
          ]
        : []),
      {
        title: 'Tempo',
        note: f.median_bpm ? `In BPM, of the tracks with a tempo. Median ${f.median_bpm} BPM. ${later}` : `No track has a tempo yet: the sound analysis finds it. ${later}`,
        kind: 'cols',
        rows: f.median_bpm
          ? rows(
              f.tempo.map((/** @type {any} */ x) => {
                const [a, b] = x.band.startsWith('Under') ? [null, Number(x.band.split(' ')[1]) - 1] : x.band.endsWith('over') ? [Number(x.band.split(' ')[0]), null] : x.band.split(' to ').map(Number);
                return [x.band.replace(' to ', '–').replace('Under ', '<').replace(' and over', '+'), x.n, { field: 'tempo', from: a, to: b }];
              }),
            )
          : [],
      },
      keyCard(f, later),
      moodCard(f, later),
      lyricsCard(f),
      {
        title: 'Covers and pictures',
        note: 'Albums with a front cover, in their files or their folder; album artists with a picture in their folder.',
        kind: 'bars',
        rows: rows([
          ['Album covers', f.covers, { field: 'cover', values: ['folder', 'files', 'both'] }, f.albums],
          ...(withFolder ? [/** @type {[string, number, any, number]} */ (['Artist pictures', withPicture, { field: 'picture', values: ['saved'] }, withFolder])] : []),
        ]),
      },
      { title: 'Years', note: 'Albums by the decade of their year.', kind: 'cols', rows: rows(f.decades.map((/** @type {any} */ x) => [decade(x.decade, f.decades), x.albums, { field: 'year', from: x.decade, to: x.decade + 9 }])) },
    ];
    return out;
  });
  /** The playing time of the library as a tile: under a minute says so, as everywhere else. @param {number} seconds */
  const music = (seconds) => {
    if (seconds < 60) return [lasting(seconds), 'of music'];
    const [n, one] = seconds >= 3600 ? [Math.round(seconds / 3600), 'hour'] : [Math.round(seconds / 60), 'minute'];
    return [fmt(n), `${one}${n === 1 ? '' : 's'} of music`];
  };
  const hero = $derived(
    facts?.tracks
      ? [
          [fmt(facts.albums), facts.albums === 1 ? 'album' : 'albums'],
          [fmt(facts.tracks), facts.tracks === 1 ? 'track' : 'tracks'],
          music(facts.seconds),
          [size(facts.bytes), 'on disk'],
          [share(facts.lossless, facts.tracks), 'lossless'],
          [share(facts.hires, facts.tracks), 'hi-res'],
        ]
      : [],
  );

  // To do (decision 0083): first how many albums Identify holds, as its chips count them;
  // then, of the albums identified, what each of Library's actions could do, as its tile
  // there says it; then new albums in the watched folder, and what only a person can fix.
  const idCounts = $derived(library && folders.library === library.id && theirs.library === library.id ? identifyCounts([...folders.rows, ...theirs.rows]) : null);
  const toIdentify = $derived.by(() => {
    const c = idCounts;
    if (!c) return null;
    const parts = [
      c.sure ? `${c.sure} with a match, for Use` : '',
      c.pick ? `${c.pick} to pick a release for` : '',
      c.loose ? `${c.loose} mixed ${c.loose === 1 ? 'folder' : 'folders'}` : '',
      c.none ? `${c.none} with no match` : '',
      c.failed ? `${c.failed} couldn’t be looked up` : '',
      c.edited ? `${c.edited} edited by hand` : '',
      c.new ? `${c.new} not identified yet` : '',
    ].filter(Boolean);
    return { n: c.todo, meta: parts.length ? `${parts.join(' · ')}.` : '' };
  });
  const identified = $derived(library && albums.library === library.id ? albums.list.filter((a) => (a.place ?? 'library') === 'library') : []);
  const needCtx = $derived({ lyricsOn: lyrics.on, picture: pictureIn(whoIn(artists.list)), wait: waiting(library?.id) });
  const actions = $derived(
    library && albums.library === library.id
      ? ACTIONS.map(([id, label]) => {
          const s = standing(id, identified, needCtx, runs());
          return { id, label, says: s.says, on: s.on, busy: !!s.run };
        })
      : [],
  );
  const read = $derived(!!library && folders.library === library.id && theirs.library === library.id && albums.library === library.id);
  // Something it goes by couldn't be read, and isn't held from before.
  const lost = $derived(
    upkeepLost ||
      (folders.failed && folders.library !== library?.id) ||
      (theirs.failed && theirs.library !== library?.id) ||
      (albums.failed && albums.library !== library?.id) ||
      (artists.failed && artists.library !== library?.id) ||
      (lyrics.failed && lyrics.library !== library?.id) ||
      sourcesLost(),
  );
  async function readAgain() {
    if (sourcesLost()) await loadMoving();
    await loadAside();
  }
  // Albums identified that are still to go into the library, or couldn't (decision 0092).
  const outside = $derived(sources().some((s) => s.ready + s.working + s.stayed + s.stuck > 0));
  // Shown once both lists are read and the library has folders.
  const standingShown = $derived(!!toIdentify && actions.length > 0 && (folders.rows.length > 0 || theirs.rows.length > 0 || identified.length > 0));
  /** Library, with one action's sheet open for every album that needs it. @param {string} id */
  function act(id) {
    albums.act = id;
    go('library');
  }
  const todos = $derived.by(() => {
    const items = [];
    const stuck = sources().filter((s) => s.stuck);
    for (const s of stuck) {
      // Where two folders have some, each says which it is.
      items.push({ id: `stuck-${s.library}`, n: s.stuck, title: `${s.stuck === 1 ? 'album wasn’t' : 'albums weren’t'} ${s.mode === 'copy' ? 'copied' : 'moved'} into the library`, meta: `${stuck.length > 1 ? `From ${s.folder}: ` : ''}Identify says why, for each.`, dot: 'is-warn', go: () => ((identifyIn.id = s.library), (identifyIn.show = 'stuck'), go('identify')) });
    }
    // Damaged releases that wait for a choice (decision 0127).
    for (const s of sources().filter((x) => x.waits)) {
      items.push({ id: `damaged-${s.library}`, n: s.waits, title: s.waits === 1 ? 'damaged release to decide about' : 'damaged releases to decide about', meta: `${s.waits === 1 ? 'It isn’t' : 'They aren’t'} ${s.mode === 'copy' ? 'copied' : 'moved'} until you choose what happens to ${s.waits === 1 ? 'it' : 'them'}.`, dot: 'is-warn', go: () => ((identifyIn.id = s.library), (identifyIn.show = 'damaged'), go('identify')) });
    }
    const inUse = incoming ? (incoming.sure ?? 0) + (incoming.picked ?? 0) : 0;
    const inPick = incoming ? (incoming.review ?? 0) + (incoming.working ?? 0) + (incoming.failed ?? 0) : 0;
    if (library?.watch?.library && inUse + inPick) {
      const watched = library.watch.library;
      items.push({
        id: 'incoming',
        n: inUse + inPick,
        title: inUse + inPick === 1 ? `new album in ${library.watch.folder}` : `new albums in ${library.watch.folder}`,
        meta: `${[inUse ? `${inUse} with a match` : '', inPick ? `${inPick} to pick a release for` : ''].filter(Boolean).join(', ')}. Used, ${inUse + inPick === 1 ? 'it moves' : 'they move'} into ${library.name}.`,
        dot: 'is-match',
        go: () => {
          showLibrary(watched);
          go('identify');
        },
      });
    }
    const untagged = sections.untagged?.findings.length ?? 0;
    if (untagged) items.push({ id: 'untagged', n: untagged, title: untagged === 1 ? 'album without any tags' : 'albums without any tags', meta: 'Edit them, or identify them if a release can be found.', dot: 'is-warn', go: () => show('untagged') });
    const split = sections.split?.findings ?? [];
    if (split.length) items.push({ id: 'split', n: split.length, title: split.length === 1 ? 'album split across folders' : 'albums split across folders', meta: split.slice(0, 2).map((f) => report?.albums[f.album]?.title ?? f.album).join(', '), dot: 'is-warn', go: () => show('split') });
    const broken = sections.unreadable?.findings ?? [];
    if (broken.length) items.push({ id: 'unreadable', n: broken.length, title: broken.length === 1 ? 'file that doesn’t play' : 'files that don’t play', meta: broken.length === 1 ? 'Put it in quarantine, or leave it as it is.' : 'Put them in quarantine, or leave them as they are.', dot: 'is-warn', go: () => show('unreadable') });
    return items;
  });
  const toGo = $derived(sources().filter((s) => s.ready));
  const due = $derived((toIdentify?.n ? 1 : 0) + toGo.length + actions.filter((a) => a.on).length + todos.length + upkeep.length);


  async function checkNow() {
    const check = await checkLibrary();
    if (check) say(checkSaid(check));
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <span class="gx-label">Library</span>
      <h1 class="cq-h1">{library?.name ?? ''}</h1>
      {#if library && described}
        <!-- Joined with a non-breaking space before each dot, so a wrapped line never starts with
             one. How much it holds is in the figures below, once they are read. -->
        <p class="ho-facts">{[...(hero.length ? [] : [count(library.counts.albums, 'album'), count(library.counts.files, 'track'), size(library.counts.bytes)]), described.mode, `read by ${described.players}`].join('\u00a0· ')}</p>
      {/if}
      <p class="cq-hint" style="margin-top: 4px;">
        {#if check?.finished && checkFailed(check.scan)}Couldn’t be checked {when(check.finished)}: its folder couldn’t be read{:else if check?.finished}Checked {when(check.finished)} · the check writes nothing{:else if check?.active}Checking now · nothing is changed{:else if lib.jobsLoaded}Not checked yet{/if}
      </p>
      {#if check?.finished && leftOut}<p class="cq-hint" style="margin-top: 4px;">{leftOut.about} <button type="button" class="cq-linkbtn" style="text-decoration: underline;" onclick={() => show('bins')}>Show them</button></p>{/if}
    </div>
    <div class="cq-row ho-pagehead-acts">
      <button type="button" class="cq-btn cq-btn--quiet" disabled={!!check?.active} onclick={() => (sheet = 'check')}>{report || check?.finished ? 'Check again' : 'Check the library'}</button>
      <!-- Identify, where new music starts (decision 0079). -->
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => go('identify')}>Open Identify</button>
    </div>
  </div>

  <EmptyNotice />
  <div class="hc-cols">
    <div class="cq-stack hc-main">
      {#if cards.length}
        {#if hero.length}
          <section class="hc-hero" aria-label="The library in figures">
            {#each hero as [num, label] (label)}
              <div class="cq-tile"><span class="cq-tile__num">{num}</span><span class="cq-tile__label">{label}</span></div>
            {/each}
          </section>
        {/if}
        {#if facts?.formats.length}<p class="cq-hint" style="margin: 0;">Tap a bar or a mood to see those albums in the Library.</p>{/if}
        <div class="hc-grid">
          {#each cards as k (k.title)}
            <section class="hc-fact" aria-label={k.title}>
              <h2>{k.title}</h2>
              <p class="hc-note">{k.note}</p>
              {#if k.kind === 'bars' && k.rows.length}
                <div class="hc-bars">
                  {#each k.rows as r, i (i)}
                    <button type="button" class="hc-barrow" title="{k.title}: {r.label} · {r.value}" onclick={() => openLibrary(r.cond)}
                      ><span>{r.label}</span><span class="hc-track"><i style="width: {r.pct};"></i></span><b>{r.value}</b></button
                    >
                  {/each}
                </div>
              {:else if k.kind === 'cols' && k.rows.length}
                <div class="hc-cols-chart">
                  {#each k.rows as r, i (i)}
                    <button type="button" class="hc-col" title="{k.title}: {r.label} · {r.value}" aria-label="{k.title}: {r.label}, {r.value}" onclick={() => openLibrary(r.cond)}><i style="height: {r.pct};"></i></button>
                  {/each}
                </div>
                <div class="hc-axis">{#each k.rows as r, i (i)}<span>{r.label}</span>{/each}</div>
              {:else if k.kind === 'chips' && k.rows.length}
                <div class="hc-chips">
                  {#each k.rows as r, i (i)}
                    <button type="button" class="hc-chip" onclick={() => openLibrary(r.cond)}>{r.label} <b>{r.value}</b></button>
                  {/each}
                </div>
              {:else if k.kind === 'keys' && k.keys?.length}
                <div class="hc-legend">{#each k.legend ?? [] as [color, text] (text)}<span><i style="background: {color};"></i>{text}</span>{/each}</div>
                <div class="hc-keys">
                  {#each k.keys as c (c.name)}
                    <div class="hc-key">
                      <button type="button" class="hc-keyhalf is-up" title={c.major} aria-label={c.major} disabled={!c.majorCond.values?.length} onclick={() => openLibrary(c.majorCond)}><i style="height: {c.up}; background: {MAJOR};"></i></button>
                      <span class="hc-keyaxis"></span>
                      <button type="button" class="hc-keyhalf is-down" title={c.minor} aria-label={c.minor} disabled={!c.minorCond.values?.length} onclick={() => openLibrary(c.minorCond)}><i style="height: {c.down}; background: {MINOR};"></i></button>
                      <span class="hc-keyname">{c.name}</span>
                    </div>
                  {/each}
                </div>
              {:else if k.kind === 'radar' && k.spokes?.length}
                <div class="hc-radar">
                  <svg viewBox="0 0 100 100" aria-hidden="true">
                    {#each k.rings ?? [] as ring, i (i)}<polygon points={ring} class="hc-ring" />{/each}
                    {#each k.ends ?? [] as [x, y], i (i)}<line x1="50" y1="50" x2={x} y2={y} class="hc-ring" />{/each}
                    <polygon points={k.shape} class="hc-shape" />
                    {#each k.points ?? [] as [x, y], i (i)}<circle cx={x} cy={y} r="1.6" class="hc-point" />{/each}
                  </svg>
                  {#each k.spokes as s (s.label)}
                    <button type="button" class="hc-spoke" style="left: {s.x}; top: {s.y}; transform: {s.anchor};" title="Moods: {s.label} · {s.pct} of analysed tracks" onclick={() => openLibrary(s.cond)}>{s.label}<b>{s.pct}</b></button>
                  {/each}
                </div>
              {:else if k.kind === 'lyrics'}
                {#if k.stack?.length}<div class="hc-stack" aria-hidden="true">{#each k.stack as part, i (i)}<i style="flex: {part.n} 1 0; background: {part.color};"></i>{/each}</div>{/if}
                <div class="hc-bars">
                  {#each k.rows as r, i (i)}
                    <button type="button" class="hc-barrow" title="{k.title}: {r.label} · {r.value}" onclick={() => openLibrary(r.cond)}
                      ><span>{r.label}</span><span class="hc-track"><i style="width: {r.pct}; background: {r.color};"></i></span><b>{r.value}</b></button
                    >
                  {/each}
                </div>
              {/if}
              {#if k.split}<p class="hc-split">{k.split}</p>{/if}
            </section>
          {/each}
        </div>
      {:else if !facts}
        <ListWait what="library’s figures" path="/facts" failed={ours && figures.failed} again={loadFacts} />
      {:else if !check?.active && !report && lib.reportOf === library?.id}
        <section class="cq-card" style="gap: 14px; align-items: flex-start;">
          <h2 class="cq-h2">Not checked yet</h2>
          <p class="cq-sub" style="margin: 0;">A check reads every file’s tags and covers, and changes nothing. Then Home shows the library’s facts and its health: what is missing, what disagrees and what is split.</p>
          <button type="button" class="cq-btn cq-btn--primary" onclick={() => (sheet = 'check')}>Check the library</button>
        </section>
      {/if}

      {#if waitsOutside}
        <MovingCard />
      {:else}
        <!-- One that couldn't be read is said also beside the one from before. -->
        {#if lib.reportFailed || (!report && lib.reportOf !== library?.id)}<ListWait line what="health report" path="/report" failed={lib.reportFailed} again={loadReport} />{/if}
        {#if report}<Report bind:open />{/if}
      {/if}
    </div>

    <aside class="hc-rail" aria-label="How things stand">
      <section class="cq-card" aria-label="Running now">
        <div class="cq-row" style="justify-content: space-between;"><SectionLabel>Now</SectionLabel><button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Jobs</button></div>
        <div><RunningNow compact /></div>
        {#if library?.watch?.folder}
          <p class="hc-watch"><span class="ho-dot is-match"></span><span>Watching <span class="cq-path">{library.watch.folder}</span> {library.watch.every === 60 ? 'every hour' : library.watch.every === 1 ? 'every minute' : `every ${library.watch.every} minutes`}</span></p>
        {/if}
      </section>

      <section class="cq-card" aria-label="To do">
        <SectionLabel count={due}>To do</SectionLabel>
        {#if standingShown && toIdentify}
          <!-- Identify first, then what each of Library's actions could do (decision 0083). -->
          {#if toIdentify.n}
            <button type="button" class="hc-id" onclick={() => go('identify')}>
              <span class="ho-num">{fmt(toIdentify.n)}</span>
              <span class="hc-todo__main"><span class="hc-todo__title">{toIdentify.n === 1 ? 'album to identify' : 'albums to identify'}</span><span class="hc-todo__meta">{toIdentify.meta}</span></span>
              <span class="hc-chev" aria-hidden="true"></span>
            </button>
          {:else}
            <div class="hc-id is-off">
              <span class="ho-num">0</span>
              <span class="hc-todo__main"><span class="hc-todo__title">Nothing to identify</span><span class="hc-todo__meta">{outside ? 'Every folder is identified. New ones show up in Identify after the next check.' : 'Every album is in Library. New folders show up in Identify after the next check.'}</span></span>
            </div>
          {/if}
          <!-- Then those identified that are still to go into the library (decision 0092). -->
          {#each toGo as s (s.library)}
            <button type="button" class="hc-id" onclick={() => ((identifyIn.id = s.library), (identifyIn.show = 'todo'), go('identify'))}>
              <span class="ho-num">{fmt(s.ready)}</span>
              <span class="hc-todo__main"><span class="hc-todo__title">{s.ready === 1 ? 'album' : 'albums'} to {s.mode} into the library</span><span class="hc-todo__meta">Identified, and {s.mode === 'copy' ? 'not in' : 'still outside'} <span class="cq-path">{s.copy_to}</span>.</span></span>
              <span class="hc-chev" aria-hidden="true"></span>
            </button>
          {/each}
          {#if !identified.length && !toGo.length}
            <p class="cq-hint" style="margin: 0;">Rename, Covers and the other actions start once the first album is in Library.</p>
          {:else if identified.length}
          <p class="hc-sub">Of the {count(identified.length, 'album')} {toGo.length || sources().length ? 'in Library' : 'identified'}</p>
          <div>
            {#each actions as a (a.id)}
              {#if a.on}
                <button type="button" class="hc-todo {a.busy ? 'is-busy' : ''}" aria-label="{a.label}: {a.says}" onclick={() => act(a.id)}>
                  <span class="hc-ico" style="background: {COLOR[a.id]}26;">{@html icon(a.id)}</span>
                  <span class="hc-todo__main"><span class="hc-todo__title">{a.label}</span><span class="hc-todo__meta">{a.says}</span></span>
                  <span class="hc-chev" aria-hidden="true"></span>
                </button>
              {:else}
                <div class="hc-todo is-off">
                  <span class="hc-ico" style="background: {COLOR[a.id]}26;">{@html icon(a.id)}</span>
                  <span class="hc-todo__main"><span class="hc-todo__title">{a.label}</span><span class="hc-todo__meta">{a.says}</span></span>
                </div>
              {/if}
            {/each}
          </div>
          {/if}
        {/if}
        {#if todos.length || upkeep.length}
          <div class={standingShown ? 'hc-other' : ''}>
            {#each todos as t (t.id)}
              <button type="button" class="hc-todo" onclick={t.go}>
                <span class="ho-dot {t.dot} hc-dot"></span>
                <span class="hc-todo__main"><span class="hc-todo__title">{t.n} {t.title}</span><span class="hc-todo__meta">{t.meta}</span></span>
                <span class="hc-chev" aria-hidden="true"></span>
              </button>
            {/each}
            {#each upkeep as u, i (i)}
              <button type="button" class="hc-todo" onclick={() => go(u.page)}>
                <span class="ho-dot is-upkeep hc-dot"></span>
                <span class="hc-todo__main"><span class="hc-todo__title">{u.title}</span><span class="hc-todo__meta">{u.meta}</span></span>
                <span class="hc-chev" aria-hidden="true"></span>
              </button>
            {/each}
          </div>
        {:else if !standingShown && !lost}
          <p class="cq-hint" style="margin: 0;">{!read ? 'Reading what is to do…' : `Nothing waits for you${report ? '' : ' yet'}.`}</p>
        {/if}
        {#if lost}<ListWait line what="list of what is to do" failed again={readAgain} />{/if}
      </section>

      {#if report && !waitsOutside}
        <section class="cq-card" aria-label="Health">
          <SectionLabel>Health</SectionLabel>
          <div class="hc-ring">
            <svg width="72" height="72" viewBox="0 0 72 72" aria-hidden="true"
              ><circle cx="36" cy="36" r="30" fill="none" stroke="var(--track)" stroke-width="8" /><circle
                cx="36"
                cy="36"
                r="30"
                fill="none"
                stroke="var(--accent-lms)"
                stroke-width="8"
                stroke-linecap="round"
                stroke-dasharray="{ring} 189"
                transform="rotate(-90 36 36)"
              /></svg
            >
            <div class="cq-stack" style="gap: 2px;"><b>{fmt(healthy)}</b><span class="cq-hint">of {count(report.summary.albums, 'album')} pass every check</span></div>
          </div>
          <div>
            {#each checks as c (c.id)}
              <button type="button" class="hc-check" disabled={!c.n && !c.error} onclick={() => show(c.id)}>
                <span class="ho-dot {c.n || c.error ? 'is-warn' : 'is-match'}"></span>
                <span>{c.title}</span>
                <span class="hc-check__n {c.n ? '' : 'is-ok'}">{c.error ? 'couldn’t run' : c.n ? fmt(c.n) : 'none'}</span>
              </button>
            {/each}
          </div>
          <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start;" onclick={() => document.getElementById('report')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>The full health report</button>
        </section>
      {/if}
    </aside>
  </div>
</div>

{#if sheet === 'check'}
  <CheckSheet go={checkNow} close={() => (sheet = '')} />
{/if}

<style>
  .hc-cols { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 20px; align-items: start; }
  .hc-main { gap: 16px; min-width: 0; }
  .hc-rail { display: flex; flex-direction: column; gap: 14px; position: sticky; top: 16px; min-width: 0; }
  .hc-rail .cq-card { gap: 10px; }
  .hc-hero { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
  .hc-hero .cq-tile__num { font-size: 24px; overflow-wrap: anywhere; }
  .hc-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; align-items: start; }
  .hc-fact { display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); min-width: 0; }
  .hc-fact h2 { margin: 0; font-size: 16px; color: var(--ink); }
  .hc-note { margin: -6px 0 0; font-size: 13px; color: var(--ink-quiet); }
  .hc-bars { display: flex; flex-direction: column; gap: 2px; }
  .hc-barrow { display: grid; grid-template-columns: minmax(0, 8em) minmax(0, 1fr) auto; gap: 10px; align-items: center; min-height: 36px; padding: 0 4px; border: 0; border-radius: 8px; background: transparent; color: var(--ink-body); font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
  .hc-barrow:hover { background: var(--fill-raised); }
  .hc-barrow > span:first-child { overflow-wrap: anywhere; }
  .hc-track { height: 8px; border-radius: 4px; background: var(--track); overflow: hidden; }
  .hc-track i { display: block; height: 100%; border-radius: 4px; background: var(--accent-lms); }
  .hc-barrow b { font: 600 13px var(--font-mono); color: var(--ink-body); text-align: right; white-space: nowrap; }
  .hc-cols-chart { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 4px; align-items: end; height: 120px; }
  .hc-col { display: flex; flex-direction: column; justify-content: flex-end; height: 100%; padding: 0; border: 0; background: transparent; cursor: pointer; border-radius: 6px; }
  .hc-col:hover { background: var(--fill-raised); }
  .hc-col i { display: block; width: 100%; border-radius: 4px 4px 0 0; background: var(--accent-lms); }
  .hc-axis { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 4px; margin-top: -6px; }
  .hc-axis span { font: 600 11px var(--font-mono); color: var(--ink-quiet); text-align: center; overflow-wrap: anywhere; }
  .hc-chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .hc-chip { display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 14px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: transparent; color: var(--ink); font: inherit; font-size: 14px; cursor: pointer; }
  .hc-chip:hover { background: var(--fill-raised); }
  .hc-chip b { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .hc-split { margin: 0; font-size: 14px; color: var(--ink-muted); }
  .hc-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; color: var(--ink-muted); }
  .hc-legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
  .hc-keys { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 3px; }
  .hc-key { display: grid; grid-template-rows: 76px 2px 76px auto; min-width: 0; }
  .hc-keyhalf { display: flex; justify-content: center; padding: 0; border: 0; border-radius: 6px; background: transparent; cursor: pointer; }
  .hc-keyhalf:disabled { cursor: default; }
  .hc-keyhalf:not(:disabled):hover { background: var(--fill-raised); }
  .hc-keyhalf.is-up { align-items: flex-end; }
  .hc-keyhalf.is-down { align-items: flex-start; }
  .hc-keyhalf i { display: block; width: 70%; }
  .hc-keyhalf.is-up i { border-radius: 4px 4px 0 0; }
  .hc-keyhalf.is-down i { border-radius: 0 0 4px 4px; }
  .hc-keyaxis { background: var(--line-strong); }
  .hc-keyname { padding-top: 4px; font: 600 11px var(--font-mono); color: var(--ink-quiet); text-align: center; white-space: nowrap; }
  .hc-radar { position: relative; width: 100%; max-width: 300px; aspect-ratio: 1; margin: 0 auto; }
  .hc-radar svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .hc-ring { fill: none; stroke: var(--track); stroke-width: 1; vector-effect: non-scaling-stroke; }
  .hc-shape { fill: rgba(0, 168, 136, 0.28); stroke: #00a888; stroke-width: 2; stroke-linejoin: round; vector-effect: non-scaling-stroke; }
  .hc-point { fill: #00a888; stroke: var(--bg-panel); stroke-width: 2; vector-effect: non-scaling-stroke; }
  .hc-spoke { position: absolute; display: flex; flex-direction: column; align-items: center; padding: 2px 4px; border: 0; border-radius: 6px; background: transparent; color: var(--ink-body); font: inherit; font-size: 12px; line-height: 1.15; white-space: nowrap; cursor: pointer; }
  .hc-spoke:hover { background: var(--fill-raised); }
  .hc-spoke b { font: 600 11px var(--font-mono); color: var(--ink-quiet); }
  .hc-stack { display: flex; gap: 2px; height: 14px; border-radius: 7px; overflow: hidden; }
  .hc-stack i { display: block; height: 100%; }
  .hc-todo { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; width: 100%; min-height: 56px; padding: 10px 0; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; box-sizing: border-box; }
  .hc-todo:last-child { border-bottom: 0; }
  .hc-todo.is-off { cursor: default; }
  .hc-todo.is-off .hc-ico { opacity: 0.5; }
  .hc-todo.is-off .hc-todo__title { font-weight: 500; color: var(--ink-muted); }
  .hc-todo.is-busy .hc-todo__meta { color: var(--accent-lms); }
  .hc-ico { flex: none; display: grid; place-items: center; width: 32px; height: 32px; border-radius: 10px; }
  .hc-ico :global(svg) { width: 18px; height: 18px; display: block; }
  .hc-dot { margin: 0 11px; }
  .hc-chev { width: 7px; height: 7px; margin-right: 4px; border-right: 2px solid var(--ink-quiet); border-top: 2px solid var(--ink-quiet); transform: rotate(45deg); }
  .hc-id { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; width: 100%; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: rgba(126, 214, 188, 0.07); color: inherit; font: inherit; text-align: left; cursor: pointer; box-sizing: border-box; }
  .hc-id.is-off { background: transparent; border-style: dashed; cursor: default; }
  .hc-id .ho-num { min-width: 0; font-size: 26px; text-align: left; }
  .hc-id.is-off .ho-num { color: var(--ink-quiet); }
  .hc-sub { margin: 8px 0 -2px; font-size: 12px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--ink-quiet); }
  .hc-other { margin-top: 6px; padding-top: 4px; border-top: 1px solid var(--line-strong); }
  .hc-todo__main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .hc-todo__title { font-weight: 600; overflow-wrap: anywhere; }
  .hc-todo__meta { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .hc-watch { display: flex; gap: 10px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--fill); font-size: 14px; color: var(--ink-body); overflow-wrap: anywhere; }
  .hc-ring { display: flex; gap: 16px; align-items: center; }
  .hc-ring svg { flex: none; }
  .hc-ring b { font: 700 28px var(--font-mono); color: var(--ink); }
  .hc-check { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: center; width: 100%; min-height: 44px; padding: 6px 0; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--ink-body); font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
  .hc-check:disabled { cursor: default; }
  .hc-check:last-child { border-bottom: 0; }
  .hc-check__n { font: 600 13px var(--font-mono); color: var(--ink); }
  .hc-check__n.is-ok { color: var(--ink-quiet); font-weight: 400; }
  @media (max-width: 1100px) {
    .hc-cols { grid-template-columns: minmax(0, 1fr); }
    .hc-rail { position: static; order: -1; }
    .hc-hero { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  }
  @media (max-width: 760px) {
    .hc-grid { grid-template-columns: minmax(0, 1fr); }
    .hc-hero { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
</style>
