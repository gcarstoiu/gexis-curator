<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a library does with the files, and where copies go (ph-first-release, canvas version 70).
     Claude's call under decision 0029, for George's review at the end of ph-first-release. Where
     copies go is chosen by browsing (canvas version 83, decision 0040). -->
<script>
  import { onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { lib } from '../../lib/library.svelte.js';
  import { setMode } from '../../lib/players.svelte.js';
  import { MODES } from '../start/mock.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  // The choice starts at what the library does now.
  let picked = $state(/** @type {string} */ (untrack(() => library.mode)));
  let destPath = $state(untrack(() => library.copy_to ?? ''));
  let browsing = $state(false);
  let busy = $state(false);
  let fault = $state('');

  onMount(() => dialog?.focus());

  /** Copies landing in another library's folder are written that library's way (0023). */
  const home = $derived(
    destPath ? (lib.libraries.find((l) => l.id !== library.id && (destPath === l.folder || destPath.startsWith(l.folder + '/'))) ?? null) : null,
  );
  const same = $derived(picked === library.mode && (picked !== 'copy' || destPath === library.copy_to));
  const says = $derived(
    same
      ? 'Pick the other way, or another folder, to change it.'
      : picked === 'copy'
        ? `Albums waiting in the preview are worked out again to be copied into ${destPath}, with no new lookups. The files in ${library.folder} are never written to again.`
        : `Albums waiting in the preview are worked out again to be changed where they are, in ${library.folder}, with no new lookups.`,
  );
  const FAULTS = /** @type {Record<string, string>} */ ({
    busy: 'A job of this library is under way. Change this once it has finished.',
    copy_to: 'That folder can’t take the copies. Pick another.',
    readonly: 'Its folder is mounted read-only, so it can only build a clean copy.',
  });

  async function save() {
    if (busy || same || (picked === 'copy' && !destPath)) return;
    busy = true;
    // Worded before the sheet closes: once closed, it no longer has its library.
    const how = picked === 'copy' ? `${library.name} builds clean copies in ${destPath}` : `${library.name} is cleaned in place`;
    const result = await setMode(library, picked, picked === 'copy' ? destPath : null);
    busy = false;
    if ('error' in result) {
      fault = result.said || (FAULTS[result.error] ?? 'The change couldn’t be saved. Try again.');
      return;
    }
    say(how + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} in the preview updated` : ''));
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide" role="dialog" aria-modal="true" aria-labelledby="mode-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="mode-title" class="cq-h2" style="margin: 0;">Where copies go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside {library.name}’s own.</p>
      <Explorer purpose="copies" exclude={library.folder} pick={(chosen) => ((destPath = chosen.path), (browsing = false), (fault = ''))} cancel={() => (browsing = false)} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="mode-title" class="cq-h2">What {library.name} does with the files</h2>
      <div class="cq-stack" role="radiogroup" aria-label="What it does with the files" style="gap: 10px;">
        {#each MODES as [id, title, note] (id)}
          <button type="button" role="radio" aria-checked={picked === id ? 'true' : 'false'} class="cq-choice {picked === id ? 'is-on' : ''}" onclick={() => ((picked = id), (fault = ''))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
          >
        {/each}
      </div>
      {#if picked === 'copy'}
        <span class="cq-label">Copies go to</span>
        <div class="pk-field {destPath ? '' : 'is-empty'}">
          <span class="cq-stack" style="gap: 2px; min-width: 0;"
            ><span class="cq-path" style="overflow-wrap: anywhere;">{destPath || 'No folder chosen yet'}</span><span class="cq-hint"
              >{destPath ? (home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
            ></span
          >
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = true)}>{destPath ? 'Change' : 'Browse'}</button>
        </div>
      {/if}
      <p class="cq-sub" style="margin: 0;">{says}</p>
      <p class="cq-hint" style="margin: 0;">Albums already written stay where they are, and Put back still returns each one as it was written.</p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same || (picked === 'copy' && !destPath)} onclick={save}
          >{same ? 'No change' : picked === 'copy' ? 'Build clean copies' : 'Clean in place'}</button
        >
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>
