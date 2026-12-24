<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The music files that stay in the folder music comes from, each with its folder and why
     (0101; design/screens/Many.dc.html): before albums go, and for as long as they are there. -->
<script>
  import { whyLeft } from '../../lib/moving.svelte.js';

  /** @type {{ files: import('../../lib/moving.svelte.js').Left[] }} */
  let { files } = $props();
  const STEP = 100;
  let cap = $state(20);
</script>

<div class="ll">
  {#each files.slice(0, cap) as l, i (i)}
    <div class="ll-row"><div>{l.file}<small>{l.folder}</small></div><span>{whyLeft(l)}</span></div>
  {/each}
</div>
{#if files.length > cap}
  <p class="cq-hint" style="margin: 0;">The first {cap.toLocaleString('en-GB')} of {files.length.toLocaleString('en-GB')}. <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (cap += STEP)}>Show {Math.min(STEP, files.length - cap)} more</button></p>
{/if}

<style>
  .ll { border: 1px solid var(--line-strong); border-radius: 12px; overflow: hidden; background: var(--bg-panel); }
  .ll-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 4px 18px; padding: 10px 14px; border-top: 1px solid var(--line); font-size: 14px; }
  .ll-row:first-child { border-top: 0; }
  .ll-row > * { min-width: 0; overflow-wrap: anywhere; }
  .ll-row small { display: block; font: 13px var(--font-mono); color: var(--ink-quiet); }
  .ll-row > span { color: var(--ink-body); }
  @media (max-width: 640px) { .ll-row { grid-template-columns: minmax(0, 1fr); } }
</style>
