<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Add a library (Phase 12, canvas version 70): first start's library step in a sheet.
     Claude's call under decision 0029, for George's review at the end of Phase 12. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { loadLibraries, showLibrary } from '../../lib/library.svelte.js';
  import LibraryForm from '../shared/LibraryForm.svelte';

  /** @type {{ close: () => void, added?: () => void }} */
  let { close, added } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  let value = $state({ folder: '', mode: 'inplace', copy_to: /** @type {string | null} */ (null), players: ['lyrion'] });
  let ready = $state(false);
  let busy = $state(false);
  let fault = $state('');

  async function add() {
    if (busy || !ready) return;
    busy = true;
    const { status, data } = await api('/api/libraries', value);
    busy = false;
    if (status !== 201) {
      fault = status === 409 ? 'That folder is a library already.' : 'The library couldn’t be added. Check the folder and try again.';
      return;
    }
    await loadLibraries();
    showLibrary(data.library.id);
    added?.();
    close();
    say(`${data.library.name} added and shown · nothing read yet`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="add-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="add-title" class="cq-h2">Add a library</h2>
    <LibraryForm bind:value bind:ready />
    <p class="cq-sub" style="margin: 0;">Once added, every page shows it. Nothing is read until you check it, and nothing is written before you have seen a preview.</p>
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !ready} onclick={add}>Add the library</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
