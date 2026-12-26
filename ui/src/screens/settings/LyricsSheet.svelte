<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Lyrics from LRCLIB, said before they are turned on (Lyrics.dc.html, canvas version 124;
     decision 0049): where they come from, that it states no licence, and where they go. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function flip() {
    if (busy) return;
    busy = true;
    const on = !profile.lyrics;
    // Worded before the sheet closes: once closed, it no longer has its profile.
    const name = profile.name;
    const result = await changeProfile('/api/lyrics' + profileQuery(profile.id), { on });
    busy = false;
    close();
    if (!isOk(result.status)) failed(result, on ? 'Lyrics weren’t turned on' : 'Lyrics weren’t turned off');
    else say(on ? `Lyrics on for ${name} · find them from Home` : `Lyrics off for ${name} · nothing more is looked up`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ly-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="ly-title" class="cq-h2">Lyrics from LRCLIB</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">Lyrics come from LRCLIB, a free, crowd-sourced collection, synced to the music where it has them. It states no licence for the lyrics: keeping them in your files is your own choice.</p>
    <p class="cq-sub" style="margin: 0;">Synced lyrics are saved in each track and in a .lrc file beside it; plain ones in the track and a .txt file. Lyrics already synced are never changed; plain ones are replaced only by synced ones.</p>
    <p class="cq-hint" style="margin: 0;">Nothing is looked up until you start it, from Home or Library. What it finds is written at once, and each album’s Changes can undo it.</p>
    <div class="cq-row">
      <button type="button" class="cq-btn {profile.lyrics ? 'cq-btn--quiet' : 'cq-btn--primary'}" disabled={busy} onclick={flip}>{profile.lyrics ? 'Turn off' : 'Turn on'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
