<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The ID3 version a library writes MP3s in, as drawn on the design canvas
     (Settings.dc.html, version 55). Drawn and built as Claude's call under decision 0029,
     for George's review at the end of Phase 7. A library profile's since decision 0070. -->
<script>
  import { onMount } from 'svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { setId3 } from '../../lib/players.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  const now = $derived(profile.id3 ?? '2.4');
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const OPTIONS = [
    ['2.4', 'ID3v2.4', 'Read by Lyrion, Jellyfin and Plex. Several artists can be kept apart.'],
    ['2.3', 'ID3v2.3', 'For players that read only ID3v2.3, such as some car stereos. Several artists can’t be kept apart, except in Lyrion and Gexis Player, which split “Tryad; Joana Smith”.'],
  ];

  /** @param {string} id @param {string} title */
  async function pick(id, title) {
    if (busy) return;
    if (id === now) {
      close();
      return;
    }
    busy = true;
    const reshaped = await setId3(profile, id);
    busy = false;
    close();
    if (reshaped !== null) say('MP3s written as ' + title + (reshaped ? ` · ${reshaped === 1 ? '1 album' : reshaped + ' albums'} waiting to be written updated` : ''));
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="id3-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="id3-title" class="cq-h2">ID3 version for MP3</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <div class="cq-stack" role="radiogroup" aria-label="ID3 version" style="gap: 10px;">
      {#each OPTIONS as [id, title, note] (id)}
        {@const on = id === now}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => pick(id, title)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint">MP3s are written in this version from the next change on. Albums whose changes wait to be written change at once.</p>
  </div>
</div>
