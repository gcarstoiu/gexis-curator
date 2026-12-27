<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Files that don't play, each with what is wrong with it (decision 0113;
     R30-dontplay.dc.html on the canvas): in Identify, and as a health check ends. -->
<script module>
  /** @typedef {{ folder: string, name: string, kind: string, plays?: boolean, small?: boolean, unread?: boolean, size: number, why: string }} Silent */
</script>

<script>
  import { size } from '../../lib/applying.svelte.js';

  /** @type {{ files: Silent[], first?: number }} */
  let { files, first = 100 } = $props();
  // svelte-ignore state_referenced_locally
  let cap = $state(first);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
</script>

<div class="si">
  {#each files.slice(0, cap) as f (f.folder + '/' + f.name)}
    <div class="si-row"><div>{f.name}<small>{f.folder}</small></div><span class={f.kind === 'disk' ? 'cq-warn' : ''}>{f.unread && !f.plays && f.kind !== 'disk' ? 'Can’t be opened. ' : ''}{f.why}</span><small>{f.size >= 1024 ? size(f.size) : f.size ? `${f.size} bytes` : ''}</small></div>
  {/each}
</div>
{#if files.length > cap}<div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 200)}>Show more · {n(files.length - cap)} not shown yet</button></div>{/if}

<style>
  .si { display: flex; flex-direction: column; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); overflow: hidden; }
  .si-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr) 64px; gap: 4px 18px; align-items: center; padding: 11px 16px; border-bottom: 1px solid var(--line); font-size: 15px; }
  .si-row:last-child { border-bottom: 0; }
  .si-row > * { min-width: 0; overflow-wrap: anywhere; }
  .si-row small { display: block; font: 13px var(--font-mono); color: var(--ink-quiet); }
  .si-row > span { color: var(--ink-body); }
  .si-row > small { text-align: right; }
  @media (max-width: 640px) {
    .si-row { grid-template-columns: minmax(0, 1fr); }
    .si-row > small { text-align: left; }
  }
</style>
