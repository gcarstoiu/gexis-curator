<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a library does with the files, and where copies go (Phase 12, canvas version 70).
     Claude's call under decision 0029, for George's review at the end of Phase 12. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { lib } from '../../lib/library.svelte.js';
  import { setMode } from '../../lib/players.svelte.js';
  import { MODES } from '../start/mock.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  /** @type {{ path: string, writable: boolean }[]} */
  let mounted = $state([]);
  // The choice starts at what the library does now.
  let picked = $state(/** @type {string} */ (untrack(() => library.mode)));
  let dest = $state(untrack(() => library.copy_to ?? ''));
  let busy = $state(false);
  let fault = $state('');

  onMount(async () => {
    dialog?.focus();
    const { status, data } = await api('/api/folders');
    if (status === 200) mounted = data.folders;
  });

  const dests = $derived(
    mounted
      .filter((f) => f.writable && f.path !== library.folder)
      .map((f) => {
        const home = lib.libraries.find((l) => l.folder === f.path);
        return { path: f.path, note: home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access' };
      }),
  );
  const destPath = $derived(dests.some((d) => d.path === dest) ? dest : (dests[0]?.path ?? ''));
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
  });

  async function save() {
    if (busy || same || (picked === 'copy' && !destPath)) return;
    busy = true;
    // Worded before the sheet closes: once closed, it no longer has its library.
    const how = picked === 'copy' ? `${library.name} builds clean copies in ${destPath}` : `${library.name} is cleaned in place`;
    const result = await setMode(library, picked, picked === 'copy' ? destPath : null);
    busy = false;
    if ('error' in result) {
      fault = FAULTS[result.error] ?? 'The change couldn’t be saved. Try again.';
      return;
    }
    say(how + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} in the preview updated` : ''));
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="mode-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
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
      {#if mounted.length && dests.length === 0}
        <p class="cq-fielderr" role="alert">No other folder is mounted with write access. Add one in the container template, or clean in place.</p>
      {/if}
      <div class="cq-stack" role="radiogroup" aria-label="Copies go to" style="gap: 10px;">
        {#each dests as d (d.path)}
          <button type="button" role="radio" aria-checked={destPath === d.path ? 'true' : 'false'} class="cq-choice {destPath === d.path ? 'is-on' : ''}" onclick={() => ((dest = d.path), (fault = ''))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><span class="cq-path cq-after">{d.path}</span><span class="cq-hint">{d.note}</span></span></button
          >
        {/each}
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
</div>
