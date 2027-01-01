<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Library's filter (Filters.dc.html, canvas version 127; decision 0053): the saved
     filters' menu, each condition as a chip that opens to change it, + Add a condition,
     Save as… and Clear; then what the page puts in the same row: sort, layout and Select
     (decision 0095). -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import { filter, loadFilters, changeFilter, applied, describe, same } from '../../lib/filters.svelte.js';
  import ConditionSheet from './ConditionSheet.svelte';
  import SaveFilterSheet from './SaveFilterSheet.svelte';
  import ConfirmSheet from '../shared/ConfirmSheet.svelte';
  import ListWait from '../shared/ListWait.svelte';

  /** @typedef {import('../../lib/filters.svelte.js').Cond} Cond */
  /** @type {{ albums: import('../../lib/albums.svelte.js').Album[], ctx: import('../../lib/filters.svelte.js').Context,
   *   children?: import('svelte').Snippet }} */
  let { albums, ctx, children } = $props();
  let menu = $state(false);
  /** @type {{ index: number | null } | null} */
  let editing = $state(null);
  /** @type {'save' | 'rename' | 'delete' | null} */
  let sheet = $state(null);
  onMount(() => {
    if (!filter.loaded) loadFilters();
  });

  const chips = $derived(filter.conds.map((c, i) => ({ i, ...describe(c, ctx, albums) })));
  const changed = $derived(filter.name !== null && !same(filter.saved.find((f) => f.name === filter.name)?.conds ?? [], filter.conds));
  const label = $derived(filter.name ? (changed ? `${filter.name}, changed` : filter.name) : filter.conds.length ? 'Not saved' : '');
  const counts = $derived(menu ? filter.saved.map((f) => applied(albums, f.conds, ctx).length) : []);
  const summary = $derived(chips.map((c) => `${c.label} ${c.value}`).join(' · '));

  /** @param {Cond} cond */
  function done(cond) {
    if (editing?.index != null) filter.conds = filter.conds.map((c, i) => (i === editing?.index ? cond : c));
    else filter.conds = [...filter.conds, cond];
    editing = null;
  }
  /** @param {number} index */
  const drop = (index) => (filter.conds = filter.conds.filter((_, i) => i !== index));
  /** @param {import('../../lib/filters.svelte.js').Saved} f */
  function pick(f) {
    filter.conds = structuredClone($state.snapshot(f.conds));
    filter.name = f.name;
    menu = false;
  }
  function clear() {
    filter.conds = [];
    filter.name = null;
  }
  async function remove() {
    const gone = filter.name ?? '';
    const result = await changeFilter('delete', { name: gone });
    if (isOk(result.status)) {
      filter.name = null;
      say(`Deleted · ${gone} · the albums it showed stay shown until you clear it`);
    } else failed(result, `${gone} wasn’t deleted`);
  }
</script>

<div class="fb-bar" role="group" aria-label="Filter">
  <div class="fb-menu">
    <button type="button" class="fb-menubtn" aria-expanded={menu ? 'true' : 'false'} aria-haspopup="menu" onclick={() => (menu = !menu)}
      >Filters{#if label}<span class="fb-name"> · {label}</span>{/if} <small aria-hidden="true">▾</small></button
    >
    {#if menu}
      <button type="button" class="fb-away" aria-label="Close the menu" onclick={() => (menu = false)}></button>
      <div class="fb-pop" role="menu" aria-label="Saved filters" tabindex="-1" style="outline: none;" use:onTop={() => (menu = false)}>
        <button type="button" role="menuitem" class="fb-saved fb-new" onclick={() => ((menu = false), (editing = { index: null }))}><span>+ Add a condition</span></button>
        {#each filter.saved as f, i (f.name)}
          <button type="button" role="menuitem" class="fb-saved {f.name === filter.name ? 'is-on' : ''}" onclick={() => pick(f)}><span>{f.name}</span><small>{counts[i]}</small></button>
        {:else}
          {#if filter.loaded}<p class="cq-hint" style="margin: 0; padding: 10px 12px;">No saved filters yet. Add conditions, then Save as…</p>
          {:else}<div style="padding: 10px 12px;"><ListWait line what="saved filters" path="/api/filters" failed={filter.failed} again={loadFilters} /></div>{/if}
        {/each}
        {#if filter.name && !changed}
          <div class="fb-popfoot">
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => ((menu = false), (sheet = 'rename'))}>Rename</button>
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => ((menu = false), (sheet = 'delete'))}>Delete</button>
          </div>
        {/if}
      </div>
    {/if}
  </div>
  {#each chips as c (c.i)}
    <span class="fb-cond"
      ><button type="button" class="fb-open" aria-label={`Change ${c.label} ${c.value}`} onclick={() => (editing = { index: c.i })}><b>{c.label}</b> <span>{c.value}</span></button
      ><button type="button" class="fb-x" aria-label={`Remove ${c.label} ${c.value}`} onclick={() => drop(c.i)}>×</button></span
    >
  {/each}
  <button type="button" class="fb-add {filter.conds.length ? '' : 'is-first'}" onclick={() => (editing = { index: null })}>+ Add a condition</button>
  {#if filter.conds.length}
    {#if !filter.name || changed}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = 'save')}>Save as…</button>{/if}
    <button type="button" class="cq-btn cq-btn--quiet" onclick={clear}>Clear</button>
  {/if}
  {#if children}<div class="fb-rest">{@render children()}</div>{/if}
</div>
{#if editing}
  <ConditionSheet {albums} {ctx} cond={editing.index != null ? filter.conds[editing.index] : null} {done} close={() => (editing = null)} />
{/if}
{#if sheet === 'save' || sheet === 'rename'}
  <SaveFilterSheet {summary} renaming={sheet === 'rename' ? filter.name : null} close={() => (sheet = null)} />
{/if}
{#if sheet === 'delete'}
  <ConfirmSheet title={`Delete the filter ${filter.name}?`} lines={['It leaves the Filters menu of every library. No album changes.']} confirm="Delete" go={remove} close={() => (sheet = null)} />
{/if}

<style>
  .fb-bar { display: flex; flex-wrap: wrap; gap: 8px 10px; align-items: center; }
  .fb-rest { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin-left: auto; }
  .fb-away { position: fixed; inset: 0; z-index: 5; border: 0; background: transparent; cursor: default; }
  .fb-saved.fb-new { color: var(--accent-lms); font-weight: 700; }
  .fb-menu { position: relative; }
  .fb-menubtn { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 14px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-size: 15px; font-weight: 700; cursor: pointer; max-width: 100%; }
  .fb-name { font-weight: 600; color: var(--ink-body); overflow-wrap: anywhere; }
  .fb-menubtn small { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .fb-pop { position: absolute; top: 50px; left: 0; z-index: 6; width: 340px; max-width: calc(100vw - 48px); max-height: 60vh; overflow-y: auto; padding: 8px; border-radius: 16px; background: var(--bg-panel); box-shadow: var(--lift-modal), var(--ring-strong); display: flex; flex-direction: column; }
  .fb-saved { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 44px; padding: 0 12px; border: 0; border-radius: 10px; background: transparent; color: var(--ink-body); font: inherit; font-size: 15px; text-align: left; cursor: pointer; }
  .fb-saved span { min-width: 0; overflow-wrap: anywhere; }
  .fb-saved.is-on { background: var(--fill-raised); color: var(--ink); font-weight: 700; }
  .fb-saved small { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .fb-popfoot { display: flex; gap: 6px; padding: 8px 4px 2px; margin-top: 4px; border-top: 1px solid var(--line); }
  .fb-cond { display: inline-flex; align-items: center; min-height: 44px; border-radius: var(--r-pill); border: 1px solid rgba(126, 214, 188, 0.55); background: var(--fill-press); max-width: 100%; }
  .fb-open { min-height: 42px; padding: 0 4px 0 14px; border: 0; background: none; color: var(--ink); font: inherit; font-size: 14px; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .fb-open span { color: var(--ink-body); }
  .fb-x { width: 40px; height: 40px; border: 0; border-radius: 50%; background: transparent; color: var(--ink-muted); font: 700 18px var(--font-ui); cursor: pointer; }
  .fb-add { min-height: 44px; padding: 0 14px; border-radius: var(--r-pill); border: 1px dashed var(--line-strong); background: transparent; color: var(--accent-lms); font: inherit; font-size: 14px; font-weight: 700; cursor: pointer; }
  /* On a phone the first condition is added from the menu: Filters, sort and Select in one row. */
  @media (max-width: 640px) {
    .fb-add.is-first { display: none; }
    .fb-rest { flex: 1 1 auto; flex-wrap: nowrap; justify-content: flex-end; }
    .fb-rest :global(.lb-select) { flex: 1 1 60px; min-width: 0; }
    .fb-rest :global(.cq-btn) { padding: 0 10px; }
    .fb-rest :global(.cq-seg button) { padding: 0 9px; }
  }
</style>
