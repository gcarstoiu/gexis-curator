<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Home, the library first (option C on the design canvas, version 136; decision 0056): the
     library's facts fill the page, each opening its albums in the Library; what runs, what to
     do and the health checks sit in a rail beside them, above them on a phone; the full
     health report folded below. The health report's old address opens it here. -->
<script>
  import { onMount, tick, untrack } from 'svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { api } from '../lib/api.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, current, latestCheck, checkLibrary, describeLibrary, showLibrary, when } from '../lib/library.svelte.js';
  import { match, matching } from '../lib/matching.svelte.js';
  import { size } from '../lib/applying.svelte.js';
  import MatchSheet from './shared/MatchSheet.svelte';
  import CheckSheet from './shared/CheckSheet.svelte';
  import ArtistsSheet from './shared/ArtistsSheet.svelte';
  import AnalyseSheet from './shared/AnalyseSheet.svelte';
  import RunningNow from './shared/RunningNow.svelte';
  import FindLyricsSheet from './shared/FindLyricsSheet.svelte';
  import { lyrics, loadLyrics } from '../lib/lyrics.svelte.js';
  import { sound, loadSound, loadLibrarySound } from '../lib/sound.svelte.js';
  import { artists, loadArtists } from '../lib/artists.svelte.js';
  import Report from './home/Report.svelte';
  import { count } from './home/home.js';
  import { filter, khz } from '../lib/filters.svelte.js';

  /** @type {{ report?: boolean }} */
  let { report: atReport = false } = $props();

  let sheet = $state(/** @type {'' | 'match' | 'check' | 'artists' | 'analyse' | 'lyrics'} */ (''));
  /** Which checks of the report are open. @type {Record<string, boolean>} */
  let open = $state({});

  const library = $derived(current());
  const described = $derived(library ? describeLibrary(library) : null);
  const check = $derived(latestCheck());
  const report = $derived(lib.report);

  // What a match would take, and what isn't about albums: the AcoustID key, plugin
  // updates and undo's space. Asked again when a job ends.
  /** @type {any} */
  let plan = $state(null);
  /** @type {Record<string, number> | null} */
  let incoming = $state(null);
  /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
  let upkeep = $state([]);
  async function loadAside() {
    if (!library) return;
    const [planned, keys, plugins, undo] = await Promise.all([
      api(`/api/libraries/${library.id}/match/plan`),
      api('/api/keys'),
      api('/api/plugins'),
      api('/api/undo'),
    ]);
    if (planned.status === 200) plan = planned.data;
    // Albums that came into the watched folder (decision 0056): what waits for them.
    const watched = library.watch?.library;
    if (watched) {
      const { status, data } = await api(`/api/libraries/${watched}/proposals?counts=1`);
      incoming = status === 200 ? data.counts : null;
    } else incoming = null;
    loadFacts();
    loadArtists();
    loadSound();
    loadLibrarySound();
    loadLyrics();
    /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
    const items = [];
    if (keys.status === 200 && !keys.data.acoustid?.set) {
      items.push({ title: 'Add your AcoustID key', meta: 'Files with wrong or missing tags can’t be identified by their sound until a key is added.', page: 'settings', action: 'Settings' });
    }
    if (plugins.status === 200) {
      for (const p of plugins.data.plugins.filter((/** @type {any} */ p) => p.update && !p.blocked)) {
        items.push({ title: `${p.name} ${p.update} is out`, meta: `You have ${p.version}, from the plugin catalogue.`, page: 'plugins', action: 'Plugins' });
      }
    }
    if (undo.status === 200 && undo.data.albums) {
      items.push({ title: `Undo records use ${size(undo.data.bytes)}`, meta: `For ${count(undo.data.albums, 'album')} written, kept until you clear them.`, page: 'settings', action: 'Settings' });
    }
    upkeep = items;
  }
  onMount(loadAside);
  // Again when another library is shown, or a job ends.
  const finishedJobs = $derived(lib.jobs.filter((j) => j.state === 'finished').length);
  $effect(() => {
    void library?.id;
    void finishedJobs;
    untrack(loadAside);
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

  // What applying the preview would bring, for the to-dos.
  const sections = $derived(Object.fromEntries((report?.sections ?? []).map((x) => [x.section, x])));
  /** @param {string} id */
  const flagged = (id) => new Set((sections[id]?.findings ?? []).map((f) => f.album));
  const waitingToApply = $derived(match.proposals.filter((p) => ['sure', 'picked', 'edited'].includes(p.state)));
  const gainIds = $derived.by(() => {
    const without = flagged('unmatched');
    return waitingToApply.filter((p) => p.release && (p.chosen?.source ?? 'MusicBrainz') === 'MusicBrainz' && without.has(p.folder)).length;
  });
  const gainCovers = $derived.by(() => {
    const without = flagged('artwork');
    return waitingToApply.filter((p) => p.cover && without.has(p.folder)).length;
  });

  /** The albums the report lists under any check. */
  const flaggedAll = $derived(new Set((report?.sections ?? []).flatMap((x) => x.findings.map((f) => f.album))));
  const checks = $derived((report?.sections ?? []).map((x) => ({ id: x.section, title: x.title, n: new Set(x.findings.map((f) => f.album)).size, error: !!x.error })));
  const healthy = $derived(report ? Math.max(0, report.summary.albums - flaggedAll.size) : 0);
  const ring = $derived(report?.summary.albums ? (2 * Math.PI * 30 * healthy) / report.summary.albums : 0);

  // The library's facts (decision 0056), from the check's index; read again when a job ends.
  /** @type {any} */
  let facts = $state(null);
  async function loadFacts() {
    if (!library) return;
    const { status, data } = await api(`/api/libraries/${library.id}/facts`);
    if (status === 200) facts = data;
  }
  const fmt = (/** @type {number} */ n) => n.toLocaleString('en-GB');
  const share = (/** @type {number} */ n, /** @type {number} */ of) => (of ? `${Math.round((100 * n) / of)}%` : '0%');
  /** Opens the Library with one condition. @param {import('../lib/filters.svelte.js').Cond} cond */
  function openLibrary(cond) {
    filter.conds = [cond];
    filter.name = null;
    go('library');
  }
  const FORMAT = /** @type {Record<string, string>} */ ({ OGG: 'Ogg Vorbis', OPUS: 'Opus', ASF: 'WMA' });
  /** @typedef {{ label: string, value: string, pct: string, cond: import('../lib/filters.svelte.js').Cond }} Row
   *  @typedef {{ title: string, note: string, kind: 'bars' | 'cols' | 'chips', rows: Row[], split?: string, empty?: string }} Card */
  /** @param {[string, number, import('../lib/filters.svelte.js').Cond, number?][]} list @returns {Row[]} */
  function rows(list) {
    const top = Math.max(1, ...list.map(([, n, , of]) => (of ? 0 : n)));
    return list.map(([label, n, cond, of]) => ({ label, value: of ? `${fmt(n)} of ${fmt(of)}` : fmt(n), pct: `${Math.max(2, Math.round((100 * n) / (of || top)))}%`, cond }));
  }
  const cards = $derived.by(() => {
    const f = facts;
    if (!f || !f.tracks) return /** @type {Card[]} */ ([]);
    const unread = f.tracks - f.unreadable - f.read;
    const later = unread > 0 ? `${fmt(unread)} ${unread === 1 ? 'track is' : 'tracks are'} read at the next check.` : '';
    const withPicture = artists.list.filter((a) => a.folder && a.has.some((x) => x === 'folder.jpg' || x === 'artist.jpg')).length;
    const withFolder = artists.list.filter((a) => a.folder).length;
    /** @type {Card[]} */
    const out = [
      { title: 'Formats', note: 'Tracks by file type.', kind: 'bars', rows: rows(f.formats.map((/** @type {any} */ x) => [FORMAT[x.format] ?? x.format, x.n, { field: 'format', values: [x.format] }])), split: `${share(f.lossless, f.tracks)} lossless` },
      { title: 'Sample rate', note: 'Tracks by sample rate.', kind: 'bars', rows: rows(f.samplerates.map((/** @type {any} */ x) => [khz(x.hz), x.n, { field: 'rate', values: [String(x.hz)] }])) },
      {
        title: 'Bit depth and bit rate',
        note: 'Lossless tracks by depth; lossy ones by bit rate.',
        kind: 'bars',
        rows: rows([
          ...f.bitdepths.map((/** @type {any} */ x) => /** @type {[string, number, any]} */ ([`${x.bits}-bit`, x.n, { field: 'depth', values: [String(x.bits)] }])),
          ...f.bitrates.map((/** @type {any} */ x) => /** @type {[string, number, any]} */ ([x.band, x.n, { field: 'bitrate', values: [x.band] }])),
        ]),
        split: `${share(f.hires, f.tracks)} of tracks are hi-res: more than 16 bits or above 48 kHz`,
      },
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
      {
        title: 'Key',
        note: f.keys.length ? 'The eight most common.' : `No track has a key yet: the sound analysis finds it. ${later}`,
        kind: 'bars',
        rows: rows(f.keys.slice(0, 8).map((/** @type {any} */ x) => [x.key, x.n, { field: 'key', values: [x.key] }])),
        split: f.major + f.minor ? `Major ${share(f.major, f.major + f.minor)} · minor ${share(f.minor, f.major + f.minor)}` : '',
      },
      {
        title: 'Moods',
        note: f.moods.length ? 'Tracks with each mood; a track can have several.' : `No track has moods yet: the sound analysis finds them, once its models are downloaded. ${later}`,
        kind: 'chips',
        rows: rows(f.moods.map((/** @type {any} */ x) => [x.mood, x.n, { field: 'mood', values: [x.mood] }])),
      },
      {
        title: 'Lyrics',
        note: 'Tracks by the lyrics they carry, in their tags or beside them.',
        kind: 'bars',
        rows: rows([
          ['Synced', f.lyrics.synced, { field: 'lyrics', values: ['synced', 'some'] }],
          ['Plain only', f.lyrics.plain, { field: 'lyrics', values: ['plain', 'some'] }],
          ['None', f.lyrics.none, { field: 'lyrics', values: ['none', 'some'] }],
        ]),
      },
      {
        title: 'Covers and pictures',
        note: 'Albums with a front cover; album artists with a picture in their folder.',
        kind: 'bars',
        rows: rows([
          ['Album covers', f.covers, { field: 'cover', values: ['folder', 'files', 'both'] }, f.albums],
          ...(withFolder ? [/** @type {[string, number, any, number]} */ (['Artist pictures', withPicture, { field: 'picture', values: ['saved'] }, withFolder])] : []),
        ]),
      },
      { title: 'Years', note: 'Albums by the decade of their year.', kind: 'cols', rows: rows(f.decades.map((/** @type {any} */ x) => [`${String(x.decade).slice(2)}s`, x.albums, { field: 'year', from: x.decade, to: x.decade + 9 }])) },
    ];
    return out;
  });
  const hero = $derived(
    facts?.tracks
      ? [
          [fmt(facts.albums), facts.albums === 1 ? 'album' : 'albums'],
          [fmt(facts.tracks), facts.tracks === 1 ? 'track' : 'tracks'],
          facts.seconds >= 3600 ? [fmt(Math.round(facts.seconds / 3600)), 'hours of music'] : [fmt(Math.round(facts.seconds / 60)), 'minutes of music'],
          [size(facts.bytes), 'on disk'],
          [share(facts.lossless, facts.tracks), 'lossless'],
          [share(facts.hires, facts.tracks), 'hi-res'],
        ]
      : [],
  );

  // What to do: what waits in the preview and in review, what a match would take, and the
  // findings only a person can fix.
  const todos = $derived.by(() => {
    const c = match.counts;
    const ready = (c.sure ?? 0) + (c.picked ?? 0) + (c.edited ?? 0);
    const review = (c.review ?? 0) + (c.working ?? 0);
    const items = [];
    const inReady = incoming ? (incoming.sure ?? 0) + (incoming.picked ?? 0) + (incoming.edited ?? 0) : 0;
    const inReview = incoming ? (incoming.review ?? 0) + (incoming.working ?? 0) + (incoming.failed ?? 0) : 0;
    if (library?.watch?.library && inReady + inReview) {
      const watched = library.watch.library;
      items.push({
        n: inReady + inReview,
        title: inReady + inReview === 1 ? `new album in ${library.watch.folder}` : `new albums in ${library.watch.folder}`,
        meta: `${[inReady ? `${inReady} ready in the preview` : '', inReview ? `${inReview} waiting in Review` : ''].filter(Boolean).join(', ')}. Applied, ${inReady + inReview === 1 ? 'it moves' : 'they move'} into ${library.name}.`,
        action: 'Show them',
        primary: false,
        go: () => {
          showLibrary(watched);
          go(inReady ? 'preview' : 'review');
        },
      });
    }
    if (ready) {
      const gains = [gainIds ? `identifies ${count(gainIds, 'album')}` : '', gainCovers ? `adds ${count(gainCovers, 'cover')}` : ''].filter(Boolean).join(' and ');
      items.push({ n: ready, title: ready === 1 ? 'album ready to apply' : 'albums ready to apply', meta: `${gains ? gains[0].toUpperCase() + gains.slice(1) + '. ' : ''}Nothing is written until you apply.`, action: 'Open the preview', primary: true, go: () => go('preview') });
    }
    if (review) items.push({ n: review, title: review === 1 ? 'album waits for review' : 'albums wait for review', meta: 'No release was close enough to choose without asking.', action: 'Review', primary: false, go: () => go('review') });
    if (c.failed) items.push({ n: c.failed, title: c.failed === 1 ? 'album to try again' : 'albums to try again', meta: 'A service was busy or couldn’t be reached.', action: 'Review', primary: false, go: () => go('review') });
    const fresh = (plan?.reasons?.new ?? 0) + (plan?.reasons?.changed ?? 0);
    if (plan?.checked && fresh) {
      const changed = plan.reasons.changed ?? 0;
      const why = [plan.reasons.new ? `${plan.reasons.new} new` : '', changed ? `${changed} changed since ${changed === 1 ? 'it was' : 'they were'} matched` : ''].filter(Boolean).join(', ');
      items.push({ n: fresh, title: fresh === 1 ? 'album not matched yet' : 'albums not matched yet', meta: `${why[0].toUpperCase()}${why.slice(1)}.`, action: 'Match', primary: false, go: () => (sheet = 'match') });
    }
    const untagged = sections.untagged?.findings.length ?? 0;
    if (untagged) items.push({ n: untagged, title: untagged === 1 ? 'album without any tags' : 'albums without any tags', meta: 'Edit them, or match them if a release can be found.', action: 'Show', primary: false, go: () => show('untagged') });
    const split = sections.split?.findings ?? [];
    if (split.length) items.push({ n: split.length, title: split.length === 1 ? 'album split across folders' : 'albums split across folders', meta: split.slice(0, 2).map((f) => report?.albums[f.album]?.title ?? f.album).join(', '), action: 'Show', primary: false, go: () => show('split') });
    // Artist pictures and biographies (Phase 15): found and waiting, or still to look up.
    const found = artists.list.filter((a) => a.state === 'found' && a.folder).length;
    if (found) items.push({ n: found, title: found === 1 ? 'artist’s picture and biography ready to write' : 'artists’ pictures and biographies ready to write', meta: 'Found and waiting in the preview, with their credits. Nothing is written until you apply.', action: 'Open the preview', primary: false, go: () => go('preview') });
    const missing = artists.plan?.artists ?? 0;
    if (missing) items.push({ n: missing, title: missing === 1 ? 'album artist without a picture or biography' : 'album artists without a picture or biography', meta: 'Looked up from your sources, in order, then waiting in the preview.', action: 'Find them', primary: false, go: () => (sheet = 'artists') });
    // The sound analysis (Phase 16): albums whose tempo, key, moods and styles aren't worked out.
    const unanalysed = sound.job ? 0 : (sound.albums ?? 0);
    if (unanalysed) items.push({ n: unanalysed, title: unanalysed === 1 ? 'album not analysed' : 'albums not analysed', meta: 'Tempo, key, moods and styles from the sound, waiting in the preview before anything is written.', action: 'Analyse', primary: false, go: () => (sheet = 'analyse') });
    // Lyrics (Phase 17), only while they are on: tracks of albums not looked up yet.
    const unlooked = lyrics.on && !lyrics.job ? lyrics.tracks : 0;
    if (unlooked) items.push({ n: unlooked, title: unlooked === 1 ? 'track not looked up for lyrics' : 'tracks not looked up for lyrics', meta: 'Looked up on LRCLIB, synced where they exist, then waiting in the preview.', action: 'Find lyrics', primary: false, go: () => (sheet = 'lyrics') });
    const broken = sections.unreadable?.findings ?? [];
    if (broken.length) items.push({ n: broken.length, title: broken.length === 1 ? 'file that can’t be read' : 'files that can’t be read', meta: 'Set it aside, or leave it as it is.', action: 'Show', primary: false, go: () => show('unreadable') });
    return items;
  });

  const matchLabel = $derived(plan?.checked && plan.albums ? `Match ${count(plan.albums, 'album')}` : 'Match new music');

  async function checkNow() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <span class="gx-label">Library</span>
      <h1 class="cq-h1">{library?.name ?? ''}</h1>
      {#if library && described}
        <!-- Joined with a non-breaking space before each dot, so a wrapped line never starts with one. -->
        <p class="ho-facts">{[count(library.counts.albums, 'album'), count(library.counts.files, 'track'), size(library.counts.bytes), described.mode, `read by ${described.players}`].join('\u00a0· ')}</p>
      {/if}
      <p class="cq-hint" style="margin-top: 4px;">
        {#if check?.finished}Checked {when(check.finished)} · the check writes nothing{:else if check?.active}Checking now · nothing is changed{:else}Not checked yet{/if}
      </p>
    </div>
    <div class="cq-row ho-pagehead-acts">
      <button type="button" class="cq-btn cq-btn--quiet" disabled={!!check?.active} onclick={() => (sheet = 'check')}>{report ? 'Check again' : 'Check the library'}</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={!!matching()} onclick={() => (sheet = 'match')}>{matchLabel}</button>
    </div>
  </div>

  <div class="hc-cols">
    <div class="cq-stack hc-main">
      {#if hero.length}
        <section class="hc-hero" aria-label="The library in figures">
          {#each hero as [num, label] (label)}
            <div class="cq-tile"><span class="cq-tile__num">{num}</span><span class="cq-tile__label">{label}</span></div>
          {/each}
        </section>
        <p class="cq-hint" style="margin: 0;">Tap a bar or a mood to see those albums in the Library.</p>
        <div class="hc-grid">
          {#each cards as k (k.title)}
            <section class="hc-fact" aria-label={k.title}>
              <h2>{k.title}</h2>
              <p class="hc-note">{k.note}</p>
              {#if k.kind === 'bars' && k.rows.length}
                <div class="hc-bars">
                  {#each k.rows as r (r.label)}
                    <button type="button" class="hc-barrow" title="{k.title}: {r.label} · {r.value}" onclick={() => openLibrary(r.cond)}
                      ><span>{r.label}</span><span class="hc-track"><i style="width: {r.pct};"></i></span><b>{r.value}</b></button
                    >
                  {/each}
                </div>
              {:else if k.kind === 'cols' && k.rows.length}
                <div class="hc-cols-chart">
                  {#each k.rows as r (r.label)}
                    <button type="button" class="hc-col" title="{k.title}: {r.label} · {r.value}" aria-label="{k.title}: {r.label}, {r.value}" onclick={() => openLibrary(r.cond)}><i style="height: {r.pct};"></i></button>
                  {/each}
                </div>
                <div class="hc-axis">{#each k.rows as r (r.label)}<span>{r.label}</span>{/each}</div>
              {:else if k.kind === 'chips' && k.rows.length}
                <div class="hc-chips">
                  {#each k.rows as r (r.label)}
                    <button type="button" class="hc-chip" onclick={() => openLibrary(r.cond)}>{r.label} <b>{r.value}</b></button>
                  {/each}
                </div>
              {/if}
              {#if k.split}<p class="hc-split">{k.split}</p>{/if}
            </section>
          {/each}
        </div>
      {:else if !check?.active && !report}
        <section class="cq-card" style="gap: 14px; align-items: flex-start;">
          <h2 class="cq-h2">Not checked yet</h2>
          <p class="cq-sub" style="margin: 0;">A check reads every file’s tags and covers, and changes nothing. Then Home shows the library’s facts and its health: what is missing, what disagrees and what is split.</p>
          <button type="button" class="cq-btn cq-btn--primary" onclick={() => (sheet = 'check')}>Check the library</button>
        </section>
      {/if}

      {#if report}
        <Report bind:open />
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
        <SectionLabel count={todos.length + upkeep.length}>To do</SectionLabel>
        {#if todos.length || upkeep.length}
          <div>
            {#each todos as t (t.title)}
              <button type="button" class="hc-todo" onclick={t.go}>
                <span class="ho-num">{t.n}</span>
                <span class="hc-todo__main"><span class="hc-todo__title">{t.title}</span><span class="hc-todo__meta">{t.meta}</span></span>
              </button>
            {/each}
            {#each upkeep as u (u.title)}
              <button type="button" class="hc-todo" onclick={() => go(u.page)}>
                <span class="ho-dot is-upkeep" style="margin: 0 6px;"></span>
                <span class="hc-todo__main"><span class="hc-todo__title">{u.title}</span><span class="hc-todo__meta">{u.meta}</span></span>
              </button>
            {/each}
          </div>
        {:else}
          <p class="cq-hint" style="margin: 0;">Nothing waits for you{report ? '' : ' yet'}.</p>
        {/if}
      </section>

      {#if report}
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
                <span class="hc-check__n {c.n ? '' : 'is-ok'}">{c.error ? 'failed' : c.n ? fmt(c.n) : 'none'}</span>
              </button>
            {/each}
          </div>
          <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start;" onclick={() => document.getElementById('report')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>The full health report</button>
        </section>
      {/if}
    </aside>
  </div>
</div>

{#if sheet === 'match' && library}
  <MatchSheet library={library.id} close={() => (sheet = '')} />
{:else if sheet === 'check'}
  <CheckSheet go={checkNow} close={() => (sheet = '')} />
{:else if sheet === 'artists'}
  <ArtistsSheet close={() => (sheet = '')} />
{:else if sheet === 'analyse'}
  <AnalyseSheet close={() => (sheet = '')} />
{:else if sheet === 'lyrics'}
  <FindLyricsSheet close={() => (sheet = '')} />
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
  .hc-todo { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 12px; align-items: center; width: 100%; padding: 10px 0; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .hc-todo:last-child { border-bottom: 0; }
  .hc-todo .ho-num { font-size: 18px; }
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
