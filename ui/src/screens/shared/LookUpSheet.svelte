<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Look up chosen albums (Progress.dc.html, canvas version 125; George's rc.6 findings):
     matching, the sound, lyrics and the albums' artists, each done again for these albums,
     even where it was done before. Nothing is written until the preview is applied. For an
     artist's page, the whole artist: its albums and the artist itself (decision 0053). And new
     file and folder names by the library's own (Findings8.dc.html, canvas version 133; decision
     0055). And old tags cleared (Findings9.dc.html, canvas version 136; decision 0056). -->
<script>
  import { onMount } from 'svelte';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { api, isOk } from '../../lib/api.js';
  import { current, pokeJobs } from '../../lib/library.svelte.js';
  import { lyrics, loadLyrics } from '../../lib/lyrics.svelte.js';
  import { sound, loadSound } from '../../lib/sound.svelte.js';
  import { count } from '../home/home.js';
  import { TEMPLATE } from '../../lib/names.js';

  /** @type {{ folders: string[], artist?: string, close: () => void, started?: () => void, kinds?: string[], title?: string }} */
  let { folders, artist, close, started, kinds, title } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  // svelte-ignore state_referenced_locally
  // From the Actions page (decision 0071), the actions it was opened for start ticked.
  let on = $state(
    /** @type {Record<string, boolean>} */ (
      kinds
        ? Object.fromEntries(['match', 'sound', 'lyrics', 'artists', 'names', 'clean'].map((k) => [k, kinds.includes(k)]))
        : { match: false, sound: true, lyrics: false, artists: !!artist, names: false, clean: false }
    ),
  );
  // The old tags in these albums, read once Old tags is ticked; those left unticked last time
  // start unticked, and so do those a player uses (Finding 014), but for those a player shows
  // even over what the curator writes (George, 19 December 2026; decision 0065).
  let old = $state(/** @type {{ name: string, files: number, albums: number, example: string, read_by?: string[], over?: boolean }[] | null} */ (null));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  let oldFault = $state('');
  async function loadOld() {
    if (old) return;
    const { status, data } = await api(`/api/libraries/${current()?.id}/old-tags`, { folders });
    if (!isOk(status)) {
      oldFault = 'The old tags couldn’t be read. Try again.';
      return;
    }
    const used = (data.tags ?? []).filter((/** @type {{ read_by?: string[], over?: boolean }} */ t) => t.read_by?.length && !t.over).map((/** @type {{ name: string }} */ t) => t.name);
    keep = Object.fromEntries([...(data.keep ?? []), ...used].map((/** @type {string} */ n) => [n, true]));
    old = data.tags;
  }
  $effect(() => {
    if (on.clean) loadOld();
  });
  const ticked = $derived((old ?? []).filter((t) => !keep[t.name]));
  onMount(() => {
    dialog?.focus();
    loadLyrics().then(() => (on.lyrics = kinds ? kinds.includes('lyrics') && lyrics.on : lyrics.on));
    loadSound();
  });

  const KINDS = $derived([
    { id: 'match', title: 'Match again', note: 'Against MusicBrainz and your other sources, as Match does. What these albums wait with now is replaced.', ready: true },
    { id: 'sound', title: 'Tempo, key, moods and styles', note: `From the sound, on this server${sound.models === 'ready' ? '' : '; moods and styles need the models, in Settings → Sound'}.`, ready: true },
    { id: 'lyrics', title: 'Lyrics', note: lyrics.on ? 'From LRCLIB, synced where they exist.' : 'Turned off for this library: turn them on in its profile, in Settings → Profiles.', ready: lyrics.on },
    artist
      ? { id: 'artists', title: 'Picture and biography', note: `For ${artist}, if its albums are in a folder of its own, from your sources in order.`, ready: true }
      : { id: 'artists', title: 'Artist pictures and biographies', note: 'For the albums’ artists with a folder of their own, from your sources in order.', ready: true },
    on.match
      ? { id: 'names', title: 'File and folder names', note: 'Match again names them already, by the same names.', ready: false }
      : { id: 'names', title: 'File and folder names', note: `By this library’s names, ${current()?.template || TEMPLATE}, from the tags the files have, or will have once the preview is applied.`, ready: true },
    on.match
      ? { id: 'clean', title: 'Old tags', note: 'Clear them once Match again has run: an album being matched can’t take another change.', ready: false }
      : { id: 'clean', title: 'Old tags', note: 'Clears tags other programs left that the curator doesn’t read: rip logs, old IDs, tagging dates.', ready: true },
  ]);
  const cap = (/** @type {string} */ text) => text.charAt(0).toUpperCase() + text.slice(1);
  const chosen = $derived(KINDS.filter((k) => k.ready && on[k.id] && (k.id !== 'clean' || ticked.length)));
  // The button says how many old tags it clears (George's rc.13 findings).
  const clearing = $derived(chosen.some((k) => k.id === 'clean') ? `clear ${ticked.length} ${ticked.length === 1 ? 'tag' : 'tags'}` : '');
  const goLabel = $derived(
    !chosen.length ? 'Choose what to do' : chosen.length === 1 && clearing ? `Start · ${clearing}` : `Start · ${chosen.length} ${chosen.length === 1 ? 'action' : 'actions'}${clearing ? ` · ${clearing}` : ''}`,
  );

  async function go() {
    if (busy || !chosen.length) return;
    busy = true;
    const library = current()?.id;
    const done = /** @type {string[]} */ ([]);
    // What didn't start, with the service's answer, to say why (decision 0061).
    const refused = /** @type {{ title: string, result: { status: number, data: Record<string, any> } }[]} */ ([]);
    // New names and old tags are one edit of these albums: two at once would cross.
    const names = chosen.some((k) => k.id === 'names');
    const clean = chosen.some((k) => k.id === 'clean') ? ticked.map((t) => t.name) : [];
    for (const k of chosen) {
      /** @type {{ status: number, data: Record<string, any> }} */
      let result;
      if (k.id === 'match') result = await api(`/api/libraries/${library}/match`, { folders });
      else if (k.id === 'artists') result = await api(`/api/libraries/${library}/artists/look-up`, { folders });
      else if (k.id === 'names' || k.id === 'clean') {
        if (k.id === 'clean' && names) continue;
        const body = { folders, album: {}, ...(names ? { rename: true } : {}), ...(clean.length ? { clean, keep: (old ?? []).filter((t) => keep[t.name]).map((t) => t.name) } : {}) };
        result = await api(`/api/libraries/${library}/edit`, body);
        if (names && clean.length) {
          if (isOk(result.status)) done.push('file and folder names', 'old tags');
          else refused.push({ title: 'file and folder names, and old tags', result });
          continue;
        }
      } else result = await api(`/api/libraries/${library}/${k.id}`, { folders });
      if (isOk(result.status)) done.push(k.title.toLowerCase());
      else refused.push({ title: k.title.toLowerCase(), result });
    }
    busy = false;
    await pokeJobs();
    close();
    started?.();
    if (!refused.length) {
      say(`Started: ${done.join(', ')} · progress under Running now`);
      return;
    }
    // Each that didn't start, and why; what did start, first. It stays until closed.
    const lines = refused.map((r) => ({ head: `Didn’t start: ${r.title}.`, text: cap(why(r.result).text) }));
    if (done.length) lines.unshift({ head: 'Started:', text: `${done.join('; ')}. Progress under Running now.` });
    fail(lines, refused.map((r) => why(r.result).ref).find(Boolean) ?? null);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="lu-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0; overflow-wrap: anywhere;" id="lu-title" class="cq-h2">{title ?? `Actions for ${artist ?? count(folders.length, 'album')}`}</h2>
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
    {#if on.clean && !on.match}
      <div class="cq-stack" style="gap: 8px;">
        <div class="cq-row" style="justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 4px 12px;">
          <strong class="lu-head">Tags to clear from {folders.length === 1 ? 'this album' : 'these albums'}</strong>
          {#if old?.length}<span class="lu-count">{ticked.length} to clear · {old.length - ticked.length} kept</span>{/if}
        </div>
        {#if oldFault}
          <p class="cq-fielderr" role="alert" style="margin: 0;">{oldFault}</p>
        {:else if !old}
          <p class="cq-hint" style="margin: 0;">Reading the files…</p>
        {:else if !old.length}
          <p class="cq-hint" style="margin: 0;">{folders.length === 1 ? 'This album has' : 'These albums have'} no old tags.</p>
        {:else}
          <p class="lu-say">Ticked tags are cleared from the files when the preview is applied. Untick one to keep it; it stays unticked next time.{(old ?? []).some((t) => t.read_by?.length) ? ' Tags a player uses start unticked, unless a player shows them over what the curator writes.' : ''}</p>
          <div class="cq-row lu-all">
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (keep = {})}>Clear all</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (keep = Object.fromEntries((old ?? []).map((t) => [t.name, true])))}>Keep all</button>
          </div>
          <div class="lu-tags">
            {#each old as t (t.name)}
              {@const on_ = !keep[t.name]}
              <button type="button" role="checkbox" aria-checked={on_ ? 'true' : 'false'} class="lu-tag {on_ ? 'is-on' : 'is-kept'}" onclick={() => (keep[t.name] = on_)}
                ><span class="cq-check__box" aria-hidden="true"></span><code>{t.name}</code><span class="lu-word">{on_ ? 'clear' : 'keep'}<b>{count(t.files, 'file')}</b></span>{#if t.example}<small>such as “{t.example}”</small>{/if}{#if t.read_by?.length}<small class="lu-used">{t.read_by.join('; ')}{t.over ? ' · cleared, Lyrion shows what the curator writes' : ''}</small>{/if}</button
              >
            {/each}
          </div>
          <p class="cq-hint" style="margin: 0;">Only tags the curator doesn’t read are listed. Titles, artists, lyrics, moods, loudness, MusicBrainz IDs and the rest are never cleared here.</p>
        {/if}
      </div>
    {/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !chosen.length} onclick={go}>{goLabel}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>

<style>
  .lu-tags { display: flex; flex-direction: column; border-radius: 12px; border: 1px solid var(--line); }
  .lu-tag { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; min-height: 48px; padding: 6px 14px; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--ink-body); font: inherit; text-align: left; cursor: pointer; }
  .lu-tag:last-child { border-bottom: 0; }
  .lu-tag code { font: 600 13px var(--font-mono); color: var(--ink); overflow-wrap: anywhere; }
  .lu-head { font-size: 17px; }
  .lu-count { font: 600 13px var(--font-mono); color: var(--ink-body); }
  .lu-say { margin: 0; font-size: 15px; color: var(--ink-body); }
  .lu-all { gap: 8px; }
  .lu-all .cq-btn { min-height: 34px; padding: 0 12px; font-size: 14px; }
  .lu-word { font: 700 12px var(--font-mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--accent-lms); text-align: right; white-space: nowrap; }
  .lu-word b { display: block; font: 600 12px var(--font-mono); letter-spacing: 0; text-transform: none; color: var(--ink-quiet); }
  .lu-tag.is-kept code { color: var(--ink-muted); }
  .lu-tag small.lu-used { color: var(--ink-body); }
  .lu-tag.is-kept .lu-word { color: var(--ink-quiet); }
  .lu-tag small { grid-column: 2 / -1; font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .lu-tag.is-on :global(.cq-check__box) { background: var(--accent-lms); border-color: var(--accent-lms); }
</style>
