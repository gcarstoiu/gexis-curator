<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Before the music of a folder is played whole (decision 0125; HC-ask.dc.html on the canvas):
     how much there is, what is found in each format, that nothing is changed, and how long it
     takes. All that no check has played as it is now, or everything once more. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { pokeJobs } from '../../lib/library.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { size } from '../../lib/applying.svelte.js';
  import { COLOR, icon } from '../../lib/actions.js';
  import { onTop } from '../../lib/onTop.js';

  /** unplayed: how many folders no check has played yet. @type {{ library: number, folder: string, goes: 'copy' | 'move' | null, unplayed: number, close: () => void }} */
  let { library, folder, goes, unplayed, close } = $props();
  // svelte-ignore state_referenced_locally
  const which = unplayed ? 'unplayed' : 'all';
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let much = $state.raw(/** @type {{ albums: number, files: number, bytes: number, seconds: number | null } | null} */ (null));
  let fault = $state('');
  let busy = $state(false);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const count = (/** @type {number} */ x, /** @type {string} */ one) => `${n(x)} ${x === 1 ? one : one + 's'}`;

  onMount(async () => {
    dialog?.focus();
    const result = await api(`/api/libraries/${library}/health/about`, { folders: [], which });
    if (isOk(result.status)) much = /** @type {any} */ (result.data);
    else fault = sentence(result, 'How much there is to play couldn’t be read. Close this and try again.');
  });
  // Before the first check, by what one read of a modelled array of disks that turn, and more.
  const seconds = $derived(much ? (much.seconds ?? much.bytes / 60e6) : 0);
  const takes = $derived(seconds < 90 ? 'About a minute' : seconds < 5400 ? `About ${count(Math.round(seconds / 60), 'minute')}` : `About ${count(Math.round(seconds / 3600), 'hour')}`);

  async function start() {
    if (busy || !much?.albums) return;
    busy = true;
    fault = '';
    const result = await api(`/api/libraries/${library}/health`, { folders: [], which });
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The health check wasn’t started. Try again.');
      return;
    }
    await pokeJobs();
    close();
    say(`${startedOf(result.data.job)} · it only reads, and changes nothing`);
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="hs-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !busy && close()}>
  <div class="cq-stack" style="gap: 14px;">
    <div class="hs-head">
      <span class="hs-ico" style="background: {COLOR.health}26;">{@html icon('health')}</span>
      <h2 id="hs-title" class="cq-h2" style="margin: 0;">Health check{much ? ` · ${count(much.albums, 'folder')}` : ''}</h2>
    </div>
    {#if much}
      <dl class="hs-facts">
        <dt>For</dt>
        <dd>{which === 'all' ? 'Every folder in' : 'Every folder that hasn’t been checked yet in'} <span class="cq-path">{folder}</span>: {count(much.files, 'file')}, {size(much.bytes)}.</dd>
        <dt>Does</dt>
        <dd>Plays every file from beginning to end, without a sound. It says how much of each is damaged, where, and how likely you would hear it.</dd>
        <dt>Finds</dt>
        <dd>In FLAC, Apple Lossless and WavPack, any damage. In AAC, Ogg, Opus, WMA and MP3, pieces that are lost; a few wrong bytes in an MP3 or WMA file can go unnoticed. In WAV and AIFF, only files that stop early.</dd>
        <dt>Changes</dt>
        <dd>Nothing. {goes ? `Damaged music waits under Damaged, and isn’t ${goes === 'move' ? 'moved' : 'copied'} until you choose what happens to it.` : 'Damaged music is listed, for you to decide.'}</dd>
        <dt>Takes</dt>
        <dd>{takes}: every file is read whole, so it is your disks that decide. You can go on identifying meanwhile, pause it in Jobs, and close this page.</dd>
      </dl>
    {:else if !fault}
      <p class="cq-hint" role="status" style="margin: 0;">Counting what there is to play…</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !much?.albums} onclick={start}>{busy ? 'Starting…' : `Start${much ? ` · ${count(much.albums, 'folder')}` : ''}`}</button>
    </div>
  </div>
</div>

<style>
  .hs-head { display: flex; align-items: center; gap: 12px; }
  .hs-ico { flex: none; width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center; }
  .hs-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .hs-facts { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px 16px; margin: 0; font-size: 15px; }
  .hs-facts dt { color: var(--ink-quiet); }
  .hs-facts dd { margin: 0; color: var(--ink); overflow-wrap: anywhere; }
  @media (max-width: 640px) {
    .hs-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .hs-facts dd { margin-bottom: 8px; }
  }
</style>
