<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Add or change one of the Library's filter conditions (Filters.dc.html, canvas version 127;
     decision 0053): first what it is about, then its values. -->
<script>
  import { onMount } from 'svelte';
  import { FIELDS, GROUPS, healthFields, field as fieldOf, folderOptions } from '../../lib/filters.svelte.js';

  /** @typedef {import('../../lib/filters.svelte.js').Cond} Cond */
  /** @type {{ albums: import('../../lib/albums.svelte.js').Album[], ctx: import('../../lib/filters.svelte.js').Context,
   *   cond?: Cond | null, done: (cond: Cond) => void, close: () => void }} */
  let { albums, ctx, cond = null, done, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  // Read once: the sheet edits what it opened with.
  // svelte-ignore state_referenced_locally
  const initial = cond;
  let picked = $state(initial?.field ?? '');
  let values = $state(/** @type {string[]} */ ([...(initial?.values ?? [])]));
  let how = $state(initial?.how ?? 'contains');
  let text = $state(initial?.text ?? '');
  let from = $state(initial?.from != null ? String(initial.from) : '');
  let to = $state(initial?.to != null ? String(initial.to) : '');
  let inside = $state(initial?.inside ?? true);
  let seek = $state('');

  const groups = $derived([
    ...GROUPS.map(([head, ids]) => ({ head: String(head), fields: /** @type {string[]} */ (ids).map((id) => FIELDS.find((f) => f.id === id)).filter((f) => !!f) })),
    ...(ctx.titles.size ? [{ head: 'In the health report', fields: healthFields(ctx) }] : []),
  ]);
  const f = $derived(picked ? fieldOf(picked, ctx) : undefined);
  const options = $derived(f?.options?.(albums, ctx) ?? []);
  const unread = $derived(f?.files ? albums.filter((a) => !a.read).length : 0);
  const folders = $derived(f?.kind === 'folders' ? folderOptions(albums) : []);
  const shownFolders = $derived(folders.filter((o) => !seek.trim() || o.path.toLocaleLowerCase().includes(seek.trim().toLocaleLowerCase())).slice(0, 200));
  const noYear = $derived(albums.filter((a) => a.year == null).length);

  /** @param {string} v */
  const flip = (v) => (values = values.includes(v) ? values.filter((x) => x !== v) : [...values, v]);
  /** @param {string} id */
  function choose(id) {
    picked = id;
    values = [];
    text = '';
    how = 'contains';
    from = '';
    to = '';
  }
  /** @param {string} s */
  const num = (s) => (s.trim() && Number.isFinite(Number(s)) ? Math.round(Number(s)) : null);

  const made = $derived.by(() => {
    if (!f) return null;
    if (f.kind === 'text') return how === 'empty' || text.trim() ? { field: f.id, how, text: text.trim() } : null;
    if (f.kind === 'range') {
      const c = { field: f.id, from: num(from), to: num(to), values: values.filter((v) => v === 'none') };
      return c.from != null || c.to != null || c.values.length ? c : null;
    }
    if (f.kind === 'folders') return values.length ? { field: f.id, values, inside } : null;
    return values.length ? { field: f.id, values } : null;
  });
  const go = $derived(made ? (initial ? 'Change' : 'Add') : f?.kind === 'text' ? 'Type what to look for' : 'Choose at least one');
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="cs-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 id="cs-title" class="cq-h2" style="min-width: 0;">{f ? f.label : 'Add a condition'}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>

    {#if !f}
      {#each groups as g (g.head)}
        <div class="cs-group">
          <h3>{g.head}</h3>
          <div class="cs-fields">
            {#each g.fields as x (x.id)}
              <button type="button" class="cs-field" onclick={() => choose(x.id)}>{x.label}</button>
            {/each}
          </div>
        </div>
      {/each}
    {:else}
      {#if !initial}<button type="button" class="cs-back" onclick={() => (picked = '')}>← Every field</button>{/if}
      <p class="cq-sub" style="margin: 0;">{f.note}</p>
      {#if unread}<p class="cq-hint" style="margin: 0;">{unread} {unread === 1 ? 'album isn’t' : 'albums aren’t'} known here yet: the next check reads their files once more.</p>{/if}

      {#if f.kind === 'text'}
        <div class="cq-seg" role="group" aria-label="How">
          {#each [['contains', 'contains'], ['is', 'is'], ['not', 'is not'], ['empty', 'is empty']] as [id, label] (id)}
            <button type="button" class={how === id ? 'is-on' : ''} aria-pressed={how === id ? 'true' : 'false'} onclick={() => (how = /** @type {any} */ (id))}>{label}</button>
          {/each}
        </div>
        {#if how !== 'empty'}
          <label class="cq-stack" style="gap: 6px;"><span class="cq-visually-hidden">{f.label}</span><input class="cq-input" bind:value={text} placeholder="Type a name" spellcheck="false" /></label>
        {/if}
      {:else if f.kind === 'range'}
        <div class="cs-range">
          <label class="cq-row" style="gap: 8px;"><span class="cq-hint">From</span><input class="cq-input" bind:value={from} inputmode="numeric" /></label>
          <label class="cq-row" style="gap: 8px;"><span class="cq-hint">to</span><input class="cq-input" bind:value={to} inputmode="numeric" /></label>
          {#if f.id === 'year'}
            <button type="button" class="cs-chip {values.includes('none') ? 'is-on' : ''}" aria-pressed={values.includes('none') ? 'true' : 'false'} onclick={() => flip('none')}>No year <small>{noYear}</small></button>
          {/if}
        </div>
      {:else if f.kind === 'folders'}
        <label class="cq-stack" style="gap: 6px;"><span class="cq-visually-hidden">Find a folder</span><input class="cq-input" type="search" bind:value={seek} placeholder="Find a folder" spellcheck="false" /></label>
        <div class="cs-tree" role="group" aria-label="Folders">
          {#each shownFolders as o (o.path)}
            <button type="button" class="cs-folder {values.includes(o.path) ? 'is-on' : ''}" aria-pressed={values.includes(o.path) ? 'true' : 'false'} onclick={() => flip(o.path)}
              ><span class="cq-check__box" aria-hidden="true"></span><span class="cs-path">{o.path}/</span><small>{inside ? o.below : o.here}</small></button
            >
          {:else}
            <p class="cq-hint" style="margin: 0; padding: 12px;">No folder holds albums under that name.</p>
          {/each}
        </div>
        {#if folders.length > shownFolders.length}<p class="cq-hint" style="margin: 0;">{folders.length - shownFolders.length} more: type part of a name to find them.</p>{/if}
        <button type="button" role="checkbox" aria-checked={inside ? 'true' : 'false'} class="cq-choice {inside ? 'is-on' : ''}" onclick={() => (inside = !inside)}
          ><span class="cq-check__box" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>And the folders inside them</strong><span class="cq-hint">Albums anywhere below a chosen folder, not only those directly in it.</span></span></button
        >
      {:else}
        <div class="cs-chips">
          {#each options as o (o.value)}
            <button type="button" class="cs-chip {values.includes(o.value) ? 'is-on' : ''}" aria-pressed={values.includes(o.value) ? 'true' : 'false'} onclick={() => flip(o.value)}>{o.label} <small>{o.n}</small></button>
          {/each}
        </div>
      {/if}

      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={!made} onclick={() => made && done(/** @type {Cond} */ (made))}>{go}</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    {/if}
  </div>
</div>

<style>
  .cs-group { display: flex; flex-direction: column; gap: 8px; }
  .cs-group h3 { margin: 0; font: 600 11px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
  .cs-fields, .cs-chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .cs-field { min-height: 40px; padding: 0 14px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: transparent; color: var(--ink-body); font: inherit; font-size: 15px; font-weight: 600; cursor: pointer; }
  .cs-chip { display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 14px; border-radius: 12px; border: 1px solid var(--line-strong); background: transparent; color: var(--ink-body); font: inherit; font-size: 15px; cursor: pointer; }
  .cs-chip small, .cs-folder small { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .cs-chip.is-on { border-color: var(--accent-lms); background: var(--fill-press); color: var(--ink); font-weight: 700; }
  .cs-back { align-self: flex-start; min-height: 40px; padding: 0; border: 0; background: none; color: var(--ink-muted); font: inherit; font-weight: 600; cursor: pointer; }
  .cs-range { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; }
  .cs-range .cq-input { width: 7em; text-align: center; }
  .cs-tree { display: flex; flex-direction: column; max-height: 320px; overflow-y: auto; border: 1px solid var(--line); border-radius: 12px; }
  .cs-folder { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 0 12px; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--ink-body); font: 14px var(--font-mono); text-align: left; cursor: pointer; }
  .cs-folder:last-child { border-bottom: 0; }
  .cs-folder.is-on { background: var(--fill-raised); color: var(--ink); }
  .cs-folder.is-on :global(.cq-check__box) { background: var(--accent-lms); border-color: var(--accent-lms); }
  .cs-path { min-width: 0; overflow-wrap: anywhere; }
  .cs-folder small { margin-left: auto; }
</style>
