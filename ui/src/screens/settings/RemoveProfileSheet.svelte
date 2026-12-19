<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Remove a library profile that no library uses (decision 0070, Claude's call for George's
     review). Nothing in any library changes. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { removeProfile } from '../../lib/profiles.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let busy = $state(false);
  onMount(() => dialog?.focus());

  async function remove() {
    if (busy) return;
    busy = true;
    const name = profile.name;
    const result = await removeProfile(profile);
    busy = false;
    if (!isOk(result.status)) {
      failed(result, 'The profile wasn’t removed');
      return;
    }
    close();
    say(`${name} removed`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="rp-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="rp-title" class="cq-h2">Remove {profile.name}?</h2>
    <p class="cq-sub" style="margin: 0;">No library uses it, so nothing in any library changes. Its settings can’t be brought back.</p>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={remove}>Remove {profile.name}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
