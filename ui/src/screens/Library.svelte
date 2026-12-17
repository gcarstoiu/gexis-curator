<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Library page (design/screens/Library.dc.html, canvas version 82; decision 0040; named
     Library by George on 16 December 2026):
     every album of the library shown, by album, artist, genre, year or folder, as covers
     or a list, sorted, filtered and searched. An album opens beside the list on a wide
     screen and in its place on a phone. Edit opens the editor; Select picks several to
     edit together or match again. Filters of saved conditions, the Artists view and an
     artist's page (Filters.dc.html, canvas version 127; decision 0053). -->
<script>
  import { onMount, untrack } from 'svelte';
  import CheckSheet from './shared/CheckSheet.svelte';
  import LookUpSheet from './shared/LookUpSheet.svelte';
  import MatchSheet from './shared/MatchSheet.svelte';
  import EditSheet from './shared/EditSheet.svelte';
  import BulkEditSheet from './shared/BulkEditSheet.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { lib, current, latestCheck, checkLibrary, when } from '../lib/library.svelte.js';
  import { match, region } from '../lib/matching.svelte.js';
  import { albums, loadAlbums, loadAlbum, loadTags, searchTracks, coverUrl, status } from '../lib/albums.svelte.js';
  import { releaseFacts } from '../lib/tags.js';
  import FilterBar from './library/FilterBar.svelte';
  import ArtistGrid from './library/ArtistGrid.svelte';
  import ArtistPage from './library/ArtistPage.svelte';
  import { artists as artistInfo, loadArtists } from '../lib/artists.svelte.js';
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
  /** @type {string | null} */
  let sel = $state(null);
  let picking = $state(false);
  /** @type {string[]} */
  let picked = $state([]);
  let cap = $state(STEP);
  /** @type {Record<string, string>} */
  let found = $state({});
  /** @type {string[] | null} */
  let matching = $state(null);
  // Look-ups for chosen albums (rc.6 findings): the folders the sheet is for.
  let lookingUp = $state(/** @type {{ folders: string[], artist?: string } | null} */ (null));
  let asking = $state(false);
  /** @type {{ folder: string, browse: boolean } | null} */
  let editing = $state(null);
  /** @type {string[] | null} */
  let together = $state(null);
  /** @type {Record<string, boolean>} */
  let broken = $state({});

  onMount(loadAlbums);
  // Again when another library is shown, a check finishes, or a proposal changes.
  const check = $derived(latestCheck());
  $effect(() => {
    void library?.id;
    void check?.finished;
    void match.proposals;
    untrack(loadAlbums);
  });
  $effect(() => {
    if (library && albums.library !== library.id) untrack(() => ((sel = null), (picked = []), (picking = false), (artistOpen = null)));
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

  const want = $derived(q.trim().toLocaleLowerCase());
  /** Why an album matches the search: '' for its name, artist, genre or folder. @param {Album} a */
  function why(a) {
    if (!want) return '';
    const text = [a.title, a.artist, a.genre, a.folder].join('\n').toLocaleLowerCase();
    if (text.includes(want)) return '';
    return found[a.folder] ?? null;
  }
  const searched = $derived(albums.list.filter((a) => why(a) !== null));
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
    /** @param {string} name */
    const picture = (name) => {
      const who = byName.get((name ?? '').toLocaleLowerCase());
      if (!who) return 'none';
      if (who.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg')) return 'saved';
      if (who.state === 'found') return 'found';
      return who.folder ? 'none' : 'nofolder';
    };
    return { sections, titles, picture, now: clock };
  });
  /** @param {string} x @param {string} y */
  const text = (x, y) => (x === '' ? (y === '' ? 0 : 1) : y === '' ? -1 : x.localeCompare(y, undefined, { sensitivity: 'base' }));
  const ORDER = /** @type {Record<string, (x: Album, y: Album) => number>} */ ({
    artist: (x, y) => text(x.artist, y.artist) || (x.year ?? 9999) - (y.year ?? 9999) || text(x.title, y.title),
    album: (x, y) => text(x.title, y.title),
    new: (x, y) => (y.year ?? -1) - (x.year ?? -1) || text(x.title, y.title),
    old: (x, y) => (x.year ?? 9999) - (y.year ?? 9999) || text(x.title, y.title),
    added: (x, y) => (y.added ?? '').localeCompare(x.added ?? '') || text(x.title, y.title),
  });
  const shown = $derived([...applied(searched, filter.conds, ctx)].sort(ORDER[sort]));

  /** @param {string} folder */
  const parent = (folder) => (folder.includes('/') ? folder.slice(0, folder.lastIndexOf('/')) : '');
  /** @param {string} folder */
  const leaf = (folder) => folder.slice(folder.lastIndexOf('/') + 1) || folder;
  const KEY = /** @type {Record<string, (a: Album) => string>} */ ({
    artists: (a) => a.artist || 'No artist tag',
    genres: (a) => a.genre || 'No genre',
    years: (a) => (a.year ? `${Math.floor(a.year / 10) * 10}s` : 'No year'),
    folders: (a) => `${library?.folder ?? ''}${parent(a.folder) ? '/' + parent(a.folder) : ''}`,
  });
  // The album artists' pictures and biographies (Phase 15, 0044): for the Artists view, an
  // artist's page and the Artist picture condition.
  $effect(() => {
    void library?.id;
    untrack(loadArtists);
  });
  const byName = $derived(new Map(artistInfo.list.map((a) => [a.name.toLocaleLowerCase(), a])));
  let artistOpen = $state(/** @type {string | null} */ (null));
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
        .sort((x, y) => last(x) - last(y) || (view === 'years' ? y.localeCompare(x) : x.localeCompare(y, undefined, { sensitivity: 'base' })))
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
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** @param {Album} a */
  function meta(a) {
    if (view === 'folders') return leaf(a.folder);
    return [a.artist || 'No artist tag', a.year].filter(Boolean).join(' · ');
  }
  const artists = $derived(new Set(albums.list.filter((a) => a.artist && a.artist !== 'Various Artists').map((a) => a.artist)).size);
  const checkedAt = $derived(check?.finished ?? lib.report?.created ?? null);
  const unchecked = $derived(albums.loaded && albums.list.length === 0 && !checkedAt);
  const headline = $derived(
    [
      library?.name ?? '',
      albums.list.length ? `${count(albums.list.length, 'album')} by ${count(artists, 'artist')}` : '',
      checkedAt ? `as read by the check on ${when(checkedAt)}` : 'not checked yet',
    ]
      .filter(Boolean)
      .join(' · '),
  );

  // The album open.
  const album = $derived(sel === null ? null : (albums.list.find((a) => a.folder === sel) ?? null));
  // Its release, read from the files when it opens (Phase 14, decision 0042).
  let release = $state(/** @type {{ folder: string, facts: string[][], release: string } | null} */ (null));
  $effect(() => {
    const a = album;
    void a?.state;
    if (!a) return;
    untrack(() => {
      loadAlbum(a.folder);
      loadTags(a.folder).then((files) => {
        if (files && sel === a.folder) release = { folder: a.folder, ...releaseFacts(files, region) };
      });
    });
  });
  const detail = $derived(album ? (albums.details[album.folder] ?? null) : null);
  const said = $derived(album ? status(album) : null);
  /** @param {number | null} s */
  const minutes = (s) => (s ? `${Math.max(1, Math.round(s / 60))} min` : '');
  /** @param {number | null} s */
  const mmss = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}` : '');
  const tracks = $derived(
    (detail?.files ?? []).map((f) => ({
      num: f.tags.track ? String(f.tags.track) : '·',
      title: f.error ? `${f.name}: can’t be read` : (f.tags.title || f.name),
      bad: !!f.error,
      len: mmss(f.length),
    })),
  );
  // The panel's buttons follow what matching made of the album.
  const actions = $derived.by(() => {
    const a = album;
    if (!a) return [];
    const again = { label: a.matched || a.state ? 'Match again' : 'Match it', go: () => (matching = [a.folder]) };
    const edit = { label: 'Edit', go: () => (editing = { folder: a.folder, browse: false }) };
    const look = { label: 'Look up…', go: () => (lookingUp = { folders: [a.folder] }) };
    if (['working', 'editing', 'applying'].includes(a.state ?? '')) return [];
    if (['sure', 'picked', 'edited'].includes(a.state ?? '')) return [{ label: 'Open the preview', go: () => open('preview', a) }, edit, look];
    if (a.state === 'review' && a.found) return [{ label: 'Open in Review', go: () => open('review', a) }, edit];
    if (a.matched || a.state === 'review') return [edit, again, look];
    return [again, edit, look];
  });
  /** @param {'review' | 'preview'} page @param {Album} a */
  function open(page, a) {
    match.focus = a.proposal;
    go(page);
  }
  function byArtist() {
    if (!album) return;
    view = 'artists';
    artistOpen = album.artist;
    if (matchMedia('(max-width: 999px)').matches) sel = null;
  }
  /** Select an artist's albums, from its page. @param {string[]} folders */
  function selectThese(folders) {
    q = artistOpen ?? '';
    view = 'albums';
    artistOpen = null;
    picking = true;
    picked = [...folders];
    sel = null;
  }

  /** @param {Album} a */
  function tap(a) {
    if (!picking) {
      sel = a.folder;
      return;
    }
    picked = picked.includes(a.folder) ? picked.filter((f) => f !== a.folder) : [...picked, a.folder];
  }
  const allShown = $derived(shown.length > 0 && shown.every((a) => picked.includes(a.folder)));
  function toggleAll() {
    picked = allShown ? [] : shown.map((a) => a.folder);
  }
  function togglePicking() {
    picking = !picking;
    picked = [];
    sel = null;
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
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }
</script>

{#snippet cover(/** @type {Album} */ a, /** @type {string} */ none)}
  {@const url = broken[a.folder] ? null : coverUrl(a)}
  <span class="lb-cover {url ? '' : 'is-none'}"
    >{#if url}<img src={url} alt="" loading="lazy" onerror={() => (broken = { ...broken, [a.folder]: true })} />{:else}{none}{/if}{#if picking}<span
        class="lb-pick {picked.includes(a.folder) ? 'is-on' : ''}"
        aria-hidden="true"><span class="cq-check__box"></span></span
      >{/if}</span
  >
{/snippet}

<div class="cq-page" style="max-width: none;">
  <div class="cq-pagehead">
    <div class="cq-stack" style="gap: 4px;">
      <h1 class="cq-h1">Library</h1>
      <p class="cq-sub" style="margin: 0;">{headline}</p>
    </div>
  </div>

  {#if unchecked}
    <div class="cq-empty">
      <h2 class="cq-h2" style="margin: 0;">Nothing to show yet</h2>
      <p class="cq-sub" style="margin: 0;">This page lists what the check reads from the library’s files. Check the library first: it only reads, and writes nothing.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = true)}>Check the library</button>
    </div>
  {:else if albums.loaded}
    <div class="lb-body {album ? 'is-open' : ''}">
      <div class="lb-browse">
        <div class="cq-stack" style="gap: 14px;">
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
          {#if view !== 'artists'}
          <div class="lb-tools" style="justify-content: flex-end;">
            <div class="lb-tools">
              <label class="lb-sort"
                ><span class="cq-hint">Sort</span>
                <select class="lb-select" bind:value={sort}>
                  {#each SORTS as [id, label] (id)}<option value={id}>{label}</option>{/each}
                </select>
              </label>
              <div class="cq-seg" role="group" aria-label="Layout">
                <button type="button" class={layout === 'covers' ? 'is-on' : ''} onclick={() => setLayout('covers')}>Covers</button>
                <button type="button" class={layout === 'list' ? 'is-on' : ''} onclick={() => setLayout('list')}>List</button>
              </div>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={togglePicking}>{picking ? 'Done' : 'Select'}</button>
            </div>
          </div>
          {/if}
          {#if !(view === 'artists' && artistOpen)}
            <FilterBar albums={searched} {ctx} shown={shown.length} look={() => (lookingUp = { folders: shown.map((a) => a.folder) })} />
          {/if}
          {#if want}<p class="cq-hint" style="margin: 0;">{count(shown.length, 'album')} for “{q.trim()}”</p>{/if}
        </div>

        {#if shown.length === 0 && !(view === 'artists' && artistOpen)}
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

        {#if view === 'artists' && (artistOpen || shown.length)}
          {#if artistOpen}
            <ArtistPage
              name={artistOpen}
              albums={albums.list}
              who={byName.get(artistOpen.toLocaleLowerCase())}
              {sel}
              back={() => (artistOpen = null)}
              openAlbum={(folder) => (sel = folder)}
              lookUp={(folders) => (lookingUp = { folders, artist: artistOpen ?? undefined })}
              select={(folders) => selectThese(folders)}
            />
          {:else}
            <ArtistGrid albums={shown} {byName} open={(name) => (artistOpen = name)} />
          {/if}
        {/if}

        {#each groups as g (g.head)}
          <section class="lb-group" aria-label={g.head || 'Albums'}>
            {#if view !== 'albums'}
              <div class="lb-ghead"><h3 class={view === 'folders' ? 'is-path' : ''}>{g.head}</h3><span>{count(g.total, 'album')}</span></div>
            {/if}
            {#if layout === 'covers'}
              <div class="lb-grid">
                {#each g.items as a (a.folder)}
                  {@const tag = status(a)}
                  {@const w = why(a)}
                  <button type="button" class="lb-card {picking ? (picked.includes(a.folder) ? 'is-picked' : '') : sel === a.folder ? 'is-sel' : ''}" aria-pressed={picking ? (picked.includes(a.folder) ? 'true' : 'false') : undefined} onclick={() => tap(a)}>
                    {@render cover(a, 'No cover')}
                    <span class="lb-t">{a.title}</span>
                    <span class="lb-m {view === 'folders' ? 'lb-mono' : ''}">{meta(a)}</span>
                    {#if w}<span class="lb-why">{w}</span>{/if}
                    {#if tag}<span class="lb-tag {tag.cls}">{tag.tag}</span>{/if}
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
                  <span>Genre</span><span>Tracks</span><span>Length</span><span>State</span>
                </div>
                {#each g.items as a (a.folder)}
                  {@const tag = status(a)}
                  {@const w = why(a)}
                  <button type="button" class="lb-row {picking ? (picked.includes(a.folder) ? 'is-picked' : '') : sel === a.folder ? 'is-sel' : ''}" aria-pressed={picking ? (picked.includes(a.folder) ? 'true' : 'false') : undefined} onclick={() => tap(a)}>
                    {@render cover(a, 'None')}
                    <span class="lb-cell">
                      <span class="lb-t">{a.title}</span>
                      <span class="lb-mob"><span class="lb-m {view === 'folders' ? 'lb-mono' : ''}">{meta(a)}</span>{#if tag}<span class="lb-tag {tag.cls}">{tag.tag}</span>{/if}</span>
                      {#if w}<span class="lb-why">{w}</span>{/if}
                    </span>
                    <span class="lb-c">{a.artist || 'No artist tag'}</span>
                    <span class="lb-c lb-num">{a.year ?? '—'}</span>
                    <span class="lb-c">{a.genre || '—'}</span>
                    <span class="lb-c lb-num">{a.files}</span>
                    <span class="lb-c lb-num">{minutes(a.seconds) || '—'}</span>
                    <span class="lb-c">{#if tag}<span class="lb-tag {tag.cls}">{tag.tag}</span>{/if}</span>
                  </button>
                {/each}
              </div>
            {/if}
          </section>
        {/each}
        {#if more && view !== 'artists'}
          <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += STEP)}>Show {Math.min(more, STEP)} more · {count(more, 'album')} not shown yet</button></div>
        {/if}

        {#if picking}
          <div class="lb-pickbar" role="region" aria-label="Selected albums">
            <span class="cq-label">{picked.length ? `${count(picked.length, 'album')} selected` : 'No albums selected yet'}</span>
            <div class="cq-row" style="gap: 10px; flex-wrap: wrap;">
              <button type="button" class="cq-btn cq-btn--quiet" onclick={toggleAll}>{allShown ? 'Select none' : `Select all ${shown.length} shown`}</button>
              <button type="button" class="cq-btn cq-btn--ghost" disabled={!picked.length} onclick={() => (lookingUp = { folders: [...picked] })}>Look up…</button>
              <button type="button" class="cq-btn cq-btn--primary" disabled={!picked.length} onclick={() => (together = [...picked])}>Edit together</button>
            </div>
          </div>
        {/if}
      </div>

      {#if album}
        {@const url = broken[album.folder] ? null : coverUrl(album)}
        <aside class="lb-panel" aria-label={album.title}>
          <button type="button" class="cq-btn cq-btn--ghost lb-back" onclick={() => (sel = null)}>‹ Library</button>
          <div class="lb-big {url ? '' : 'is-none'}">{#if url}<img src={url} alt="" />{:else}No cover{/if}</div>
          <div class="cq-stack" style="gap: 4px;">
            <div class="cq-row" style="justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: nowrap;">
              <h2 class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">{album.title}</h2>
              <button type="button" class="cq-btn cq-btn--ghost lb-close" onclick={() => (sel = null)}>Close</button>
            </div>
            {#if album.artist}<button type="button" class="lb-artistlink" onclick={byArtist}>{album.artist}</button>{:else}<span class="cq-hint">No artist tag</span>{/if}
            <span class="cq-hint">{[album.year, album.genre, count(album.files, 'track'), minutes(album.seconds), album.formats.join(', ')].filter(Boolean).join(' · ')}</span>
          </div>
          <div class="cq-stack" style="gap: 6px;">
            <span class="lb-tag {said ? said.cls : 'is-ok'}">{said ? said.tag : 'Matched'}</span>
            <span class="cq-hint">{said ? said.line : 'Its files name a MusicBrainz release.'}</span>
            {#if album.unreadable}<span class="cq-hint cq-warn">{count(album.unreadable, 'file')} can’t be read.</span>{/if}
          </div>
          {#if actions.length}
            <div class="cq-actions">
              {#each actions as b, i (b.label)}
                <button type="button" class="cq-btn {i === 0 ? 'cq-btn--primary' : 'cq-btn--ghost'}" onclick={b.go}>{b.label}</button>
              {/each}
              {#if !url && !['working', 'editing', 'applying'].includes(album.state ?? '')}
                <button type="button" class="cq-btn cq-btn--quiet" onclick={() => album && (editing = { folder: album.folder, browse: true })}>Add a cover</button>
              {/if}
            </div>
          {/if}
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
          </div>
          <div class="cq-stack" style="gap: 2px;">
            <span class="gx-label">Tracks · {album.files}</span>
            <div class="lb-tracks">
              {#each tracks as t, i (i)}
                <div class="lb-trk"><span class="lb-num">{t.num}</span><span class={t.bad ? 'cq-warn' : ''}>{t.title}</span><span class="lb-num">{t.len}</span></div>
              {/each}
            </div>
          </div>
        </aside>
      {/if}
    </div>
  {/if}
</div>

{#if asking}
  <CheckSheet go={checkNow} close={() => (asking = false)} />
{/if}
{#if editing}
  <EditSheet folder={editing.folder} browse={editing.browse} close={() => (editing = null)} />
{/if}
{#if together}
  <BulkEditSheet folders={together} close={() => (together = null)} done={() => ((picking = false), (picked = []))} />
{/if}
{#if lookingUp}
  <LookUpSheet folders={lookingUp.folders} artist={lookingUp.artist} close={() => (lookingUp = null)} started={() => ((picking = false), (picked = []))} />
{/if}
{#if matching && library}
  <MatchSheet library={library.id} folders={matching} close={() => (matching = null)} started={() => ((picking = false), (picked = []))} />
{/if}
