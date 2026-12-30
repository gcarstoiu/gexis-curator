<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a profile says of mixed folders (decisions 0128 and 0130), as drawn on the canvas page
     "Loose tracks: Sort out again" (DL-profile.dc.html): from how many songs on an album among
     them is listed, how much of it has to be there for it not to come last, and when a song is
     unsure. -->
<script>
  import { isOk } from '../../lib/api.js';
  import { failed } from '../../lib/toast.svelte.js';
  import { changeProfile } from '../../lib/profiles.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile }} */
  let { profile } = $props();
  const limits = $derived(profile.loose);
  let busy = $state(false);
  const SHARES = /** @type {[number, string][]} */ ([[0.25, 'A quarter'], [0.5, 'Half'], [0.75, 'Three quarters'], [1, 'All']]);

  /** @param {{ files?: number, share?: number, sure?: number }} change */
  async function set(change) {
    if (busy) return;
    busy = true;
    const result = await changeProfile(`/api/profiles/${profile.id}/loose`, change);
    busy = false;
    if (!isOk(result.status)) failed(result, 'The limit wasn’t saved');
  }
</script>

{#snippet step(/** @type {string} */ says, /** @type {string} */ less, /** @type {string} */ more, /** @type {boolean} */ min, /** @type {boolean} */ max, /** @type {(by: number) => void} */ go)}
  <div class="ll-step">
    <button type="button" class="cq-btn cq-btn--quiet" aria-label={less} disabled={busy || min} onclick={() => go(-1)}>−</button>
    <output aria-live="polite">{says}</output>
    <button type="button" class="cq-btn cq-btn--quiet" aria-label={more} disabled={busy || max} onclick={() => go(1)}>+</button>
  </div>
{/snippet}

<div class="cq-setrow">
  <div class="cq-setrow__text">
    <span class="cq-setrow__label">Show an album from</span>
    <span class="cq-setrow__note">How many songs of one album a mixed folder needs for the album to be listed there. With fewer, they are single songs. A lower number lists more albums you have only a little of.</span>
  </div>
  {@render step(`${limits.files} songs`, 'One song less', 'One song more', limits.files <= 2, limits.files >= 10, (by) => set({ files: limits.files + by }))}
</div>
<div class="cq-setrow">
  <div class="cq-setrow__text">
    <span class="cq-setrow__label">Albums with less than this last</span>
    <span class="cq-setrow__note">In a mixed folder, complete albums come first, and those with less than this of their tracks after all others. With a higher share, more of them do.</span>
  </div>
  <div class="cq-seg ll-seg" role="group" aria-label="How much of an album has to be there">
    {#each SHARES as [share, label] (share)}<button type="button" class={limits.share === share ? 'is-on' : ''} aria-pressed={limits.share === share} disabled={busy} onclick={() => limits.share !== share && set({ share })}>{label}</button>{/each}
  </div>
</div>
<div class="cq-setrow">
  <div class="cq-setrow__text">
    <span class="cq-setrow__label">A song is unsure below</span>
    <span class="cq-setrow__note">How well its sound must match, unless its tags name the same song. Unsure songs wait for your yes. A lower score asks you less often, and lets more wrong songs through.</span>
  </div>
  {@render step(`${limits.sure}%`, 'Lower by 5%', 'Higher by 5%', limits.sure <= 50, limits.sure >= 100, (by) => set({ sure: limits.sure + 5 * by }))}
</div>

<style>
  .ll-step { display: inline-flex; align-items: center; gap: 6px; }
  .ll-step button { min-width: 48px; }
  .ll-step output { min-width: 84px; text-align: center; font: 600 17px var(--font-mono); }
  .ll-seg .is-on { background: var(--accent-lms); color: #10201b; }
  @media (max-width: 640px) {
    .ll-seg { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
</style>
