<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Add a library (ph-first-release, canvas version 70): first start's library step in a sheet.
     Claude's call under decision 0029, for George's review at the end of ph-first-release. Its
     folders are chosen by browsing (canvas version 83, decision 0040): while browsing,
     the explorer fills the sheet. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { loadLibraries, showLibrary, addFault } from '../../lib/library.svelte.js';
  import LibraryForm from '../shared/LibraryForm.svelte';

  /** @type {{ close: () => void, added?: () => void }} */
  let { close, added } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  let value = $state({ folder: '', mode: 'inplace', copy_to: /** @type {string | null} */ (null), players: ['lyrion'] });
  let ready = $state(false);
  /** @type {'' | 'library' | 'copies'} */
  let browsing = $state('');
  let busy = $state(false);
  let fault = $state('');

  async function add() {
    if (busy || !ready) return;
    busy = true;
    const { status, data } = await api('/api/libraries', value);
    busy = false;
    if (status !== 201) {
      fault = addFault(data);
      return;
    }
    await loadLibraries();
    showLibrary(data.library.id);
    added?.();
    close();
    say(`${data.library.name} added and shown · nothing read yet`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = '') : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--tall cq-modal--wide" role="dialog" aria-modal="true" aria-labelledby="add-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    {#if !browsing}<h2 id="add-title" class="cq-h2">Add a library</h2>{/if}
    <LibraryForm bind:value bind:ready bind:browsing />
    {#if !browsing}
      <p class="cq-sub" style="margin: 0;">Once added, every page shows it. Nothing is read until you check it, and no file is changed until you ask for it.</p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !ready} onclick={add}>Add the library</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    {/if}
  </div>
</div>
