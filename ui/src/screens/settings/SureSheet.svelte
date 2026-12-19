<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a match that is sure enough does, as drawn on the design canvas (K-Sure.dc.html,
     version 94; decision 0041): wait in the preview, the default, or be applied as soon
     as the match ends. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';
  import { SURE } from './mock.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  /** @param {string} id */
  async function pick(id) {
    if (busy) return;
    if (id === profile.sure) {
      close();
      return;
    }
    busy = true;
    const result = await changeProfile('/api/matching' + profileQuery(profile.id), { sure: id });
    busy = false;
    close();
    if (!isOk(result.status)) failed(result, 'The choice wasn’t saved');
    else say(id === 'apply' ? 'Sure matches are applied when a match ends · from the next match' : 'Sure matches wait in the preview');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="sm-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="sm-title" class="cq-h2">Matches that are sure enough</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <div class="cq-stack" role="radiogroup" aria-label="Matches that are sure enough" style="gap: 10px;">
      {#each SURE as [id, title, note] (id)}
        {@const on = id === profile.sure}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => pick(id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">Albums picked in review or edited by hand always wait in the preview. Albums waiting there now stay until they are applied.</p>
  </div>
</div>
