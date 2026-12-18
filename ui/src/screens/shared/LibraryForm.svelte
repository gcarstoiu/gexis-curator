<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library's folder, what it does with the files, where copies go and the players
     that read it: first start's library step, and Add a library (ph-first-release). Folders are
     chosen by browsing (design/screens/Picks.dc.html, canvas version 83; decision 0040):
     while browsing, the explorer takes the form's place, and `browsing` tells the sheet
     or step around it to step aside. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { lib } from '../../lib/library.svelte.js';
  import { players as offer, loadPlayers } from '../../lib/players.svelte.js';
  import { MODES } from '../start/mock.js';
  import Explorer from './Explorer.svelte';

  /** @typedef {{ folder: string, mode: string, copy_to: string | null, players: string[] }} Chosen */
  /** @type {{ value: Chosen, ready: boolean, browsing?: '' | 'library' | 'copies' }} */
  let { value = $bindable(), ready = $bindable(), browsing = $bindable('') } = $props();

  // The choices start from what was chosen before (first start's Back keeps them).
  const was = untrack(() => value);
  /** @type {{ path: string, writable: boolean } | null} */
  let folder = $state(was.folder ? { path: was.folder, writable: true } : null);
  let modeId = $state(was.mode);
  /** @type {{ path: string, into: string } | null} */
  let dest = $state(was.copy_to ? { path: was.copy_to, into: '' } : null);
  let ticked = $state([...was.players]);
  let mounts = $state(-1);

  onMount(async () => {
    const [{ status, data }] = await Promise.all([api('/api/folders'), offer.loaded ? null : loadPlayers()]);
    if (isOk(status)) mounts = data.folders.length;
  });

  const isCopy = $derived(modeId === 'copy');
  /** Copies landing in another library's folder are written that library's way (0023). */
  const landing = $derived(
    isCopy && dest ? (lib.libraries.find((l) => dest?.path === l.folder || dest?.path.startsWith(l.folder + '/')) ?? null) : null,
  );
  const readOnly = $derived(!!folder && !folder.writable && !isCopy);

  /** @param {string} id */
  function flip(id) {
    const on = ticked.includes(id);
    const order = offer.offered.map((p) => p.id);
    ticked = (on ? (ticked.length > 1 ? ticked.filter((x) => x !== id) : ticked) : [...ticked, id]).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  }

  $effect(() => {
    value = { folder: folder?.path ?? '', mode: modeId, copy_to: isCopy ? (dest?.path ?? null) : null, players: landing ? [...landing.players] : [...ticked] };
    ready = !!folder && !readOnly && (!isCopy || !!dest) && (landing ? landing.players.length > 0 : ticked.length > 0);
  });

  /** @param {{ path: string, writable?: boolean }} picked */
  function pickFolder(picked) {
    folder = { path: picked.path, writable: picked.writable ?? true };
    // Copies can't go into the library's own folder.
    if (dest && (dest.path === picked.path || dest.path.startsWith(picked.path + '/'))) dest = null;
    browsing = '';
  }
  /** @param {{ path: string, into?: string }} picked */
  function pickDest(picked) {
    dest = { path: picked.path, into: picked.into ?? '' };
    browsing = '';
  }
</script>

{#if browsing === 'library'}
  <div class="cq-stack" style="gap: 12px;">
    <h2 class="cq-h2" style="margin: 0;">The library’s folder</h2>
    <p class="cq-sub" style="margin: 0;">Open folders until you’re in the one that holds this library’s music, then use it. A folder inside another library can’t be one.</p>
    <Explorer purpose="library" pick={pickFolder} cancel={() => (browsing = '')} />
  </div>
{:else if browsing === 'copies'}
  <div class="cq-stack" style="gap: 12px;">
    <h2 class="cq-h2" style="margin: 0;">Where copies go</h2>
    <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside this library’s own.</p>
    <Explorer purpose="copies" exclude={folder?.path ?? ''} pick={pickDest} cancel={() => (browsing = '')} />
  </div>
{:else}
  <div class="cq-stack" style="gap: 14px;">
    <span class="cq-label">Folder</span>
    {#if mounts === 0}
      <p class="cq-fielderr" role="alert">No folder is mounted into the container yet. Add your music folder in the container template, then open this page again.</p>
    {/if}
    <div class="pk-field {folder ? '' : 'is-empty'}">
      <span class="cq-stack" style="gap: 2px; min-width: 0;"
        ><span class="cq-path" style="overflow-wrap: anywhere;">{folder?.path ?? 'No folder chosen yet'}</span><span class="cq-hint"
          >{folder ? (folder.writable ? 'Mounted with write access' : 'Mounted read-only') : 'Browse the folders mounted into the container'}</span
        ></span
      >
      <button type="button" class="cq-btn cq-btn--ghost" disabled={mounts === 0} onclick={() => (browsing = 'library')}>{folder ? 'Change' : 'Browse'}</button>
    </div>
    <span class="cq-label">What it does with the files</span>
    <div class="cq-stack" style="gap: 10px;">
      {#each MODES as [id, title, note] (id)}
        <button type="button" class="cq-choice {modeId === id ? 'is-on' : ''}" onclick={() => (modeId = id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
    {#if readOnly}<p class="cq-fielderr" role="alert">This folder is mounted read-only, so the library can only build a clean copy.</p>{/if}
    {#if isCopy}
      <span class="cq-label">Copies go to</span>
      <div class="pk-field {dest ? '' : 'is-empty'}">
        <span class="cq-stack" style="gap: 2px; min-width: 0;"
          ><span class="cq-path" style="overflow-wrap: anywhere;">{dest?.path ?? 'No folder chosen yet'}</span><span class="cq-hint"
            >{dest ? (landing ? `Into the ${landing.name} library: written the way it is` : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
          ></span
        >
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = 'copies')}>{dest ? 'Change' : 'Browse'}</button>
      </div>
    {/if}
    <span class="cq-label">The players that read it</span>
    {#if landing}
      <p class="cq-hint">Set by {landing.name}, where its copies land: {landing.player_names.join(', ')}.</p>
    {:else}
      <div class="cq-checks" role="group" aria-label="Players that read it">
        {#each offer.offered as p (p.id)}
          {@const on = ticked.includes(p.id)}
          <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" onclick={() => flip(p.id)}
            ><span class="cq-check__box" aria-hidden="true"></span>{p.name}</button
          >
        {/each}
      </div>
      <p class="cq-hint">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</p>
    {/if}
  </div>
{/if}
