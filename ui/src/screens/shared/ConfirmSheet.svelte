<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What an action will do, said before it starts (George, 16 December 2026; canvas
     version 68): every action that starts a job, writes, puts back or removes opens this
     first. -->
<script>
  import { onMount } from 'svelte';

  /** @type {{ title: string, lines?: string[], note?: string, confirm: string, danger?: boolean,
   *   go: () => Promise<void> | void, close: () => void, ready?: boolean }} */
  let { title, lines = [], note = '', confirm, danger = false, go, close, ready = true } = $props();

  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function run() {
    if (busy || !ready) return;
    busy = true;
    try {
      await go();
    } finally {
      busy = false;
      close();
    }
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="cf-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="cf-title" class="cq-h2">{title}</h2>
    {#each lines as line (line)}<p class="cq-sub" style="margin: 0;">{line}</p>{/each}
    {#if note}<p class="cq-hint" style="margin: 0;">{note}</p>{/if}
    <div class="cq-row">
      {#if ready}
        <button type="button" class="cq-btn {danger ? 'cq-warn' : 'cq-btn--primary'}" disabled={busy} onclick={run}>{confirm}</button>
      {/if}
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>{ready ? 'Cancel' : 'Close'}</button>
    </div>
  </div>
</div>
