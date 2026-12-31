<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Show a library (ph-first-release, canvas version 72): every page shows the one picked.
     Opened from the top of the sidebar, beside it, or on a phone from the top bar, as a sheet
     from the bottom (decision 0070, option A); it also offers New library and Library
     settings. -->
<script>
  import { onMount } from 'svelte';
  import { lib, shownLibrary, showLibrary, newLibrary, settingsView } from '../../lib/library.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  /** @param {number} id */
  function pick(id) {
    if (id !== shownLibrary()?.id) showLibrary(id);
    close();
  }

  function addOne() {
    close();
    go('library');
    newLibrary.open = true;
  }

  function settings() {
    close();
    settingsView.tab = 'libraries';
    go('settings');
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="lk-pop" role="dialog" aria-modal="true" aria-labelledby="pick-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 12px;">
    <h2 id="pick-title" class="lk-title">Show a library</h2>
    <p class="cq-hint" style="margin: 0;">Every page shows the library picked here. Picking one reads and writes nothing.</p>
    <div class="cq-stack" role="radiogroup" aria-label="Libraries" style="gap: 8px;">
      <!-- The folder a library's music comes from is that library's, never one to show (0092). -->
      {#each lib.libraries.filter((l) => !l.source_for) as each (each.id)}
        {@const on = each.id === shownLibrary()?.id}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => pick(each.id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"
            ><strong style="overflow-wrap: anywhere;">{each.name}</strong>{#if each.error}<span class="cq-hint cq-warn">{each.error}</span>{:else}<span class="cq-hint"
              >{each.counts.albums} {each.counts.albums === 1 ? 'album' : 'albums'}{each.profile ? ` · ${each.profile.name}` : ''}</span
            >{/if}</span
          ></button
        >
      {/each}
    </div>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--quiet" onclick={addOne}>New library</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={settings}>Library settings</button>
    </div>
  </div>
</div>

<style>
  .lk-pop {
    position: fixed;
    z-index: 30;
    top: 64px;
    left: 262px;
    width: min(380px, calc(100vw - 280px));
    max-height: calc(100dvh - 88px);
    overflow-y: auto;
    padding: 20px;
    border-radius: var(--r-card);
    background: var(--bg-panel);
    box-shadow: var(--lift-modal), var(--ring-strong);
  }
  .lk-title {
    margin: 0;
    font-size: 18px;
    font-weight: 700;
  }
  @media (max-width: 999px) {
    .lk-pop {
      top: auto;
      bottom: 0;
      left: 0;
      right: 0;
      width: auto;
      max-height: 85dvh;
      border-radius: var(--r-card) var(--r-card) 0 0;
      padding: 20px 16px calc(24px + env(safe-area-inset-bottom, 0px));
    }
  }
</style>
