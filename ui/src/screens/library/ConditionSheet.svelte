<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Add or change one of the Library's filter conditions (Filters.dc.html, canvas version 127;
     decision 0053): first what it is about, then its values. -->
<script>
  import { folded } from '../../lib/search.js';
  import { onMount } from 'svelte';
  import { FIELDS, GROUPS, UNITS, healthFields, field as fieldOf, folderOptions, spans, spanWords } from '../../lib/filters.svelte.js';
  import { onTop } from '../../lib/onTop.js';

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
  // Added: in the last so many minutes to weeks, or longer ago (decision 0055).
  const QUICK = /** @type {const} */ ([[5, 'minutes'], [1, 'hours'], [2, 'hours'], [24, 'hours'], [7, 'days'], [30, 'days']]);
  const first = initial?.field === 'added' ? spans(initial)[0] : null;
  let since = $state(/** @type {'last' | 'before'} */ (first?.how === 'before' ? 'before' : 'last'));
  let amount = $state(String(first?.amount ?? 7));
  let unit = $state(/** @type {'minutes' | 'hours' | 'days' | 'weeks'} */ (first?.unit ?? 'days'));
  const count = $derived(Math.max(0, Math.min(9999, Math.round(Number(amount)) || 0)));
  /** @param {number} by */
  const step = (by) => (amount = String(Math.max(1, Math.min(9999, count + by))));

  const groups = $derived([
    ...GROUPS.map(([head, ids]) => ({ head: String(head), fields: /** @type {string[]} */ (ids).map((id) => FIELDS.find((f) => f.id === id)).filter((f) => !!f) })),
    ...(ctx.titles.size ? [{ head: 'In the health report', fields: healthFields(ctx) }] : []),
  ]);
  const f = $derived(picked ? fieldOf(picked, ctx) : undefined);
  const options = $derived(f?.options?.(albums, ctx) ?? []);
  const unread = $derived(f?.files ? albums.filter((a) => !a.read).length : 0);
  const folders = $derived(f?.kind === 'folders' ? folderOptions(albums) : []);
  const shownFolders = $derived(folders.filter((o) => !seek.trim() || folded(o.path).includes(folded(seek.trim()))).slice(0, 200));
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
    since = 'last';
    amount = '7';
    unit = 'days';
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
    if (f.kind === 'since') return count >= 1 ? { field: f.id, how: since, amount: count, unit } : null;
    return values.length ? { field: f.id, values } : null;
  });
  const go = $derived(made ? (initial ? 'Change' : 'Add') : f?.kind === 'text' ? 'Type what to look for' : f?.kind === 'since' ? 'Choose how long' : 'Choose at least one');
  const sinceSum = $derived.by(() => {
    if (!made || f?.kind !== 'since') return '';
    const n = albums.filter((a) => f.test(a, /** @type {Cond} */ (made), ctx)).length;
    const words = since === 'before' ? `more than ${spanWords(count, unit)} ago` : `in the last ${spanWords(count, unit)}`;
    return `${n.toLocaleString('en-GB')} ${n === 1 ? 'album' : 'albums'} added ${words}`;
  });
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="cs-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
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
      {:else if f.kind === 'since'}
        <div class="cq-seg" role="group" aria-label="When">
          {#each [['last', 'In the last'], ['before', 'More than … ago']] as [id, label] (id)}
            <button type="button" class={since === id ? 'is-on' : ''} aria-pressed={since === id ? 'true' : 'false'} onclick={() => (since = /** @type {any} */ (id))}>{label}</button>
          {/each}
        </div>
        <div class="cs-amount">
          <div class="cs-step" role="group" aria-label="How many">
            <button type="button" aria-label="One fewer" onclick={() => step(-1)}>−</button>
            <input class="cs-num" bind:value={amount} inputmode="numeric" aria-label="How many" />
            <button type="button" aria-label="One more" onclick={() => step(1)}>+</button>
          </div>
          <div class="cq-seg" role="group" aria-label="Unit">
            {#each UNITS as [id, label] (id)}
              <button type="button" class={unit === id ? 'is-on' : ''} aria-pressed={unit === id ? 'true' : 'false'} onclick={() => (unit = id)}>{label}</button>
            {/each}
          </div>
        </div>
        <div class="cs-group">
          <h3>Quick picks</h3>
          <div class="cs-chips">
            {#each QUICK as [n, u] (n + u)}
              {@const on = count === n && unit === u}
              <button type="button" class="cs-chip {on ? 'is-on' : ''}" aria-pressed={on ? 'true' : 'false'} onclick={() => ((amount = String(n)), (unit = u))}>{spanWords(n, u)}</button>
            {/each}
          </div>
        </div>
        {#if sinceSum}<p class="cs-sum">{sinceSum}</p>{/if}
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
        {#if !options.length}
          <p class="cq-hint" style="margin: 0;">{['key', 'mood', 'tempo'].includes(f.id) ? `Nothing to choose yet: no album has had its sound analysed, so none has a ${f.label.toLowerCase()}. Sound, in Library’s actions, does that; Settings, under Sound, says how.` : 'Nothing to choose yet: no album has a value for this.'}</p>
        {/if}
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
  .cs-amount { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .cs-step { display: inline-flex; align-items: center; border-radius: var(--r-md); border: 1px solid var(--line-strong); overflow: hidden; }
  .cs-step button { width: 44px; height: 44px; border: 0; background: transparent; color: var(--ink); font: 700 18px var(--font-ui); cursor: pointer; }
  .cs-num { width: 3.6em; min-height: 44px; border: 0; background: transparent; color: var(--ink); font: 600 16px var(--font-mono); text-align: center; }
  .cs-sum { margin: 0; font: 600 14px var(--font-mono); color: var(--ink-body); }
</style>
