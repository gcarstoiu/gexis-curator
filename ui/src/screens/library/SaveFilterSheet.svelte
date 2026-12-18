<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Save the Library's filter under a name, or rename a saved one (Filters.dc.html, canvas
     version 127; decision 0053). Saved filters are in the Filters menu of every library. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { filter, keepFilters } from '../../lib/filters.svelte.js';

  /** @type {{ summary: string, renaming?: string | null, close: () => void }} */
  let { summary, renaming = null, close } = $props();
  /** @type {HTMLInputElement | undefined} */
  let input = $state();
  // Read once: the sheet edits what it opened with.
  // svelte-ignore state_referenced_locally
  const was = renaming;
  let name = $state(was ?? '');
  let fault = $state('');
  let busy = $state(false);
  onMount(() => input?.focus());

  async function save() {
    const wanted = name.trim();
    if (!wanted || busy) return;
    const others = filter.saved.filter((f) => f.name !== was);
    if (others.some((f) => f.name.toLocaleLowerCase() === wanted.toLocaleLowerCase())) {
      fault = 'A filter has that name already: choose another.';
      return;
    }
    busy = true;
    const list = was ? filter.saved.map((f) => (f.name === was ? { ...f, name: wanted } : f)) : [...filter.saved, { name: wanted, conds: $state.snapshot(filter.conds) }];
    const result = await keepFilters(list);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, result.error ? `It couldn’t be saved: ${result.error}.` : 'It couldn’t be saved. Try again.');
      return;
    }
    filter.name = wanted;
    say(was ? `Renamed · ${wanted}` : `Saved · ${wanted} is in the Filters menu`);
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="sf-title">
  <form class="cq-stack" style="gap: 16px;" onsubmit={(event) => (event.preventDefault(), save())}>
    <h2 id="sf-title" class="cq-h2">{was ? 'Rename the filter' : 'Save this filter'}</h2>
    <label class="cq-stack" style="gap: 6px;">
      <span class="cq-label">Name</span>
      <input class="cq-input" style="font-family: var(--font-ui);" bind:this={input} bind:value={name} maxlength="80" oninput={() => (fault = '')} />
    </label>
    {#if fault}<p class="cq-hint" style="margin: 0; color: var(--accent-warn);" role="alert">{fault}</p>{/if}
    <p class="cq-sub" style="margin: 0;">{summary}. Saved filters are in the Filters menu of every library; a folder condition only finds albums in the library it was made in.</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy || !name.trim()}>{was ? 'Rename' : 'Save'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
