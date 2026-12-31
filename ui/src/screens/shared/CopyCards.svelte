<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A release's copies side by side, the one to keep chosen, as the design canvas draws them
     (design/screens/Dupes3.dc.html, take A; decision 0087): tap the other copy to keep it. A
     copy to be deleted says what is lost with it, in red where it is the better one, in amber
     for files the kept one lacks; those can move into the one kept first. -->
<script>
  import { chosen, facts, pick, viewOf } from '../../lib/duplicates.svelte.js';

  /** @type {{ release: import('../../lib/duplicates.svelte.js').Release, places?: boolean }} */
  let { release, places = false } = $props();

  const view = $derived(viewOf(release));
</script>

<div class="cp-copies">
  {#each view.cards as c (c.copy.folder)}
    {@const kept = !c.instead && !c.copy.couldnt}
    <button type="button" class="cp-copy {kept ? 'is-keep' : c.stays ? '' : 'is-del'}" aria-pressed={kept ? 'true' : 'false'} onclick={() => pick(release, c.copy.folder)}>
      <span class="cp-top"
        ><span class="cq-badge {kept ? 'cp-keep' : c.stays ? 'cp-stays' : 'cp-del'}">{kept ? 'Keep' : c.stays ? 'Can’t go' : 'Delete'}</span>{#if places}<span class="cq-chip">{c.copy.place === 'library' ? 'In Library' : 'In Identify'}</span>{/if}</span
      >
      <span class="cq-path cp-path">{c.copy.folder || 'The library’s own folder'}</span>
      {#if !c.copy.couldnt}<span class="cp-facts">{facts(release, c.copy)}</span>{/if}
      {#if c.flags.length}
        <span class="cp-flags">{#each c.flags as f, i (i)}<span class={f.cls}>{f.text}</span>{/each}</span>
      {/if}
    </button>
  {/each}
</div>
{#if view.movable}
  <button type="button" class="cq-checkrow cq-checkrow--plain {view.move ? 'is-on' : ''}" style="align-self: flex-start;" role="checkbox" aria-checked={view.move ? 'true' : 'false'} onclick={() => (chosen.stay[release.release] = view.move)}
    ><span class="cq-check__box"></span><span style="text-align: left;">Move {view.movable} into the copy kept first</span></button
  >
{/if}

<style>
  .cp-copies { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .cp-copy { display: flex; flex-direction: column; gap: 8px; min-width: 0; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.3); color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .cp-copy.is-keep { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); }
  .cp-copy.is-del { border-color: rgba(240, 138, 126, 0.65); }
  .cp-copy:focus-visible { outline: 2px solid var(--accent-lms); outline-offset: 2px; }
  .cp-top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
  .cp-path { font-size: 13px; overflow-wrap: anywhere; }
  .cp-facts { font-size: 14px; color: var(--ink-body); }
  @media (max-width: 640px) {
    .cp-copies { grid-template-columns: minmax(0, 1fr); }
  }
</style>
