<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What is still only in the folder a library's music comes from (0101; design/screens/Many.dc.html):
     the music files that didn't go with their album, and how many folders are there whole. -->
<script>
  import { onMount } from 'svelte';
  import { whatIsLeft } from '../../lib/moving.svelte.js';
  import LeftList from '../shared/LeftList.svelte';

  /** @type {{ source: import('../../lib/moving.svelte.js').Source, close: () => void }} */
  let { source, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let found = $state(/** @type {Awaited<ReturnType<typeof whatIsLeft>>} */ (null));
  let failed = $state(false);
  onMount(async () => {
    dialog?.focus();
    found = await whatIsLeft(source.library);
    failed = !found;
  });
  const went = $derived(source.mode === 'copy' ? 'copied' : 'moved');
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="lf-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="lf-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">What is still only in <span class="cq-path">{source.folder}</span></h2>
    {#if found}
      <div class="lf-sum">
        <div><b>{n(found.files.length)}</b><span>music {found.files.length === 1 ? 'file' : 'files'} of albums that were {went}</span></div>
        <div><b>{n(found.identify)}</b><span>{found.identify === 1 ? 'folder' : 'folders'} not identified yet, in Identify</span></div>
        <div><b>{n(found.ready + found.stayed)}</b><span>{found.stayed ? `albums still to go; Library says why ${n(found.stayed)} of them stayed` : 'albums still to go'}</span></div>
      </div>
      {#if found.files.length}
        <LeftList files={found.files} />
      {:else}
        <p class="cq-sub" style="margin: 0;">Every music file of the albums that were {went} is in the library.</p>
      {/if}
      <p class="cq-hint" style="margin: 0;">Files outside the albums’ folders, such as a picture in an artist’s folder, aren’t {went}, and aren’t listed here.</p>
    {:else if failed}
      <p class="cq-fielderr" role="alert" style="margin: 0;">What is left couldn’t be read. Close this and try again.</p>
    {:else}
      <p class="cq-hint" role="status" style="margin: 0;">Reading what is left…</p>
    {/if}
    <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button></div>
  </div>
</div>

<style>
  .lf-sum { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
  .lf-sum div { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: 12px; background: rgba(8, 12, 16, 0.3); }
  .lf-sum b { font: 700 22px var(--font-mono); }
  .lf-sum span { font-size: 14px; color: var(--ink-quiet); }
  @media (max-width: 640px) {
    .lf-sum { grid-template-columns: minmax(0, 1fr); }
    .lf-sum div { flex-direction: row; align-items: baseline; gap: 10px; }
  }
</style>
