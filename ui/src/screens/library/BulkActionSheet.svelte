<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One of Library's actions for several albums (decision 0079; design/screens/IdentLibAC.dc.html,
     canvas version 212): for which albums, what it changes, which services it asks, how
     long it takes, and that what it finds waits in the preview, said before it starts (decision
     0035). Clean up lists the old tags it would clear, those a player reads left unticked. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { current, pokeJobs } from '../../lib/library.svelte.js';
  import { sound, duration, loadSound } from '../../lib/sound.svelte.js';
  import { TEMPLATE } from '../../lib/names.js';
  import { ACTIONS, COLOR, icon } from '../../lib/actions.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ action: string, albums: Album[], close: () => void, started?: () => void }} */
  let { action, albums, close, started } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** @param {string[]} names */
  const listed = (names) => (names.length <= 3 ? names.join(', ').replace(/, ([^,]*)$/, ' and $1') : `${names.slice(0, 2).join(', ')} and ${names.length - 2} more`);
  // svelte-ignore state_referenced_locally
  const name = (ACTIONS.find(([id]) => id === action) ?? [action, action])[1];
  const folders = $derived(albums.map((a) => a.folder));
  const tracks = $derived(albums.reduce((n, a) => n + (a.files ?? 0), 0));
  const artists = $derived([...new Set(albums.map((a) => a.artist).filter(Boolean))]);

  // The old tags in these albums: those a player reads start unticked, but for those it
  // shows even over what the curator writes (decision 0065), as Look up's did.
  let old = $state(/** @type {{ name: string, files: number, albums: number, example: string, read_by?: string[], over?: boolean }[] | null} */ (null));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  let oldFault = $state('');
  onMount(async () => {
    dialog?.focus();
    if (action === 'sound') loadSound();
    if (action !== 'clean') return;
    const { status, data } = await api(`/api/libraries/${current()?.id}/old-tags`, { folders });
    if (!isOk(status)) {
      oldFault = 'The old tags couldn’t be read. Try again.';
      return;
    }
    const used = (data.tags ?? []).filter((/** @type {{ read_by?: string[], over?: boolean }} */ t) => t.read_by?.length && !t.over).map((/** @type {{ name: string }} */ t) => t.name);
    keep = Object.fromEntries([...(data.keep ?? []), ...used].map((/** @type {string} */ n) => [n, true]));
    old = data.tags;
  });
  const clearing = $derived((old ?? []).filter((t) => !keep[t.name]));

  const facts = $derived.by(() => {
    const forWhom = action === 'artists' ? `${count(artists.length, 'artist')}: ${listed(artists)}` : `${count(albums.length, 'album')}: ${listed(albums.map((a) => a.title))}`;
    const minutes = Math.max(1, Math.round((tracks * 1.5) / 90));
    const long = duration(tracks, sound.settings, sound.models === 'ready');
    /** @type {Record<string, [string, string, string]>} */
    const what = {
      rename: [`Folder and file names, by the library’s pattern, ${current()?.template || TEMPLATE}. Disc folders, an album in two folders and a folder holding two albums are put right. No tag is touched; an album already named so is left as it is.`, 'No outside service.', 'A moment for each album.'],
      covers: ['A front cover for each, embedded in its files and saved as cover.jpg in its folder, from the first of your cover sources that has one for its release.', 'Your cover sources, in the order set in Settings → Profiles.', 'A request or two for each album.'],
      clean: ['Clears the tags ticked below, which other programs left. The tags your players read stay.', 'No outside service.', 'A moment for each album.'],
      sound: [`Each track’s tempo and key${sound.models === 'ready' ? ', moods and styles' : ''}, worked out from the sound on this server. Styles are added to the genres; a tempo or key already in a file is kept.`, 'None: it runs here. Nothing is sent anywhere.', long ? `About ${long} at your settings in Settings → Sound; slower processors take longer.` : 'The analysis is paused in Settings → Sound: it starts once you choose when it runs.'],
      lyrics: ['Lyrics for each track without synced lyrics, by its title, artist, album and length; synced where LRCLIB has them, as a file beside the track.', 'LRCLIB.', `About ${minutes < 60 ? count(minutes, 'minute') : count(Math.round(minutes / 60), 'hour')}: LRCLIB is asked about 90 times a minute.`],
      artists: ['A picture, a background and a biography for each artist with a folder of their own, with its source and licence.', 'MusicBrainz, then your sources for pictures and biographies, in the order set in Settings → Profiles.', 'A few requests for each artist.'],
    };
    const [changes, asks, takes] = what[action] ?? ['', '', ''];
    return [
      ['For', forWhom],
      ['Changes', changes],
      ['Asks', asks],
      ['Takes', takes],
      ['Then', 'What it finds waits in the preview until you apply it. Each album can be put back from Jobs once applied.'],
    ];
  });
  const ready = $derived(!busy && albums.length > 0 && (action !== 'clean' || clearing.length > 0));

  async function start() {
    if (!ready) return;
    busy = true;
    const library = current()?.id;
    /** @type {{ status: number, data: Record<string, any> }} */
    let result;
    if (action === 'rename') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, rename: true });
    else if (action === 'covers') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, find_cover: true });
    else if (action === 'clean') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, clean: clearing.map((t) => t.name), keep: (old ?? []).filter((t) => keep[t.name]).map((t) => t.name) });
    else if (action === 'artists') result = await api(`/api/libraries/${library}/artists/look-up`, { folders });
    else result = await api(`/api/libraries/${library}/${action}`, { folders });
    busy = false;
    if (!isOk(result.status)) {
      fail([{ head: `${name} didn’t start.`, text: why(result).text }], why(result).ref);
      return;
    }
    // Worded before closing: once closed, the sheet's props are gone (LESSONS, 2026-12-19).
    const said = `Started: ${name.toLowerCase()} · ${action === 'artists' ? count(artists.length, 'artist') : count(albums.length, 'album')} · what it finds waits in the preview`;
    await pokeJobs();
    close();
    started?.();
    say(said);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />
<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ba-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <div class="cq-row" style="gap: 12px; flex-wrap: nowrap; min-width: 0;">
        <span class="ba-ico" style="background: {COLOR[action]}26;">{@html icon(action)}</span>
        <h2 id="ba-title" class="cq-h2" style="margin: 0;">{name} · {action === 'artists' ? count(artists.length, 'artist') : count(albums.length, 'album')}</h2>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <dl class="ba-facts">
      {#each facts as [k, v] (k)}<dt>{k}</dt><dd>{v}</dd>{/each}
    </dl>
    {#if action === 'clean'}
      {#if oldFault}<p class="cq-fielderr" role="alert" style="margin: 0;">{oldFault}</p>
      {:else if !old}<p class="cq-hint">Reading the old tags in these albums…</p>
      {:else if !old.length}<p class="cq-hint">None of these albums has old tags to clear.</p>
      {:else}
        <div class="cq-stack" role="group" aria-label="Old tags" style="gap: 6px;">
          {#each old as t (t.name)}
            <label class="ba-tag">
              <input type="checkbox" checked={!keep[t.name]} onchange={() => (keep = { ...keep, [t.name]: !keep[t.name] })} />
              <span><strong>{t.name}</strong><small>{count(t.files, 'file')} in {count(t.albums, 'album')}{t.read_by?.length ? ` · read by ${t.read_by.join(', ')}` : ''}{t.example ? ` · ${t.example}` : ''}</small></span>
            </label>
          {/each}
        </div>
      {/if}
    {/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={!ready} onclick={start}>{action === 'clean' && clearing.length ? `Start · clear ${count(clearing.length, 'tag')}` : 'Start'}</button>
    </div>
  </div>
</div>

<style>
  .ba-ico { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 14px; }
  .ba-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .ba-facts { margin: 0; display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 8px 14px; font-size: 15px; }
  .ba-facts dt { color: var(--ink-quiet); }
  .ba-facts dd { margin: 0; overflow-wrap: anywhere; }
  .ba-tag { display: flex; gap: 10px; align-items: flex-start; padding: 8px 10px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); cursor: pointer; }
  .ba-tag input { margin-top: 3px; width: 18px; height: 18px; accent-color: var(--accent-lms); }
  .ba-tag span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .ba-tag small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  @media (max-width: 640px) {
    .ba-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .ba-facts dd { margin-bottom: 8px; }
  }
</style>
