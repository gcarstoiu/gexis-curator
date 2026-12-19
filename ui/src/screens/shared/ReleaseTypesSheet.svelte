<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The release types an artist's page lists (Findings8.dc.html, canvas version 133; George's
     rc.8 findings, decision 0055): MusicBrainz's types, and those with only unofficial
     releases. From a profile in Settings → Profiles, and from an artist's page with its figures. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { PRIMARY, SECONDARY, releaseTypes, keepReleaseTypes, loadReleaseTypes } from '../../lib/artists.svelte.js';

  // A library profile's (decision 0070): the one given, else the shown library's.
  /** @type {{ groups?: { type: string, secondary: string[] }[] | null, profile?: import('../../lib/profiles.svelte.js').Profile | null, close: () => void }} */
  let { groups = null, profile = null, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let busy = $state(false);
  let types = $state(/** @type {string[]} */ ([]));
  let extras = $state(/** @type {string[]} */ ([]));
  let unofficial = $state(false);
  const take = () => {
    const chosen = profile?.release_types ?? releaseTypes.chosen;
    types = [...chosen.types];
    extras = [...chosen.extras];
    unofficial = chosen.unofficial;
  };
  take();
  onMount(() => {
    dialog?.focus();
    if (!profile && !releaseTypes.loaded) loadReleaseTypes().then(take);
  });

  /** @param {string} id */
  const flipType = (id) => (types = types.includes(id) ? types.filter((t) => t !== id) : [...types, id]);
  /** @param {string[]} ids */
  const flipExtra = (ids) => (extras = ids.every((x) => extras.includes(x)) ? extras.filter((x) => !ids.includes(x)) : [...new Set([...extras, ...ids])]);
  /** @param {(g: { type: string, secondary: string[] }) => boolean} has */
  const n = (has) => (groups ? String(groups.filter(has).length) : '');

  async function save() {
    busy = true;
    const result = await keepReleaseTypes({ types, extras, unofficial }, profile?.id);
    busy = false;
    if (isOk(result.status)) {
      say('Saved · artist pages list these release types');
      close();
    } else failed(result, 'The release types weren’t saved');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="rt-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 id="rt-title" class="cq-h2" style="min-width: 0;">Release types on artist pages</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">A release shows when its type and everything else it is are ticked: a live album needs Albums and Live.</p>
    <div class="rt-group">
      <h3>Type</h3>
      <div class="rt-types">
        {#each PRIMARY as [id, label] (id)}
          {@const on = types.includes(id)}
          <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="rt-type {on ? 'is-on' : ''}" onclick={() => flipType(id)}
            ><span class="cq-check__box" aria-hidden="true"></span><span class="rt-label">{label}</span>{#if groups}<small>{n((g) => (g.type || 'Other') === id)}</small>{/if}</button
          >
        {/each}
      </div>
    </div>
    <div class="rt-group">
      <h3>And those that are also</h3>
      <div class="rt-types">
        {#each SECONDARY as [ids, label] (label)}
          {@const on = ids.every((x) => extras.includes(x))}
          <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="rt-type {on ? 'is-on' : ''}" onclick={() => flipExtra(ids)}
            ><span class="cq-check__box" aria-hidden="true"></span><span class="rt-label">{label}</span>{#if groups}<small>{n((g) => g.secondary.some((x) => ids.includes(x)))}</small>{/if}</button
          >
        {/each}
      </div>
    </div>
    <button type="button" role="checkbox" aria-checked={unofficial ? 'true' : 'false'} class="cq-choice {unofficial ? 'is-on' : ''}" onclick={() => (unofficial = !unofficial)}
      ><span class="cq-check__box" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>Unofficial releases too</strong><span class="cq-hint">Those that came out only as bootlegs, promotions or pseudo-releases.</span></span></button
    >
    {#if groups}<p class="cq-hint" style="margin: 0;">The figures are for the artist whose page you came from.</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={save}>Save</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>

<style>
  .rt-group { display: flex; flex-direction: column; gap: 8px; }
  .rt-group h3 { margin: 0; font: 600 11px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
  .rt-types { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
  .rt-type { display: flex; gap: 10px; align-items: center; min-height: 44px; padding: 8px 12px; border-radius: 12px; border: 1px solid var(--line); background: transparent; color: var(--ink-body); font: inherit; font-size: 15px; text-align: left; cursor: pointer; min-width: 0; }
  .rt-type.is-on { border-color: var(--accent-lms); color: var(--ink); }
  .rt-type.is-on :global(.cq-check__box) { background: var(--accent-lms); border-color: var(--accent-lms); }
  .rt-label { min-width: 0; overflow-wrap: anywhere; }
  .rt-type small { margin-left: auto; font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  @media (max-width: 640px) {
    .rt-types { grid-template-columns: minmax(0, 1fr); }
  }
</style>
