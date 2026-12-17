<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Libraries tab of design/screens/Settings.dc.html (canvas version 55), on the real
     libraries. Players, the player favoured for tracks with several artists and the ID3
     version are wired (Phase 7); what a library does with the files, where copies go, its
     names, and adding a library through sheets (ph-first-release, K-Libraries.dc.html). -->
<script>
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { lib, loadLibraries } from '../../lib/library.svelte.js';
  import { players, loadPlayers, setPlayers, severalRow } from '../../lib/players.svelte.js';
  import SeveralSheet from './SeveralSheet.svelte';
  import Id3Sheet from './Id3Sheet.svelte';
  import ModeSheet from './ModeSheet.svelte';
  import WatchSheet from './WatchSheet.svelte';
  import NamesSheet from './NamesSheet.svelte';
  import AddLibrarySheet from './AddLibrarySheet.svelte';
  import { TEMPLATE, example } from '../../lib/names.js';
  import ReleaseTypesSheet from '../shared/ReleaseTypesSheet.svelte';
  import { releaseTypes, loadReleaseTypes, typesLine } from '../../lib/artists.svelte.js';

  const ACCENTS = ['var(--group-audio)', 'var(--group-sources)'];
  const MODE_SAYS = /** @type {Record<string, [string, string]>} */ ({
    move: ['Moved in when applied', 'New albums are matched where they land, then tagged and moved into their library.'],
    inplace: ['Clean in place', 'Changes the files where they are, after a preview. The undo record keeps what each file had.'],
    copy: ['Build a clean copy', 'Leaves these files untouched and writes a tidied copy into another folder.'],
  });

  /** @type {{ kind: 'several' | 'id3' | 'mode' | 'names' | 'watch', id: number } | null} */
  let sheet = $state(null);
  let adding = $state(false);
  let saving = $state(false);
  let typesOpen = $state(false);
  const open = $derived(sheet ? lib.libraries.find((l) => l.id === sheet?.id) ?? null : null);

  onMount(() => {
    if (!lib.loaded) loadLibraries();
    if (!players.loaded) loadPlayers();
    if (!releaseTypes.loaded) loadReleaseTypes();
  });

  /** @param {import('../../lib/library.svelte.js').Library} library @param {string} id */
  async function flip(library, id) {
    if (saving) return;
    const on = library.players.includes(id);
    if (on && library.players.length === 1) {
      say('At least one player reads a library');
      return;
    }
    const order = players.offered.map((p) => p.id);
    const next = (on ? library.players.filter((x) => x !== id) : [...library.players, id]).sort((a, b) => order.indexOf(a) - order.indexOf(b));
    const favour = library.favour && next.includes(library.favour) ? library.favour : null;
    saving = true;
    const reshaped = await setPlayers(library, next, favour);
    saving = false;
    if (reshaped === null) say('The players couldn’t be saved · try again');
    else if (reshaped) say(`${reshaped === 1 ? '1 album' : reshaped + ' albums'} in the preview updated for the players`);
  }

  /** @param {number | null} id */
  const nameOf = (id) => lib.libraries.find((l) => l.id === id)?.name ?? 'another library';
</script>

{#snippet flow(/** @type {import('../../lib/library.svelte.js').Library} */ library)}
  {@const copy = library.mode === 'copy'}
  <div class="cq-setrow cq-setrow--stack">
    <span class="cq-setrow__label">Where the tidied files end up</span>
    <div class="cq-flow {copy ? '' : 'is-one'}">
      <div class="cq-flow__end">
        <span class="gx-label">{copy ? 'Originals' : 'The files'}</span>
        <span class="cq-path cq-after">{library.folder}</span>
        <span class="cq-hint">{copy ? 'Read only from now on. Never written to again.' : 'Tidied where they are, after a preview.'}</span>
      </div>
      {#if copy}
        <span class="cq-flow__arrow" aria-hidden="true">→</span>
        <div class="cq-flow__end cq-flow__end--to">
          <span class="gx-label">Tidied copy</span>
          <span class="cq-path cq-after">{library.copy_to}</span>
          <span class="cq-hint">{library.set_by ? `Among ${nameOf(library.set_by)}’s tidied files, tagged and named the way ${nameOf(library.set_by)} is.` : 'Each album copied here, then tagged and named.'}</span>
        </div>
      {/if}
    </div>
  </div>
{/snippet}

{#snippet playerRow(/** @type {import('../../lib/library.svelte.js').Library} */ library)}
  <div class="cq-setrow">
    <div class="cq-setrow__text">
      <span class="cq-setrow__label">Players that read it</span>
      <span class="cq-setrow__note">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</span>
    </div>
    <div class="cq-checks" role="group" aria-label="Players that read {library.name}">
      {#each players.offered as p (p.id)}
        {@const on = library.players.includes(p.id)}
        <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" disabled={saving} onclick={() => flip(library, p.id)}
          ><span class="cq-check__box" aria-hidden="true"></span>{p.name}</button
        >
      {/each}
    </div>
  </div>
{/snippet}

<div class="cq-stack">
  <!-- A watched folder is set on the library its albums move into (decision 0056). -->
  {#each lib.libraries.filter((l) => !l.watched_for) as library, i (library.id)}
    {@const row = severalRow(library)}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label={library.name} accent={ACCENTS[i % ACCENTS.length]} />
      {@render flow(library)}
      <SettingRow
        type="choice"
        label="What it does with the files"
        value={MODE_SAYS[library.mode][0]}
        note={MODE_SAYS[library.mode][1]}
        marks="R"
        onTap={() => (sheet = { kind: 'mode', id: library.id })}
      />
      {#if library.mode === 'copy'}
        <SettingRow
          type="choice"
          label="Copies go to"
          value={library.set_by ? `${nameOf(library.set_by)} · ${library.copy_to}` : library.copy_to ?? ''}
          note={library.set_by ? `Into the ${nameOf(library.set_by)} library, wherever it keeps its tidied files.` : 'Mounted into the container with write access. Never the library’s own folder.'}
          marks="R"
          onTap={() => (sheet = { kind: 'mode', id: library.id })}
        />
      {/if}
      {#if library.set_by}
        <SettingRow
          type="readonly"
          label="Players that read it"
          value={library.player_names.join(', ') + ' · set by ' + nameOf(library.set_by)}
          note={`Copies land among ${nameOf(library.set_by)}’s tidied files, so they are written the way it is. One folder never mixes two styles.`}
          marks="R"
        />
        <SettingRow type="readonly" label="Folder and file names" value={'Set by ' + nameOf(library.set_by)} marks="R" />
        <SettingRow type="readonly" label="ID3 version for MP3" value={'Set by ' + nameOf(library.set_by)} marks="R" />
      {:else}
        {@render playerRow(library)}
        {#if row.conflict}
          <SettingRow type="choice" label="Tracks with several artists" value={row.value} note={row.note} marks="N" onTap={() => (sheet = { kind: 'several', id: library.id })} />
        {:else}
          <SettingRow type="readonly" label="Tracks with several artists" value={row.value} note={row.note} marks="N" />
        {/if}
        <SettingRow
          type="text"
          label="Folder and file names"
          value={library.template || TEMPLATE}
          note={'Gives ' + example(library.template || TEMPLATE) + ' inside ' + (library.mode === 'copy' ? library.copy_to : library.folder) + '. That folder itself is never removed.'}
          marks="N"
          onTap={() => (sheet = { kind: 'names', id: library.id })}
        />
        <SettingRow
          type="choice"
          label="ID3 version for MP3"
          value={'ID3v' + library.id3}
          note={library.id3 === '2.3' ? 'Several artists can’t be kept apart in MP3s, except for Lyrion.' : 'Some players read only ID3v2.3.'}
          marks="N"
          onTap={() => (sheet = { kind: 'id3', id: library.id })}
        />
      {/if}
      {#if library.mode === 'inplace'}
        <SettingRow
          type="choice"
          label="Watched folder"
          value={library.watch?.folder ? `${library.watch.folder} · ${library.watch.every === 60 ? 'every hour' : library.watch.every === 1 ? 'every minute' : `every ${library.watch.every} minutes`}` : 'Off'}
          note={`New albums that land there are matched, and moved into ${library.name} when applied.`}
          marks="N"
          onTap={() => (sheet = { kind: 'watch', id: library.id })}
        />
      {/if}
      <SettingRow type="readonly" label="Artwork" value="Embedded and saved as cover.jpg" marks="R" />
    </div>
  {/each}
  <button type="button" class="cq-btn cq-btn--quiet" style="align-self: flex-start;" onclick={() => (adding = true)}>Add a library</button>
  <!-- For every library: the release types an artist's page lists (decision 0055). -->
  <div class="cq-card" style="gap: 8px;">
    <SettingRow type="group" label="Artist pages" accent="var(--group-enrich)" />
    <SettingRow
      type="choice"
      label="Release types"
      value={releaseTypes.loaded ? typesLine(releaseTypes.chosen) : ''}
      note="Which of an artist’s releases its page lists from MusicBrainz. Its albums in your library always show."
      marks="N"
      onTap={() => (typesOpen = true)}
    />
  </div>
</div>

{#if open && sheet?.kind === 'several'}
  <SeveralSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'id3'}
  <Id3Sheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'mode'}
  <ModeSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'names'}
  <NamesSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'watch'}
  <WatchSheet library={open} close={() => (sheet = null)} />
{/if}
{#if adding}
  <AddLibrarySheet close={() => (adding = false)} />
{/if}
{#if typesOpen}
  <ReleaseTypesSheet close={() => (typesOpen = false)} />
{/if}
