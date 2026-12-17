<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Look up chosen albums (Progress.dc.html, canvas version 125; George's rc.6 findings):
     matching, the sound, lyrics and the albums' artists, each done again for these albums,
     even where it was done before. Nothing is written until the preview is applied. For an
     artist's page, the whole artist: its albums and the artist itself (decision 0053). And new
     file and folder names by the library's own (Findings8.dc.html, canvas version 133; decision
     0055). -->
<script>
  import { onMount } from 'svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { api } from '../../lib/api.js';
  import { current, pokeJobs } from '../../lib/library.svelte.js';
  import { matchNew } from '../../lib/matching.svelte.js';
  import { lyrics, loadLyrics } from '../../lib/lyrics.svelte.js';
  import { sound, loadSound } from '../../lib/sound.svelte.js';
  import { count } from '../home/home.js';
  import { TEMPLATE } from '../../lib/names.js';

  /** @type {{ folders: string[], artist?: string, close: () => void, started?: () => void }} */
  let { folders, artist, close, started } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  // svelte-ignore state_referenced_locally
  let on = $state(/** @type {Record<string, boolean>} */ ({ match: false, sound: true, lyrics: false, artists: !!artist, names: false }));
  onMount(() => {
    dialog?.focus();
    loadLyrics().then(() => (on.lyrics = lyrics.on));
    loadSound();
  });

  const KINDS = $derived([
    { id: 'match', title: 'Match again', note: 'Against MusicBrainz and your other sources, as Match does. What these albums wait with now is replaced.', ready: true },
    { id: 'sound', title: 'Tempo, key, moods and styles', note: `From the sound, on this server${sound.models === 'ready' ? '' : '; moods and styles need the models, in Settings → Sound'}.`, ready: true },
    { id: 'lyrics', title: 'Lyrics', note: lyrics.on ? 'From LRCLIB, synced where they exist.' : 'Turned off: turn them on in Settings → Services and keys.', ready: lyrics.on },
    artist
      ? { id: 'artists', title: 'Picture and biography', note: `For ${artist}, if its albums are in a folder of its own, from your sources in order.`, ready: true }
      : { id: 'artists', title: 'Artist pictures and biographies', note: 'For the albums’ artists with a folder of their own, from your sources in order.', ready: true },
    on.match
      ? { id: 'names', title: 'File and folder names', note: 'Match again names them already, by the same names.', ready: false }
      : { id: 'names', title: 'File and folder names', note: `By this library’s names, ${current()?.template || TEMPLATE}, from the tags the files have, or will have once the preview is applied.`, ready: true },
  ]);
  const chosen = $derived(KINDS.filter((k) => k.ready && on[k.id]));

  async function go() {
    if (busy || !chosen.length) return;
    busy = true;
    const library = current()?.id;
    const done = /** @type {string[]} */ ([]);
    const refused = /** @type {string[]} */ ([]);
    for (const k of chosen) {
      let status = 0;
      if (k.id === 'match') status = await matchNew(folders);
      else if (k.id === 'artists') status = (await api(`/api/libraries/${library}/artists/look-up`, { folders })).status;
      else if (k.id === 'names') status = (await api(`/api/libraries/${library}/edit`, { folders, album: {}, rename: true })).status;
      else status = (await api(`/api/libraries/${library}/${k.id}`, { folders })).status;
      (status === 202 ? done : refused).push(k.title.toLowerCase());
    }
    busy = false;
    await pokeJobs();
    close();
    started?.();
    say(done.length ? `Started: ${done.join(', ')} · progress under Running now` : 'Nothing could start · the albums may be busy');
    if (refused.length && done.length) setTimeout(() => say(`Not started: ${refused.join(', ')}`), 2500);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="lu-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0; overflow-wrap: anywhere;" id="lu-title" class="cq-h2">Look up {artist ?? count(folders.length, 'album')}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">{artist ? `Its ${count(folders.length, 'album')} and the artist itself. Done again, even where it was done before.` : 'Done again for these albums, even where it was done before.'} Nothing is written: what is found waits in the preview.</p>
    <div class="cq-stack" role="group" aria-label="What to look up" style="gap: 10px;">
      {#each KINDS as k (k.id)}
        {@const ticked = k.ready && on[k.id]}
        <button type="button" role="checkbox" aria-checked={ticked ? 'true' : 'false'} class="cq-choice {ticked ? 'is-on' : ''}" disabled={busy || !k.ready} onclick={() => (on[k.id] = !on[k.id])}
          ><span class="cq-check__box" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{k.title}</strong><span class="cq-hint">{k.note}</span></span></button
        >
      {/each}
    </div>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !chosen.length} onclick={go}>{chosen.length ? `Look up · ${chosen.length} ${chosen.length === 1 ? 'kind' : 'kinds'}` : 'Choose what to look up'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
