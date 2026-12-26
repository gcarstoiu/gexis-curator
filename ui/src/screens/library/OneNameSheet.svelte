<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One name for an artist whose albums write it in several ways (rc.30 findings;
     R30-onename.dc.html, canvas page "rc.30 findings"): players show each way as an artist of
     its own. The way chosen is written on the albums that have another; Undo puts them back. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { pokeJobs } from '../../lib/library.svelte.js';
  import { writeOneName } from '../../lib/artists.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed } from '../../lib/toast.svelte.js';

  /** @type {{ who: import('../../lib/artists.svelte.js').Artist, close: () => void }} */
  let { who, close } = $props();
  const ways = $derived(who.ways ?? []);
  // svelte-ignore state_referenced_locally
  let chosen = $state((who.ways ?? []).find((w) => w.known)?.name ?? who.name);
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());
  const on = (/** @type {number} */ n) => `on ${n} ${n === 1 ? 'album' : 'albums'} now`;
  const others = $derived(ways.filter((w) => w.name !== chosen).reduce((n, w) => n + w.albums, 0));

  async function write() {
    if (busy) return;
    busy = true;
    const result = await writeOneName(who.mbid, chosen);
    busy = false;
    if (!isOk(result.status)) {
      failed(result, 'The name wasn’t written');
      return;
    }
    say(`${startedOf(result.data.job)} · each album’s Changes can undo it`);
    await pokeJobs();
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />
<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="on-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <h2 id="on-title" class="cq-h2" style="margin: 0;">One name for this artist</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">It is written as the artist and album artist on the albums that have another. Folders keep their names until Rename. Undo puts them back.</p>
    <div class="cq-stack" role="radiogroup" aria-label="The name" style="gap: 8px;">
      {#each ways as w (w.name)}
        <button type="button" role="radio" aria-checked={chosen === w.name ? 'true' : 'false'} class="cq-choice {chosen === w.name ? 'is-on' : ''}" disabled={busy} onclick={() => (chosen = w.name)}>
          <span class="cq-radio" aria-hidden="true"></span>
          <span class="on-way"><strong>{w.name}</strong><span class="cq-hint">{[w.known ? 'as MusicBrainz writes it' : '', on(w.albums), w.apart ? `differs in ${w.apart}` : ''].filter(Boolean).join(' · ')}</span></span>
        </button>
      {/each}
    </div>
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={write}>Write on {others} {others === 1 ? 'album' : 'albums'}</button>
    </div>
  </div>
</div>

<style>
  .on-way { display: flex; flex-direction: column; gap: 2px; min-width: 0; overflow-wrap: anywhere; }
</style>
