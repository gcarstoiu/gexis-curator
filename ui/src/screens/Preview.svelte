<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Preview.dc.html. -->
<script>
  import Artwork from '../lib/ds/Artwork.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { ALBUMS, DRAWN, FIRST } from './preview/mock.js';

  const d3 = (/** @type {number} */ x) => x.toFixed(3);

  let view = $state('list');
  /** @type {string | null} */
  let sel = $state(null);
  let tab = $state('tags');
  /** @type {string[]} */
  let off = $state([]);
  /** @type {string[]} */
  let done = $state([]);
  let sort = $state('least');
  let all = $state(false);

  const left = $derived(ALBUMS.filter((a) => !done.includes(a.id)));
  const ticked = $derived(left.filter((a) => !off.includes(a.id)));
  const n = $derived(ticked.length);
  const ordered = $derived(
    [...left].sort(
      sort === 'least'
        ? (a, b) => b.dist - a.dist || a.title.localeCompare(b.title)
        : (a, b) => a.artist.localeCompare(b.artist, undefined, { sensitivity: 'base' }) || a.title.localeCompare(b.title)
    )
  );
  const shown = $derived(all ? ordered : ordered.slice(0, FIRST));
  const allOn = $derived(n === left.length);
  const noneOn = $derived(n === 0);
  const curA = $derived(left.find((a) => a.id === sel) || left[0] || ALBUMS[0]);
  const dr = $derived(/** @type {Record<string, any>} */ (DRAWN)[curA.title]);
  const curOn = $derived(!off.includes(curA.id));
  const isList = $derived(view === 'list' || left.length === 0);

  /** @param {string} id */
  function flip(id) {
    off = off.includes(id) ? off.filter((x) => x !== id) : [...off, id];
  }
  /** @param {string} id */
  function open(id) {
    view = 'album';
    sel = id;
    tab = 'tags';
  }
  function applyAll() {
    const count = n;
    done = [...done, ...ticked.map((a) => a.id)];
    view = 'list';
    say('Applied ' + count + (count === 1 ? ' album' : ' albums') + ' · undo kept for every file');
  }
  function applyOne() {
    const title = curA.title;
    done = [...done, curA.id];
    view = 'list';
    say('Applied ' + title + ' · undo kept');
  }
  function backToReview() {
    go('review');
    say('Opened in review · pick another release there');
  }
</script>

<div class="cq-page">
  {#if isList}
    <div class="cq-pagehead">
      <div>
        <h1 class="cq-h1">Preview</h1>
        <p class="cq-sub" data-unwired="ph-matching">
          {left.length ? 'Nothing is written until it is applied · ' + n + ' of ' + left.length + ' albums ticked' : 'Up to date'}
        </p>
      </div>
      {#if n > 0}
        <button type="button" class="cq-btn cq-btn--primary" data-unwired="ph-apply-undo" onclick={applyAll}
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
        <p class="cq-hint">Distance 0 is a perfect match. Every album here is below 0.04, sure enough to be chosen without asking.</p>
      </div>

      <div class="cq-plist" role="list" aria-label="Albums in the preview" data-unwired="ph-matching">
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
                <span class="cq-prow__sub">{a.files + ' files · distance ' + d3(a.dist) + ' · ' + a.agree + ' of ' + a.files + ' fingerprints'}</span>
              </span>
              <span class="cq-prow__fact cq-mono">{a.files}</span>
              <span class="cq-prow__fact cq-mono">{d3(a.dist)}</span>
              <span class="cq-prow__fact">{a.agree + ' of ' + a.files + ' files'}</span>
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

  {#if !isList}
    <div class="cq-stack">
      <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start; margin-left: -12px;" onclick={() => (view = 'list')}
        >‹ All albums in the preview · {left.length}</button
      >
      <div class="cq-pagehead">
        <div style="display: flex; flex-direction: column; gap: 6px; min-width: 0;">
          <span class="cq-mono cq-quiet" style="font-size: 14px;" data-unwired="ph-matching"
            >{'Matched with confidence · distance ' + d3(curA.dist) + ' · ' + curA.agree + ' of ' + curA.files + ' fingerprints'}</span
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
        <div class="cq-stack" data-unwired="ph-matching">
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
                  {#each dr.tags as r}
                    <tr>
                      <td><span class="cq-mono">{r.where}</span></td>
                      <td>{r.field}</td>
                      <td><span class={r.nowCls}>{r.now}</span></td>
                      <td><span class={r.afterCls}>{r.after}</span><span class="cq-small cq-warn">{r.flag}</span></td>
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
                <Artwork src={null} note={dr.artNowNote} size="220px" radius="var(--r-xl)" lift={false} />
                <p class="cq-hint">{dr.artNow}</p>
              </div>
              <div class="cq-card">
                <span class="gx-label">After</span>
                <Artwork src={null} note="front cover" size="220px" radius="var(--r-xl)" lift={false} />
                <p class="cq-hint">{dr.artAfter}</p>
              </div>
            </div>
          {/if}

          {#if tab === 'files'}
            <div class="cq-card" style="gap: 10px;">
              <span class="cq-hint">Folder <span class="cq-path cq-before">{dr.folder}</span> becomes <span class="cq-path cq-after">{dr.newFolder}</span></span>
              <div class="cq-list">
                {#each dr.files as f}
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
        <button type="button" class="cq-btn cq-btn--primary" data-unwired="ph-apply-undo" onclick={applyOne}>Apply this album</button>
        <button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-matching" onclick={backToReview}>Choose another release</button>
      </div>
    </div>
  {/if}
</div>
