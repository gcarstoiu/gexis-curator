<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What an action will do, said before it starts (George, 16 December 2026; canvas
     version 68): every action that starts a job, writes, puts back or removes opens this
     first. -->
<script>
  import { onMount } from 'svelte';

  /** go: gives false where the sheet is to stay open.
   * @type {{ title: string, lines?: string[], note?: string, warn?: string, confirm: string, danger?: boolean,
   *   go: () => Promise<boolean | void> | boolean | void, close: () => void, ready?: boolean, cancel?: string }} */
  let { title, lines = [], note = '', warn = '', confirm, danger = false, go, close, ready = true, cancel = '' } = $props();

  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function run() {
    if (busy || !ready) return;
    busy = true;
    let stays = false;
    try {
      stays = (await go()) === false;
    } finally {
      busy = false;
      if (!stays) close();
    }
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="cf-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="cf-title" class="cq-h2">{title}</h2>
    {#each lines as line, i (i)}<p class="cq-sub" style="margin: 0;">{line}</p>{/each}
    {#if note}<p class="cq-hint" style="margin: 0;">{note}</p>{/if}
    {#if warn}<p class="cf-warn">{warn}</p>{/if}
    <div class="cq-row">
      {#if ready}
        <button type="button" class="cq-btn {danger ? 'cq-warn' : 'cq-btn--primary'}" disabled={busy} onclick={run}>{confirm}</button>
      {/if}
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>{cancel || (ready ? 'Cancel' : 'Close')}</button>
    </div>
  </div>
</div>

<style>
  .cf-warn { margin: 0; padding: 10px 12px; border-radius: 12px; background: rgba(224, 167, 88, 0.1); border: 1px solid rgba(224, 167, 88, 0.4); color: var(--ink); }
</style>
