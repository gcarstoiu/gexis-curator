<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Preview.dc.html. -->
<script>
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { onMount, untrack } from 'svelte';
  import Artwork from '../lib/ds/Artwork.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { api } from '../lib/api.js';
  import { match, loadDetail, loadProposals, tagRows, region, settings, loadSettings, distance } from '../lib/matching.svelte.js';
  import { applyAlbums, applyAlbum } from '../lib/applying.svelte.js';
  import { current } from '../lib/library.svelte.js';
  import { loadAlbums } from '../lib/albums.svelte.js';
  import EditSheet from './shared/EditSheet.svelte';
  import ArtistsPart from './preview/ArtistsPart.svelte';

  // The albums matching chose, or the user picked, with every change they propose (Phase 5).
  // Nothing is written until applied (Phase 6): an apply job in the library's queue, each
  // file written to a copy, checked and swapped in, its undo record kept first.
  const FIRST = 20;
  const d3 = (/** @type {number} */ x) => x.toFixed(3);

  // An album opened from the Library page shows first.
  const focus = untrack(() => match.focus);
  match.focus = null;
  let view = $state(focus ? 'album' : 'list');
  /** @type {number | null} */
  let sel = $state(focus);
  let tab = $state('tags');
  /** @type {number[]} */
  let off = $state([]);
  let sort = $state('least');
  let all = $state(false);

  // The app keeps the proposals current; opening the page asks once more.
  // Where a chosen cover comes from (Phase 15, decision 0044).
  const COVER_SOURCES = /** @type {Record<string, string>} */ ({ caa: 'the Cover Art Archive', fanart: 'fanart.tv', theaudiodb: 'TheAudioDB' });

  onMount(() => {
    loadProposals();
    loadSettings();
  });

  const left = $derived(
    match.proposals
      .filter((p) => p.state === 'sure' || p.state === 'picked' || p.state === 'edited')
      .map((p) => ({
        id: p.id,
        title: p.title,
        artist: p.artist,
        files: p.files,
        dist: p.chosen?.distance ?? p.top?.distance ?? 0,
        agree: p.chosen?.acoustid.agree ?? 0,
        known: p.chosen?.acoustid.files ?? 0,
        picked: p.state === 'picked',
        // Edited by hand (Phase 12): on a match, or on its own with no release.
        edited: p.state === 'edited',
        folder: p.folder,
        release: !!p.release,
      })),
  );
  const ticked = $derived(left.filter((a) => !off.includes(a.id)));
  const n = $derived(ticked.length);
  const ordered = $derived(
    [...left].sort(
      sort === 'least'
        ? (a, b) => b.dist - a.dist || a.title.localeCompare(b.title)
        : (a, b) => a.artist.localeCompare(b.artist, undefined, { sensitivity: 'base' }) || a.title.localeCompare(b.title),
    ),
  );
  const shown = $derived(all ? ordered : ordered.slice(0, FIRST));
  const allOn = $derived(n === left.length);
  const noneOn = $derived(n === 0);
  const curA = $derived(left.find((a) => a.id === sel) ?? left[0] ?? null);
  $effect(() => {
    const a = curA;
    if (a && view === 'album') untrack(() => loadDetail(a.id));
  });
  const detail = $derived(curA ? match.details[curA.id] : null);
  const curOn = $derived(curA ? !off.includes(curA.id) : false);
  const isList = $derived(view === 'list' || left.length === 0);

  /** @param {{ known: number, agree: number, edited?: boolean, release?: boolean }} a */
  const prints = (a) => (a.edited && !a.release ? 'edited by you' : a.known ? `${a.agree} of ${a.known} files` : 'not compared');
  /** @param {{ dist: number, edited?: boolean, release?: boolean }} a */
  const dist = (a) => (a.edited && !a.release ? '—' : d3(a.dist));
  /** @param {{ dist: number, known: number, agree: number, picked: boolean, edited: boolean, release: boolean }} a */
  const how = (a) =>
    a.edited
      ? a.release
        ? `Edited by you, on a match · distance ${d3(a.dist)} · fingerprints ${prints(a)}`
        : 'Edited by you · no release'
      : `${a.picked ? 'Chosen by you' : 'Matched with confidence'} · distance ${d3(a.dist)} · fingerprints ${prints(a)}`;

  // The open album's changes, as the preview shows them.
  const dr = $derived.by(() => {
    const chosen = detail?.proposal?.chosen;
    if (!chosen || !curA) return null;
    const candidate = (detail.proposal.candidates ?? []).find((/** @type {any} */ c) => c.release === chosen.release);
    const changes = /** @type {any[]} */ (chosen.changes);
    const embedded = (detail.files ?? []).filter((/** @type {any} */ f) => f.images).length;
    const total = changes.length;
    const folder = detail.proposal.folder;
    const renamed = changes.filter((c) => c.path);
    const newFolder = renamed.length ? renamed[0].path.to.split('/').slice(0, -1).join('/') : folder;
    const coverFile = detail.cover_file;
    const artNow = embedded === total && coverFile
      ? `Every file carries a cover, and the folder has ${coverFile}.`
      : embedded === total
        ? 'Every file already carries a cover. None is saved in the folder.'
        : embedded
          ? `${embedded} of ${total} files carry a cover${coverFile ? `, and the folder has ${coverFile}` : ''}.`
          : coverFile
            ? `No file carries a cover; the folder has ${coverFile}.`
            : 'No cover in any file, and none in the folder.';
    // The cover now, through the service (a folder's file, else the one embedded); and the
    // one after: the hand-chosen image, the Cover Art Archive's thumbnail fetched by the
    // service, or the one kept (George, 16 December 2026: the preview showed no covers).
    const library = current();
    const nowSrc = library && (coverFile || embedded)
      ? `/api/libraries/${library.id}/album/cover?${new URLSearchParams({ folder, v: `${coverFile ?? ''}${embedded}` })}`
      : null;
    const moves = chosen.aside || (chosen.together !== undefined && chosen.together !== null);
    return {
      nowSrc,
      release: [candidate?.year, region(candidate?.country), candidate?.media].filter(Boolean).join(' · '),
      tags: tagRows(changes),
      artNowNote: embedded ? 'embedded' : 'none embedded',
      artNow,
      // Files set aside, or another folder's put with this one (Phase 12): moves only.
      moves: chosen.aside ? 'aside' : chosen.together !== undefined && chosen.together !== null ? 'together' : '',
      into: chosen.together ?? null,
      artSrc: chosen.cover_path
        ? chosen.cover_path.includes('/uploads/')
          ? `/api/uploads/${chosen.cover_path.slice(chosen.cover_path.lastIndexOf('/') + 1)}`
          : `/api/browse/image?${new URLSearchParams({ path: chosen.cover_path })}`
        : chosen.cover && !moves
          ? `/api/proposals/${curA.id}/cover`
          : nowSrc,
      artAfter: chosen.aside || (chosen.together !== undefined && chosen.together !== null)
        ? 'The covers stay as they are: only files move.'
        : chosen.cover_path
        ? `The cover you chose, ${chosen.cover_path.slice(chosen.cover_path.lastIndexOf('/') + 1)}, embedded in all ${total} files and saved as ${chosen.cover_path.toLowerCase().endsWith('.png') ? 'cover.png' : 'cover.jpg'}.`
        : chosen.cover
        ? `Front cover from ${COVER_SOURCES[chosen.cover.source ?? 'caa'] ?? 'the Cover Art Archive'}, embedded in all ${total} files and saved as cover.jpg.`
        : embedded === total
          ? coverFile
            ? 'The covers are kept as they are.'
            : 'The embedded cover is kept, and also saved as cover.jpg in the folder.'
          : 'No cover is added: none of the sources in Settings → Sources, in order, has one for this release.',
      folder: folder ? `/${folder}/` : '/',
      newFolder: `/${newFolder}/`,
      files: renamed.map((c) => [c.path.from.split('/').pop(), c.path.to.split('/').pop()]),
    };
  });

  /** @param {number} id */
  function flip(id) {
    off = off.includes(id) ? off.filter((x) => x !== id) : [...off, id];
  }
  /** @param {number} id */
  function open(id) {
    view = 'album';
    sel = id;
    tab = 'tags';
  }
  let sending = $state(false);
  // Writing asks first, saying what is written (George, 16 December 2026).
  let asking = $state(/** @type {'' | 'all' | 'one'} */ (''));
  const files = $derived(ticked.reduce((sum, a) => sum + (a.files ?? 0), 0));
  async function applyAll() {
    if (sending || n === 0) return;
    sending = true;
    const count = n;
    const status = await applyAlbums(ticked.map((a) => a.id));
    sending = false;
    off = [];
    say(status === 202 ? `Applying ${count} ${count === 1 ? 'album' : 'albums'} · undo kept for every file` : 'Nothing was applied · the preview changed meanwhile');
  }
  async function applyOne() {
    if (sending || !curA) return;
    sending = true;
    const title = curA.title;
    const status = await applyAlbum(curA.id);
    sending = false;
    view = 'list';
    say(status === 202 ? `Applying ${title} · undo kept` : 'Nothing was applied · the album left the preview meanwhile');
  }
  /** @type {string | null} */
  let editing = $state(null);
  async function takeBack() {
    if (!curA) return;
    const title = curA.title;
    await api(`/api/proposals/${curA.id}/unedit`, {});
    await Promise.all([loadProposals(), loadAlbums()]);
    view = 'list';
    say(`${title} is out of the preview · it waits as it did before`);
  }
  async function backToReview() {
    if (!curA) return;
    await api(`/api/proposals/${curA.id}/review`, {});
    await loadProposals();
    view = 'list';
    go('review');
    say('Opened in review · pick another release there');
  }
</script>

<div class="cq-page">
  {#if isList}
    <div class="cq-pagehead">
      <div>
        <h1 class="cq-h1">Preview</h1>
        <p class="cq-sub">
          {left.length ? 'Nothing is written until it is applied · ' + n + ' of ' + left.length + ' albums ticked' : 'Up to date'}
        </p>
      </div>
      {#if n > 0}
        <button type="button" class="cq-btn cq-btn--primary" disabled={sending} onclick={() => (asking = 'all')}
          >Apply {n}{n === 1 ? ' album' : ' albums'}</button
        >
      {/if}
    </div>
  {/if}

  {#if left.length === 0}
    <div class="cq-empty">
      <h2 class="cq-h2">Nothing in the preview</h2>
      <p class="cq-sub">Every change was written, and the undo record keeps what each file had before.</p>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('jobs')}>See the job report</button>
    </div>
  {/if}

  {#if isList && left.length > 0}
    <div class="cq-stack" style="gap: 14px;">
      <div class="cq-row" style="justify-content: space-between;">
        <div class="cq-seg" role="tablist" aria-label="Order">
          {#each [['least', 'Least sure first'], ['az', 'Artist A–Z']] as [id, label] (id)}
            <button type="button" role="tab" aria-selected={sort === id} class={sort === id ? 'is-on' : ''} onclick={() => (sort = id)}>{label}</button>
          {/each}
        </div>
        <p class="cq-hint">Distance 0 is a perfect match. At {distance(settings.threshold)} or less, an album is sure enough to be chosen without asking.</p>
      </div>

      <div class="cq-plist" role="list" aria-label="Albums in the preview">
        <div class="cq-prow cq-prow--head">
          <button
            type="button"
            role="checkbox"
            aria-checked={allOn ? 'true' : noneOn ? 'false' : 'mixed'}
            aria-label="Tick every album"
            class="cq-check {allOn ? 'is-on' : noneOn ? '' : 'is-mixed'}"
            onclick={() => (off = allOn ? left.map((a) => a.id) : [])}><span class="cq-check__box" aria-hidden="true"></span></button
          >
          <div class="cq-prow__open cq-prow__labels">
            <span>Album · {allOn ? 'all ticked' : noneOn ? 'none ticked' : n + ' ticked'}</span>
            <span class="cq-prow__fact">Files</span>
            <span class="cq-prow__fact">Distance</span>
            <span class="cq-prow__fact">Fingerprints</span>
            <span></span>
          </div>
        </div>
        {#each shown as a (a.id)}
          {@const on = !off.includes(a.id)}
          <div class="cq-prow {on ? '' : 'is-out'}" role="listitem">
            <button
              type="button"
              role="checkbox"
              aria-checked={on ? 'true' : 'false'}
              aria-label={'Tick ' + a.title}
              class="cq-check {on ? 'is-on' : ''}"
              onclick={() => flip(a.id)}><span class="cq-check__box" aria-hidden="true"></span></button
            >
            <button type="button" class="cq-prow__open" onclick={() => open(a.id)}>
              <span class="cq-prow__main">
                <span class="cq-qrow__title">{a.title}</span>
                <span class="cq-qrow__meta">{a.artist}</span>
                <span class="cq-prow__sub">{a.edited && !a.release ? `${a.files} files · edited by you` : a.files + ' files · distance ' + d3(a.dist) + ' · fingerprints ' + prints(a)}</span>
              </span>
              <span class="cq-prow__fact cq-mono">{a.files}</span>
              <span class="cq-prow__fact cq-mono">{dist(a)}</span>
              <span class="cq-prow__fact">{prints(a)}</span>
              <span class="cq-quiet" aria-hidden="true">›</span>
            </button>
          </div>
        {/each}
      </div>
      {#if !all && left.length > FIRST}
        <button type="button" class="cq-btn cq-btn--quiet" style="align-self: center;" onclick={() => (all = true)}>Show all {left.length} albums</button>
      {/if}
    </div>
  {/if}

  <!-- Artists waiting to be written (Phase 15, decision 0044). -->
  {#if isList}<ArtistsPart />{/if}

  {#if !isList && curA}
    <div class="cq-stack">
      <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start; margin-left: -12px;" onclick={() => (view = 'list')}
        >‹ All albums in the preview · {left.length}</button
      >
      <div class="cq-pagehead">
        <div style="display: flex; flex-direction: column; gap: 6px; min-width: 0;">
          <span class="cq-mono cq-quiet" style="font-size: 14px;"
            >{dr?.moves === 'aside' ? 'Set aside by you' : dr?.moves === 'together' ? `Put together by you, into /${dr.into}/` : how(curA)}</span
          >
          <h1 class="cq-h1" style="overflow-wrap: anywhere;">{curA.title}</h1>
          <p class="cq-sub" style="margin: 0;">{curA.artist}{dr ? ' · ' + dr.release : ''}</p>
        </div>
        <button
          type="button"
          role="checkbox"
          aria-checked={curOn ? 'true' : 'false'}
          class="cq-checkrow {curOn ? 'is-on' : ''}"
          onclick={() => flip(curA.id)}><span class="cq-check__box" aria-hidden="true"></span>Ticked for Apply all</button
        >
      </div>

      {#if dr}
        <div class="cq-stack">
          <div class="cq-seg" role="tablist" aria-label="Changes" style="align-self: flex-start;">
            {#each [['tags', 'Tags'], ['art', 'Artwork'], ['files', 'File names']] as [id, label] (id)}
              <button type="button" role="tab" aria-selected={tab === id} class={tab === id ? 'is-on' : ''} onclick={() => (tab = id)}>{label}</button>
            {/each}
          </div>

          {#if tab === 'tags'}
            <div class="cq-tablebox">
              <table class="cq-t">
                <thead>
                  <tr>
                    <th scope="col" style="width: 14%;">Where</th>
                    <th scope="col" style="width: 22%;">Tag</th>
                    <th scope="col" style="width: 32%;">Now</th>
                    <th scope="col" style="width: 32%;">After</th>
                  </tr>
                </thead>
                <tbody>
                  {#each dr.tags as r, i (i)}
                    <tr>
                      <td><span class="cq-mono">{r.where}</span></td>
                      <td>{r.field}</td>
                      <td><span class={r.nowCls}>{r.now}</span></td>
                      <td><span class={r.afterCls}>{r.after}</span></td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          {/if}

          {#if tab === 'art'}
            <div class="cq-grid2">
              <div class="cq-card">
                <span class="gx-label">Now</span>
                <Artwork src={dr.nowSrc} note={dr.artNowNote} size="220px" radius="var(--r-xl)" lift={false} />
                <p class="cq-hint">{dr.artNow}</p>
              </div>
              <div class="cq-card">
                <span class="gx-label">After</span>
                <Artwork src={dr.artSrc} note="front cover" size="220px" radius="var(--r-xl)" lift={false} />
                <p class="cq-hint">{dr.artAfter}</p>
              </div>
            </div>
          {/if}

          {#if tab === 'files'}
            <div class="cq-card" style="gap: 10px;">
              <span class="cq-hint">Folder <span class="cq-path cq-before">{dr.folder}</span> becomes <span class="cq-path cq-after">{dr.newFolder}</span></span>
              <div class="cq-list">
                {#each dr.files as f, i (i)}
                  <div class="cq-li">
                    <span class="cq-path cq-before" style="flex: 1 1 260px;">{dr.folder + f[0]}</span>
                    <span class="cq-quiet" aria-hidden="true">→</span>
                    <span class="cq-path cq-after" style="flex: 1 1 260px;">{dr.newFolder + f[1]}</span>
                  </div>
                {/each}
              </div>
            </div>
          {/if}
        </div>
      {/if}

      <p class="cq-hint">Before any file is written, the undo record keeps every tag it had, its cover and its name. Files are written to a copy and swapped in.</p>
      <div class="cq-actions">
        <button type="button" class="cq-btn cq-btn--primary" disabled={sending} onclick={() => (asking = 'one')}>Apply this album</button>
        {#if dr?.moves}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={takeBack}>Remove from the preview</button>
        {:else if curA.edited}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => curA && (editing = curA.folder)}>Edit again</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={takeBack}>Remove the edit</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={backToReview}>Choose another release</button>
        {/if}
      </div>
    </div>
  {/if}
</div>

{#if asking === 'all'}
  <ConfirmSheet
    title={`Write ${n} ${n === 1 ? 'album' : 'albums'}?`}
    lines={[`Their tags, covers and names change as the preview shows: ${files} ${files === 1 ? 'file' : 'files'}.`]}
    note="The undo record keeps what each file had, so each album can be put back from Jobs."
    confirm={`Write ${n} ${n === 1 ? 'album' : 'albums'}`}
    go={applyAll}
    close={() => (asking = '')}
  />
{:else if asking === 'one' && curA}
  <ConfirmSheet
    title={`Write ${curA.title}?`}
    lines={['Its tags, cover and names change as shown here.']}
    note="The undo record keeps what each file had, so it can be put back from Jobs."
    confirm="Write this album"
    go={applyOne}
    close={() => (asking = '')}
  />
{/if}

{#if editing}
  <EditSheet folder={editing} close={() => ((editing = null), curA && loadDetail(curA.id))} />
{/if}
