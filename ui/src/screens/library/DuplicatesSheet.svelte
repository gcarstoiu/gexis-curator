<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Library's Duplicates (decision 0087; design/screens/Dupes3.dc.html, take A): each release
     Library holds in more than one folder, its copies side by side with the one to keep
     chosen. Keep both leaves one out; Delete asks first and says what goes. -->
<script>
  import { onMount } from 'svelte';
  import { size } from '../../lib/applying.svelte.js';
  import { chosen, copies, count, inLibrary, isUncompared, isUnsure, keepBoth, loadDuplicates, viewOf } from '../../lib/duplicates.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import CopyCards from '../shared/CopyCards.svelte';
  import ListWait from '../shared/ListWait.svelte';
  import DeleteCopies from '../shared/DeleteCopies.svelte';

  /** @type {{ only: Set<string> | null, close: () => void }} the albums shown or selected; null for all */
  let { only, close } = $props();

  /** @type {HTMLElement | undefined} */
  let sheet = $state();
  let asking = $state(/** @type {import('../../lib/duplicates.svelte.js').Item[] | null} */ (null));
  onMount(() => {
    sheet?.focus();
    loadDuplicates(true);
  });

  const releases = $derived(copies.detail ? inLibrary(copies.detail).filter((r) => !only || r.copies.some((c) => only.has(c.folder))) : null);
  const views = $derived((releases ?? []).map((r) => ({ release: r, view: viewOf(r) })));
  const items = $derived(views.flatMap((v) => v.view.items));
  const files = $derived(views.reduce((n, v) => n + v.view.files, 0));
  const bytes = $derived(views.reduce((n, v) => n + v.view.bytes, 0));
  const unsure = $derived((releases ?? []).some((r) => isUnsure(r.copies)));
  const uncompared = $derived((releases ?? []).some((r) => isUncompared(r.copies)));
  const three = $derived((releases ?? []).some((r) => r.copies.length > 2));

  /** @param {import('../../lib/duplicates.svelte.js').Release} r */
  function keep(r) {
    const n = r.copies.length;
    delete chosen.keep[r.release];
    keepBoth(r.release, true, n === 2 ? `Both copies of ${r.title} stay. It isn’t listed again unless a check finds a third.` : `All ${n} copies of ${r.title} stay. It isn’t listed again unless a check finds another.`);
  }
  async function again() {
    const kept = copies.kept.slice();
    for (const k of kept) await keepBoth(k.release, false, `${count(kept.length, 'release')} listed again`);
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-sheet du-sheet" role="dialog" aria-modal="true" aria-labelledby="du-title" tabindex="-1" style="outline: none;" bind:this={sheet} use:onTop={close}>
  <div class="du-head">
    <div style="min-width: 0;">
      <h2 class="cq-h2" id="du-title">Duplicates{releases ? ` · ${count(releases.length, 'release')}` : ''}</h2>
      <p class="cq-sub">
        {releases === null ? (copies.failed ? '' : 'Looking at each folder on the disk…') : !releases.length ? 'Nothing is in Library twice.' : three ? 'Each is in Library more than once: the same MusicBrainz release in several folders.' : 'Each is in Library twice: the same MusicBrainz release in two folders.'}
      </p>
    </div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
  </div>
  {#if releases === null && copies.failed}<ListWait line what="copies" path="/duplicates" failed again={() => loadDuplicates(true)} />{/if}
  {#if releases?.length}
    <p class="cq-hint" style="margin: 0;">
      The copy to keep is chosen for you: every track first, then lossless, then the higher resolution or bit rate. Tap the other copy to keep it instead.{unsure ? ' Where a file couldn’t be read, none is chosen to go until it can be: tap the one you want to keep.' : ''}{three ? ' Of three or more, tap each you want to keep.' : ''}{uncompared ? ' A copy that couldn’t be compared is listed, and can’t be deleted.' : ''}
    </p>
  {/if}
  {#each views as v (v.release.release)}
    <section class="du-rel" aria-label={v.release.title}>
      <div class="du-relhead">
        <div style="min-width: 0;">
          <span class="du-title">{v.release.title}</span>
          <span class="du-meta">· {[v.release.artist, v.release.year, v.release.media, v.release.copies.some((c) => c.couldnt) ? '' : count(v.release.tracks, 'track')].filter(Boolean).join(' · ')}</span>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" disabled={v.release.copies.some((c) => c.couldnt)} onclick={() => keep(v.release)}>{v.release.copies.length === 2 ? 'Keep both' : `Keep all ${v.release.copies.length}`}</button>
      </div>
      <CopyCards release={v.release} />
    </section>
  {/each}
  {#if releases && !releases.length}
    <div class="cp-empty">{copies.kept.length ? 'Each release in Library is in one folder, apart from those you keep.' : 'Each release in Library is in one folder.'}</div>
  {/if}
  {#if copies.kept.length}
    <div class="cq-row">
      <span class="cq-hint" style="margin: 0;">{count(copies.kept.length, 'release')} kept in more than one folder, as you chose.</span>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={again}>List {copies.kept.length === 1 ? 'it' : 'them'} again</button>
    </div>
  {/if}
  <div class="du-foot">
    {#if items.length}<p class="cq-hint" style="margin: 0;">{count(files, 'file')} · {size(bytes)}. Delete asks first, and says what goes.</p>{:else if releases?.length}<p class="cq-hint" style="margin: 0;">{unsure ? 'No copy is chosen to go.' : 'No copy can be deleted now.'}</p>{/if}
    <div class="cq-row">
      {#if items.length}
        <button type="button" class="cq-btn cp-delete" onclick={() => (asking = items)}>Delete {items.length === 1 ? '1 copy' : `${items.length} copies`}…</button>
      {/if}
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
  </div>
</div>
{#if asking}
  <DeleteCopies items={asking} close={() => (asking = null)} started={() => ((asking = null), close())} />
{/if}

<style>
  .du-sheet { display: flex; flex-direction: column; gap: 16px; }
  .du-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
  .du-rel { display: flex; flex-direction: column; gap: 10px; padding: 16px; border-radius: var(--r-xl); border: 1px solid var(--line-strong); background: var(--fill-card); min-width: 0; }
  .du-relhead { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; }
  .du-title { font-weight: 700; font-size: 17px; color: var(--ink); overflow-wrap: anywhere; }
  .du-meta { font-size: 14px; color: var(--ink-quiet); }
  .du-foot { display: flex; flex-direction: column; gap: 10px; padding-top: 14px; border-top: 1px solid var(--line-strong); }
</style>
