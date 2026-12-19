<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The distance below which a match is chosen without asking, as drawn on the design
     canvas (K-Threshold.dc.html, version 94; decision 0041): 0 to 0.25, in hundredths,
     used from the next match. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { distance, DEFAULT_THRESHOLD, HIGHEST } from '../../lib/matching.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  // A library profile's (decision 0070).
  let draft = $state(distance(untrack(() => profile.threshold)));
  let fault = $state(false);
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const value = $derived(Number(String(draft).trim().replace(',', '.')));
  const ok = $derived(String(draft).trim() !== '' && Number.isFinite(value) && value >= 0 && value <= HIGHEST);
  const higher = $derived(ok && value > DEFAULT_THRESHOLD);

  /** @param {number} by */
  function step(by) {
    const from = ok ? value : profile.threshold;
    draft = Math.min(HIGHEST, Math.max(0, Math.round((from + by) * 100) / 100)).toFixed(2);
    fault = false;
  }

  async function save() {
    if (busy) return;
    if (!ok) {
      fault = true;
      return;
    }
    const before = profile.threshold;
    busy = true;
    const result = await changeProfile('/api/matching' + profileQuery(profile.id), { threshold: value });
    busy = false;
    if (!isOk(result.status)) {
      failed(result, 'The distance wasn’t saved');
      return;
    }
    close();
    if (result.data.threshold !== before) say(`Sure enough below ${distance(result.data.threshold)} · used from the next match`);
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
      <h2 style="min-width: 0;" id="mt-title" class="cq-h2">Sure enough below distance</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">How close an album must come to a MusicBrainz release to be chosen without asking. 0 is a perfect match: every track, length and tag agrees. Where AcoustID knows a file, it must agree too.</p>
    <div class="cq-field">
      <label class="cq-label" for="mt-value">Distance, from 0 to {HIGHEST}</label>
      <div class="cq-row" style="gap: 8px;">
        <button type="button" class="cq-btn cq-btn--quiet" aria-label="Lower by 0.01" onclick={() => step(-0.01)}>−</button>
        <input
          id="mt-value"
          class="cq-input {fault ? 'is-bad' : ''}"
          type="text"
          inputmode="decimal"
          autocomplete="off"
          bind:value={draft}
          oninput={() => (fault = false)}
          aria-invalid={fault ? 'true' : 'false'}
          aria-describedby="mt-risk{fault ? ' mt-err' : ''}"
          style="width: 7em; text-align: center;"
        />
        <button type="button" class="cq-btn cq-btn--quiet" aria-label="Higher by 0.01" onclick={() => step(0.01)}>+</button>
      </div>
      {#if fault}<p id="mt-err" class="cq-fielderr" role="alert">A number from 0 to {HIGHEST}, such as {DEFAULT_THRESHOLD}.</p>{/if}
    </div>
    <p id="mt-risk" class="cq-hint {higher ? 'cq-warn' : ''}" style="margin: 0;">
      {higher
        ? `Above ${DEFAULT_THRESHOLD}, more albums are chosen without asking, and more of them can be the wrong release: another edition of the album, or another album with the same songs. Check the preview before applying it.`
        : 'A higher value asks about fewer albums, but more of those chosen without asking can be the wrong release. A lower one sends more to review.'}
    </p>
    <p class="cq-hint" style="margin: 0;">Used from the next match. Albums matched already stay where they wait until they are matched again.</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy}>Save</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => ((draft = DEFAULT_THRESHOLD.toFixed(2)), (fault = false))}>Back to {DEFAULT_THRESHOLD}</button>
    </div>
  </form>
</div>
