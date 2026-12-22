<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Put an album split across folders together (design/screens/K-ByHand.dc.html, canvas
     version 77; decision 0040): the other folders' files move into the one chosen, written
     at once as the sheet says (decision 0081), and the album's Changes can undo it. -->
<script>
  import { onMount } from 'svelte';
  import { writeWaiting } from './write.js';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { current } from '../../lib/library.svelte.js';
  import { loadProposals } from '../../lib/matching.svelte.js';
  import { albums, loadAlbums } from '../../lib/albums.svelte.js';

  /** @type {{ title: string, folders: string[], close: () => void }} */
  let { title, folders, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const library = $derived(current());
  const parts = $derived(
    folders
      .map((folder) => ({ folder, files: albums.list.find((a) => a.folder === folder)?.files ?? 0 }))
      .sort((a, b) => b.files - a.files || a.folder.localeCompare(b.folder)),
  );
  // Into the folder holding most of it, unless another is chosen.
  let into = $state(/** @type {string | null} */ (null));
  const target = $derived(into ?? parts[0]?.folder ?? '');
  let busy = $state(false);
  let fault = $state('');
  const FAULTS = /** @type {Record<string, string>} */ ({
    busy: 'One of its folders is being looked up or written now. Try again once that has finished.',
    preview: 'What an action found for one of its folders waits to be written, on Library. Write or discard it first.',
    folders: 'One of its folders has moved since the last check. Check the library again.',
    copy: 'A clean copy never moves its originals: identified as the same release, the parts land in one folder of the copy.',
  });

  async function add() {
    if (busy || !library) return;
    busy = true;
    const result = await api(`/api/libraries/${library.id}/together`, { folders, into: target });
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, FAULTS[result.data.error] ?? 'It couldn’t be put together. Try again.');
      return;
    }
    await writeWaiting(folders.filter((f) => f !== target), `Putting ${title} together`);
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="tg-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="tg-title" class="cq-h2">Put {title} together?</h2>
    <p class="cq-sub" style="margin: 0;">It is in {folders.length} folders. Put together moves its files into the one chosen, now; the album’s Changes can undo it.</p>
    <span class="cq-label">Into</span>
    <div class="cq-stack" role="radiogroup" aria-label="Into" style="gap: 10px;">
      {#each parts as p (p.folder)}
        <button type="button" role="radio" aria-checked={target === p.folder ? 'true' : 'false'} class="cq-choice {target === p.folder ? 'is-on' : ''}" onclick={() => (into = p.folder)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"
            ><span class="cq-path cq-after" style="overflow-wrap: anywhere;">{library ? `${library.folder}/${p.folder}` : p.folder}</span><span class="cq-hint">{p.files === 1 ? '1 file' : `${p.files} files`}</span></span
          ></button
        >
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">Two files with the same name are both kept: the second gets “ (2)”. A folder emptied by the move is removed only if nothing else is in it.</p>
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={add}>Put together</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
