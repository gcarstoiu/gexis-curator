<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A file that can't be read (design/screens/K-ByHand.dc.html, canvas version 77; decision
     0040): moved aside once the preview is applied, which Put back returns; or left as it is
     and no longer flagged, which matching and editing then skip. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { current, loadReport } from '../../lib/library.svelte.js';
  import { loadProposals } from '../../lib/matching.svelte.js';
  import { loadAlbums } from '../../lib/albums.svelte.js';

  /** @type {{ folder: string, name: string, why: string, close: () => void }} */
  let { folder, name, why, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const library = $derived(current());
  // A clean copy never moves its originals (0004): the file can only be left as it is.
  const copy = $derived(library?.mode === 'copy');
  let choice = $state(/** @type {'aside' | 'leave' | null} */ (null));
  const picked = $derived(choice ?? (copy ? 'leave' : 'aside'));
  let busy = $state(false);
  let fault = $state('');
  const FAULTS = /** @type {Record<string, string>} */ ({
    busy: 'The album is being looked up or written now. Try again once that has finished.',
    preview: 'The album waits in the preview with other changes. Apply them or remove them from the preview first.',
    file: 'The file has changed since the last check. Check the library again.',
    copy: 'A clean copy never moves its originals; the file can only be left as it is.',
  });

  async function add() {
    if (busy || !library) return;
    busy = true;
    const aside = picked === 'aside';
    const result = aside
      ? await api(`/api/libraries/${library.id}/aside`, { folder, name })
      : await api(`/api/libraries/${library.id}/leave`, { folder, name, ignore: true });
    busy = false;
    if (result.status !== (aside ? 201 : 200)) {
      fault = sentence(result, FAULTS[result.data.error] ?? 'That couldn’t be done. Try again.');
      return;
    }
    await Promise.all([loadReport(), loadProposals(), loadAlbums()]);
    say(aside ? `${name} waits in the preview to be set aside · nothing moves until it is applied` : `${name} is left as it is and no longer flagged`);
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ur-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="ur-title" class="cq-h2" style="overflow-wrap: anywhere;">{name} can’t be read</h2>
    <p class="cq-sub" style="margin: 0;">{why} Players may skip it or stop. The curator can’t repair it; a copy from the original source can.</p>
    <div class="cq-stack" role="radiogroup" aria-label="What to do with it" style="gap: 10px;">
      <button type="button" role="radio" aria-checked={picked === 'aside' ? 'true' : 'false'} class="cq-choice {picked === 'aside' ? 'is-on' : ''}" disabled={copy} onclick={() => (choice = 'aside')}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"
          ><strong>Move it aside</strong><span class="cq-hint"
            >{copy
              ? 'Not in a library that builds a clean copy: its originals are never moved.'
              : `Into .set-aside, a hidden folder in ${library?.folder ?? 'the library'}, after the preview. The curator no longer sees it, and Put back returns it.`}</span
          ></span
        ></button
      >
      <button type="button" role="radio" aria-checked={picked === 'leave' ? 'true' : 'false'} class="cq-choice {picked === 'leave' ? 'is-on' : ''}" onclick={() => (choice = 'leave')}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"
          ><strong>Leave it, and stop flagging it</strong><span class="cq-hint">Nothing changes on disk. The report lists it under “Albums with files left as they are”, and identifying and editing skip it.</span></span
        ></button
      >
    </div>
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={add}>{picked === 'aside' ? 'Add to the preview' : 'Leave it'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
