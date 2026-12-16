<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library's folder, what it does with the files, where copies go and the players
     that read it: first start's library step, and Add a library (Phase 12). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api } from '../../lib/api.js';
  import { lib } from '../../lib/library.svelte.js';
  import { players as offer, loadPlayers } from '../../lib/players.svelte.js';
  import { MODES } from '../start/mock.js';

  /** @typedef {{ folder: string, mode: string, copy_to: string | null, players: string[] }} Chosen */
  /** @type {{ value: Chosen, ready: boolean }} */
  let { value = $bindable(), ready = $bindable() } = $props();

  /** @type {{ path: string, writable: boolean, library: boolean }[]} */
  let mounted = $state([]);
  let read = $state(false);
  // The choices start from what was chosen before (first start's Back keeps them).
  const was = untrack(() => value);
  let folder = $state(0);
  let modeId = $state(was.mode);
  let dest = $state(-1);
  let ticked = $state([...was.players]);

  onMount(async () => {
    const [{ status, data }] = await Promise.all([api('/api/folders'), offer.loaded ? null : loadPlayers()]);
    if (status === 200) mounted = data.folders;
    folder = Math.max(0, FOLDERS.findIndex((f) => f.path === was.folder));
    dest = dests.findIndex((d) => d.path === was.copy_to);
    read = true;
  });

  const isCopy = $derived(modeId === 'copy');
  /** A library's folder: one that isn't a library yet. */
  const FOLDERS = $derived(mounted.filter((f) => !f.library));
  const folderPath = $derived(FOLDERS[folder]?.path ?? '');
  /** Where copies go: any other mounted folder it may write, another library's included. */
  const dests = $derived(
    mounted
      .filter((f) => f.writable && f.path !== folderPath)
      .map((f) => {
        const home = lib.libraries.find((l) => l.folder === f.path);
        return { path: f.path, home, note: home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access' };
      }),
  );
  const destPath = $derived((dests[dest] ?? dests[0])?.path ?? '');
  const landing = $derived(isCopy ? dests.find((d) => d.path === destPath)?.home ?? null : null);

  /** @param {string} id */
  function flip(id) {
    const on = ticked.includes(id);
    const order = offer.offered.map((p) => p.id);
    ticked = (on ? (ticked.length > 1 ? ticked.filter((x) => x !== id) : ticked) : [...ticked, id]).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  }

  $effect(() => {
    value = { folder: folderPath, mode: modeId, copy_to: isCopy ? destPath : null, players: landing ? [...landing.players] : [...ticked] };
    ready = read && !!folderPath && (!isCopy || !!destPath) && (landing ? landing.players.length > 0 : ticked.length > 0);
  });
</script>

<div class="cq-stack" style="gap: 14px;">
  <span class="cq-label">Folder</span>
  {#if read && FOLDERS.length === 0}
    <p class="cq-fielderr" role="alert">
      {mounted.length ? 'Every mounted folder is a library already.' : 'No folder is mounted into the container yet.'} Add your music folder in the container template, then open this page again.
    </p>
  {/if}
  <div class="cq-stack" style="gap: 10px;">
    {#each FOLDERS as f, i (f.path)}
      <button type="button" class="cq-choice {folder === i ? 'is-on' : ''}" onclick={() => (folder = i)}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"
          ><span class="cq-path cq-after">{f.path}</span><span class="cq-hint">{f.writable ? 'Mounted with write access' : 'Mounted read-only'}</span></span
        ></button
      >
    {/each}
  </div>
  <span class="cq-label">What it does with the files</span>
  <div class="cq-stack" style="gap: 10px;">
    {#each MODES as [id, title, note] (id)}
      <button type="button" class="cq-choice {modeId === id ? 'is-on' : ''}" onclick={() => (modeId = id)}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
      >
    {/each}
  </div>
  {#if isCopy}
    <span class="cq-label">Copies go to</span>
    {#if dests.length === 0}
      <p class="cq-fielderr" role="alert">No other folder is mounted with write access. Add one in the container template, or clean in place.</p>
    {/if}
    <div class="cq-stack" style="gap: 10px;">
      {#each dests as d, i (d.path)}
        <button type="button" class="cq-choice {destPath === d.path ? 'is-on' : ''}" onclick={() => (dest = i)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><span class="cq-path cq-after">{d.path}</span><span class="cq-hint">{d.note}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint">Only folders mounted into the container with write access are listed, never the library’s own folder. To use another, add it in the container template.</p>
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
