<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What happens to a library's files, and where its copies go, both the library's own
     (decision 0090; first a library's, canvas version 70, then its profile's, 0070). The
     folder is chosen by browsing (canvas version 83, decision 0040). -->
<script>
  import { onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import FilesChoice from '../shared/FilesChoice.svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { setMode } from '../../lib/players.svelte.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let mode = $state(/** @type {string} */ (untrack(() => library.mode)));
  let dest = $state(untrack(() => library.copy_to ?? ''));
  let browsing = $state(false);
  let busy = $state(false);
  let fault = $state('');
  onMount(() => dialog?.focus());

  const same = $derived(mode === library.mode && (mode !== 'copy' || dest === (library.copy_to ?? '')));
  const missing = $derived(mode === 'copy' && !dest);
  const says = $derived(
    same
      ? 'Pick the other way, or another folder, to change it.'
      : mode === 'copy'
        ? 'Albums whose changes wait to be written are worked out again to be copied, with no new look-ups. The originals are never written to again.'
        : 'Albums whose changes wait to be written are worked out again to be changed where they are, with no new look-ups.',
  );

  async function save() {
    if (busy || same || missing) return;
    busy = true;
    // Worded before the sheet closes: once closed, it no longer has its library.
    const how = mode === 'copy' ? `${library.name} builds a clean copy, into ${dest}` : `${library.name} is cleaned in place`;
    const result = await setMode(library.id, mode, mode === 'copy' ? dest : null);
    busy = false;
    if ('said' in result) {
      fault = result.said;
      return;
    }
    close();
    say(how + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} waiting to be written updated` : ''));
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="mode-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="mode-title" class="cq-h2" style="margin: 0;">Where {library.name}’s copies go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside {library.name}’s own.</p>
      <Explorer purpose="copies" exclude={library.folder} pick={(picked) => ((dest = picked.path), (browsing = false), (fault = ''))} cancel={() => (browsing = false)} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="mode-title" class="cq-h2">What happens to {library.name}’s files</h2>
      <FilesChoice {mode} {dest} readOnly={false} id={library.id} change={(to) => ((mode = to), (fault = ''))} browse={() => (browsing = true)} />
      <p class="cq-sub" style="margin: 0;">{says}</p>
      <p class="cq-hint" style="margin: 0;">Albums already written stay where they are, and Undo still returns each one as it was.</p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same || missing} onclick={save}>{same ? 'No change' : mode === 'copy' ? 'Build a clean copy' : 'Clean in place'}</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>
