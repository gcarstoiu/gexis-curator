<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Edit several albums together (design/screens/Library.dc.html, canvas version 82;
     decision 0040): their album artist, genre and year. A field the albums share shows
     its value; one they differ in shows Mixed and changes only once something is typed. -->
<script>
  import { onMount } from 'svelte';
  import Unsaved from './Unsaved.svelte';
  import { say, fail } from '../../lib/toast.svelte.js';
  import { loadProposals } from '../../lib/matching.svelte.js';
  import { albums, loadAlbums, sendEdit } from '../../lib/albums.svelte.js';

  /** @type {{ folders: string[], close: () => void, done?: (job: number | null) => void }} */
  let { folders, close, done } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const FIELDS = /** @type {const} */ ([['albumartist', 'Album artist'], ['genre', 'Genre'], ['year', 'Year']]);
  // svelte-ignore state_referenced_locally
  const chosen = albums.list.filter((a) => folders.includes(a.folder));
  /** @param {string} key @param {import('../../lib/albums.svelte.js').Album} a */
  const valueOf = (key, a) => (key === 'albumartist' ? a.artist : key === 'genre' ? a.genre : a.year ? String(a.year) : '');
  const start = Object.fromEntries(FIELDS.map(([key]) => [key, [...new Set(chosen.map((a) => valueOf(key, a)))]]));
  const mixed = Object.fromEntries(FIELDS.map(([key]) => [key, start[key].length > 1]));
  let values = $state(Object.fromEntries(FIELDS.map(([key]) => [key, mixed[key] ? '' : (start[key][0] ?? '')])));
  const changes = $derived(
    Object.fromEntries(FIELDS.map(([key]) => key).filter((key) => (mixed[key] ? values[key] !== '' : values[key] !== (start[key][0] ?? ''))).map((key) => [key, values[key]])),
  );
  const n = $derived(Object.keys(changes).length);
  const matched = chosen.some((a) => a.matched);
  let busy = $state(false);
  let fault = $state('');
  /** @param {number} k @param {string} one @param {string} [many] */
  const count = (k, one, many) => `${k} ${k === 1 ? one : (many ?? one + 's')}`;

  async function add() {
    if (busy || !n) return;
    busy = true;
    fault = '';
    const result = await sendEdit({ folders, album: changes });
    busy = false;
    await Promise.all([loadAlbums(), loadProposals()]);
    if (!result.edited) {
      fault = result.reason;
      return;
    }
    if (result.refused.length) {
      // Some albums couldn't take the edit: said until closed, with why (decision 0061).
      fail([{ head: `${count(result.refused.length, 'album wasn’t', 'albums weren’t')} edited:`, text: result.refused[0] }]);
    }
    // What was worked out opens to check and write, as Library's actions do (decision 0081).
    done?.(result.job ?? null);
    close();
  }
  // Closing with changes in it asks first; Cancel throws them away, as it says.
  let asking = $state(false);
  function leave() {
    if (n && !busy) asking = true;
    else close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && leave()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={leave}></button>
<div class="cq-sheet" role="dialog" aria-modal="true" aria-labelledby="bk-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: nowrap;">
      <div class="cq-stack" style="gap: 4px;">
        <h2 id="bk-title" class="cq-h2" style="margin: 0;">Edit {count(folders.length, 'album')}</h2>
        <p class="cq-sub" style="margin: 0;">Only what you change here changes; everything else stays as each album has it. The changes are worked out next, for you to check and write.</p>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Close</button>
    </div>
    <div class="lb-names">
      {#each chosen.slice(0, 24) as a (a.folder)}<span class="lb-tag">{a.title}</span>{/each}
      {#if chosen.length > 24}<span class="lb-tag">{chosen.length - 24} more</span>{/if}
    </div>
    <div class="ed-fields ed-fields--three">
      {#each FIELDS as [key, label] (key)}
        <label class="cq-field {key === 'albumartist' ? 'ed-wide' : ''}"
          ><span class="cq-hint">{label}</span><input
            class="cq-input {key in changes ? 'k-changed' : ''}"
            bind:value={values[key]}
            placeholder={mixed[key] ? 'Mixed' : ''}
            inputmode={key === 'year' ? 'numeric' : undefined}
            spellcheck="false"
          /></label
        >
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">A field marked Mixed differs between the albums; left empty, each keeps its own. A new album artist or year also renames their folders, by the library’s names.</p>
    {#if matched}
      <p class="cq-hint" style="margin: 0;">Some of them are identified as MusicBrainz releases. What you change here stays changed: identifying them again later doesn’t put the releases’ values back.</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    {#if asking}
      <Unsaved n={n} keep={() => (asking = false)} discard={close} />
    {:else}
      <div class="ed-foot">
        <span class="cq-hint">{busy ? 'Working out the changes from the files…' : n === 0 ? 'No changes yet' : `${count(n, 'field')} on ${count(folders.length, 'album')}, marked in teal`}</span>
        <div class="cq-row" style="gap: 10px;">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !n} onclick={add}>Work out the changes</button>
        </div>
      </div>
    {/if}
  </div>
</div>
