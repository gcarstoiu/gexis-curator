<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Show a library (ph-first-release, canvas version 72): every page shows the one picked. -->
<script>
  import { onMount } from 'svelte';
  import { lib, current, showLibrary, describeLibrary } from '../../lib/library.svelte.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  /** @param {number} id */
  function pick(id) {
    if (id !== current()?.id) showLibrary(id);
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="pick-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="pick-title" class="cq-h2">Show a library</h2>
    <p class="cq-sub" style="margin: 0;">Home, Review, Preview, Jobs and Health show the library picked here. Nothing is read or written by picking one.</p>
    <div class="cq-stack" role="radiogroup" aria-label="Libraries" style="gap: 10px;">
      {#each lib.libraries as each (each.id)}
        {@const on = each.id === current()?.id}
        {@const d = describeLibrary(each)}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => pick(each.id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"
            ><strong>{each.name}</strong><span class="cq-hint">{each.folder}{each.copy_to ? ' → ' + each.copy_to : ''} · {each.counts.albums} {each.counts.albums === 1 ? 'album' : 'albums'} · {d.mode}</span></span
          ></button
        >
      {/each}
    </div>
    <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button></div>
  </div>
</div>
