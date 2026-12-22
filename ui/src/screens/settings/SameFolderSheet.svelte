<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Same new folder, as the whole-app prototype draws it (design/screens/Proto.dc.html,
     canvas version 192; decision 0075): what happens when two albums match the same
     release and would be renamed into one folder. A library profile's setting; Leave one
     where it is by default. Albums waiting now follow it at once. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';
  import { SAME } from './mock.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  let draft = $state(untrack(() => profile.same ?? 'leave'));
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function save() {
    if (busy) return;
    const was = profile.same ?? 'leave';
    const chosen = draft;
    if (chosen === was) {
      close();
      return;
    }
    busy = true;
    const result = await changeProfile('/api/matching' + profileQuery(profile.id), { same: chosen });
    busy = false;
    close();
    if (!isOk(result.status)) failed(result, 'The choice wasn’t saved');
    else say(`Same new folder: ${SAME.find(([id]) => id === chosen)?.[1] ?? ''}`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="sf-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="sf-title" class="cq-h2">Same new folder</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">For {profile.name}. When two folders are identified as the same release, such as a FLAC and an MP3 copy of one album, both would be renamed into one folder. What happens to them when you apply:</p>
    <div class="cq-stack" role="radiogroup" aria-label="Same new folder" style="gap: 10px;">
      {#each SAME as [id, title, note] (id)}
        {@const on = id === draft}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => (draft = id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}{id === 'leave' ? ' The default.' : ''}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">Albums waiting now follow it too: Library → Folders says what happens to each.</p>
    <div class="cq-row"><button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={save}>Save</button></div>
  </div>
</div>
