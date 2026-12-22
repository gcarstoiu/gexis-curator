<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The score from which a match is chosen without asking, as drawn in the whole-app
     prototype (canvas version 191): a percentage, 100 × (1 − distance) (decision 0074),
     from 75% to 100% in whole points, used from the next match. Stored as the distance
     decision 0041 set: 96% is its 0.04. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { needed, fromScore, DEFAULT_PERCENT, LOWEST_PERCENT } from '../../lib/matching.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  // A library profile's (decision 0070).
  let draft = $state(Math.max(LOWEST_PERCENT, needed(untrack(() => profile.threshold))));
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const lower = $derived(draft < DEFAULT_PERCENT);

  /** @param {number} by */
  function step(by) {
    draft = Math.min(100, Math.max(LOWEST_PERCENT, draft + by));
  }

  async function save() {
    if (busy) return;
    const before = profile.threshold;
    busy = true;
    const result = await changeProfile('/api/matching' + profileQuery(profile.id), { threshold: fromScore(draft) });
    busy = false;
    if (!isOk(result.status)) {
      failed(result, 'The score wasn’t saved');
      return;
    }
    close();
    if (result.data.threshold !== before) say(`Sure enough at ${needed(result.data.threshold)}% or more · used when folders are next identified`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="mt-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="mt-title" class="cq-h2">Sure enough at</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">For {profile.name}. How close a folder must come to a MusicBrainz release for it to be sure. 100% is a perfect match: every track, length and tag agrees. Where AcoustID knows a file, it must agree too.</p>
    <div class="cq-field">
      <span class="cq-label" id="mt-label">Score, from {LOWEST_PERCENT}% to 100%</span>
      <div class="cq-row" style="gap: 8px; flex-wrap: nowrap;">
        <button type="button" class="cq-btn cq-btn--quiet mt-step" aria-label="Lower by 1%" disabled={draft <= LOWEST_PERCENT} onclick={() => step(-1)}>−</button>
        <output class="mt-value" aria-labelledby="mt-label" aria-live="polite">{draft}%</output>
        <button type="button" class="cq-btn cq-btn--quiet mt-step" aria-label="Higher by 1%" disabled={draft >= 100} onclick={() => step(1)}>+</button>
      </div>
    </div>
    <p class="cq-hint {lower ? 'cq-warn' : ''}" style="margin: 0;">
      {lower
        ? `Below ${DEFAULT_PERCENT}%, more albums are chosen without asking, and more of them can be the wrong release: another edition of the album, or another album with the same songs. Check what each folder is identified as before using it.`
        : 'A lower score asks you to pick a release for fewer folders, but more of the sure ones can be the wrong release. A higher one asks you about more.'}
    </p>
    <p class="cq-hint" style="margin: 0;">Used when folders are next identified. Folders identified already stay as they are until they are identified again.</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy}>Save</button>
      {#if draft !== DEFAULT_PERCENT}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (draft = DEFAULT_PERCENT)}>Back to {DEFAULT_PERCENT}%</button>
      {/if}
    </div>
  </form>
</div>

<style>
  .mt-step {
    flex: none;
    min-width: 52px;
  }
  .mt-value {
    min-width: 5em;
    text-align: center;
    font: 600 20px var(--font-mono);
  }
</style>
