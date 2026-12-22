<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Tracks with several artists: the player a library favours where its players disagree,
     as drawn on the design canvas (Settings.dc.html, version 55). Drawn and built as
     Claude's call under decision 0029, for George's review at the end of Phase 7. -->
<script>
  import { onMount } from 'svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { setPlayers, outcomeText, andList } from '../../lib/players.svelte.js';

  // The profile's, shown for a library that uses it: what the players disagree on depends on
  // the formats in that library's files (decision 0070).
  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { profile, library, close } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const s = $derived(library.several);
  const lead = $derived(s.options.find((o) => o.id === s.favour) ?? s.options[0]);

  /** @param {{ id: string, names: string[] }} option */
  async function pick(option) {
    if (busy) return;
    if (option.id === lead?.id) {
      close();
      return;
    }
    busy = true;
    const reshaped = await setPlayers(profile, profile.players, option.id, 'The choice wasn’t saved');
    busy = false;
    close();
    if (reshaped !== null) say('Favouring ' + andList(option.names) + (reshaped ? ` · ${reshaped === 1 ? '1 album' : reshaped + ' albums'} waiting to be written updated` : ''));
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="art-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="art-title" class="cq-h2">Tracks with several artists</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">
      {profile.name}’s players disagree on how to show a track with several artists in {andList(s.conflicts)} files. Favour the player that matters most; the others show it as each choice says.
    </p>
    <div class="cq-stack" role="radiogroup" aria-label="The player to favour" style="gap: 10px;">
      {#each s.options as option (option.id)}
        {@const on = option.id === lead?.id}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => pick(option)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>Favour {andList(option.names)}</strong><span class="cq-hint">{outcomeText(option.outcomes)}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint">Albums waiting in Identify, or with changes waiting to be written, change at once. Albums already applied keep their tags.</p>
  </div>
</div>
