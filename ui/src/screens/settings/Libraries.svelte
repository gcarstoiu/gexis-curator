<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Libraries tab of design/screens/Settings.dc.html (canvas version 55), on the real
     libraries: since decision 0070 (canvas page "Library profiles"), what is each library's own,
     its profile, what happens to its files and where they end up (0090), and its watched folder. How its files are
     written is its profile's, in Settings → Profiles; libraries are added in Library. -->
<script>
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { lib, libraries, sourcesOf, loadLibraries, newLibrary, unopened } from '../../lib/library.svelte.js';
  import { moving } from '../../lib/moving.svelte.js';
  import { profiles, loadProfiles } from '../../lib/profiles.svelte.js';
  import { players, loadPlayers, andList } from '../../lib/players.svelte.js';
  import NotRead from './NotRead.svelte';
  import Held from '../shared/Held.svelte';
  import WatchSheet from './WatchSheet.svelte';
  import LibraryProfileSheet from './LibraryProfileSheet.svelte';
  import ModeSheet from './ModeSheet.svelte';
  import RemoveLibrarySheet from './RemoveLibrarySheet.svelte';
  import LooseSheet from './LooseSheet.svelte';
  import { wayName, setLoose } from '../../lib/loose.svelte.js';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';

  /** source: the folder its music comes from that is meant. @type {{ kind: 'profile' | 'mode' | 'loose' | 'watch' | 'remove', id: number, source?: number } | null} */
  let sheet = $state(null);
  const open = $derived(sheet ? (lib.libraries.find((l) => l.id === sheet?.id) ?? null) : null);

  onMount(() => {
    if (!lib.loaded) loadLibraries();
    if (!profiles.loaded) loadProfiles();
    if (!players.loaded) loadPlayers();
  });

  /** Whether Sort out offers the other ways for a folder. @param {import('../../lib/library.svelte.js').Library} library @param {boolean} on */
  async function ask(library, on) {
    const result = await setLoose(library.id, { ask: on });
    if (!isOk(result.status)) failed(result, 'The choice wasn’t saved');
    else say(on ? 'You can choose for each folder of loose tracks' : `Loose tracks: always ${wayName(library.loose).toLocaleLowerCase()}`);
  }
  /** What the library's profile does, in a line. @param {import('../../lib/library.svelte.js').Library} library */
  const profileNote = (library) => `Written for ${andList(library.player_names)}. Another profile works its waiting albums out again, with no new look-ups.`;
  /** What is still in the folder a library's music comes from. @param {import('../../lib/moving.svelte.js').Source} s */
  function leftIn(s) {
    const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
    const parts = [
      s.ready + s.working ? `${n(s.ready + s.working)} ready to ${s.mode}` : '',
      s.identify ? `${n(s.identify)} to identify` : '',
      s.stayed ? `${n(s.stayed)} that stayed` : '',
      s.copied ? `${n(s.copied)} copied` : '',
    ].filter(Boolean);
    return `${parts.length ? parts.join(', ') : 'No album left'}.${s.mode === 'copy' ? ' Never written to.' : ''}`;
  }
</script>

{#snippet flow(/** @type {import('../../lib/library.svelte.js').Library} */ library, /** @type {import('../../lib/library.svelte.js').Library | null} */ source)}
  {@const copy = source?.mode === 'copy'}
  {@const held = moving.sources.find((s) => s.library === source?.id)}
  <div class="cq-setrow cq-setrow--stack">
    <span class="cq-setrow__label">Where the files are</span>
    <div class="cq-flow {source ? '' : 'is-one'}">
      {#if source}
        <div class="cq-flow__end">
          <span class="gx-label">{copy ? 'Originals' : 'Old folder'}</span>
          <span class="cq-path cq-after">{source.folder}</span>
          <span class="cq-hint">{held && !held.there ? 'The folder can’t be found. Check that it is still mounted, or let go of it above.' : held ? leftIn(held) : copy ? 'Never written to.' : 'What isn’t identified stays here.'}</span>
        </div>
        <span class="cq-flow__arrow" aria-hidden="true">→</span>
      {/if}
      <div class="cq-flow__end {source ? 'cq-flow__end--to' : ''}">
        <span class="gx-label">The library</span>
        <span class="cq-path cq-after">{library.folder}</span>
        <span class="cq-hint">{library.counts.albums.toLocaleString('en-GB')} {library.counts.albums === 1 ? 'album' : 'albums'}{source ? '.' : ', changed where they are when you use a release or start an action. What each file had is kept for Undo.'}</span>
      </div>
    </div>
  </div>
{/snippet}

<div class="cq-stack">
  <p class="cq-sub" style="margin: 0;">
    What is each library’s own: its profile, what happens to its files and where they end up, and its watched folder. How its files are written is set by its profile, in Profiles. Libraries are added in Library.
  </p>
  <!-- A watched folder is set on the library its albums move into (decision 0056). -->
  {#each libraries() as library (library.id)}
    {@const from = sourcesOf(library)}
    <div class="cq-card" style="gap: 8px;">
      <!-- Removing takes only what the curator keeps, never the music (decision 0091). -->
      <div class="lb-sethead">
        <h2 class="cq-h2">{library.name}</h2>
        <button type="button" class="cq-btn cq-btn--quiet cq-warn" aria-label="Remove {library.name}" onclick={() => (sheet = { kind: 'remove', id: library.id })}>Remove</button>
      </div>
      <SettingRow type="choice" label="Profile" value={library.profile?.name ?? 'None'} note={profileNote(library)} marks="N" onTap={() => (sheet = { kind: 'profile', id: library.id })} />
      {#each from.length ? from : [null] as source (source?.id ?? 0)}
        <SettingRow
          type="choice"
          label="What happens to the files{from.length > 1 ? ` in ${source?.folder}` : ''}"
          value={source?.mode === 'copy' ? 'Copied into another folder' : source ? 'Moved into another folder' : 'Cleaned in place'}
          note={source?.mode === 'copy' ? 'An album is copied once it is identified and you say so. The originals stay as they are.' : source ? 'An album moves once it is identified and you say so. Undo moves it back.' : 'Tags, covers and names are written into the files themselves. Each album can be put back.'}
          marks="R"
          onTap={() => (sheet = { kind: 'mode', id: library.id, source: source?.id })}
        />
        {@render flow(library, source)}
      {/each}
      <SettingRow type="choice" label="Loose tracks" value={wayName(library.loose)} note="What becomes of a folder that holds single tracks of many albums." marks="N" onTap={() => (sheet = { kind: 'loose', id: library.id })} />
      <SettingRow type="toggle" label="Ask for each folder of loose tracks" value={library.loose_ask} note="On, Sort out in Identify lets you choose another way for a folder. Off, every folder follows the choice above." marks="N" onChange={(on) => ask(library, on)} />
      <SettingRow
        type="choice"
        label="Watched folder"
        value={library.watch?.folder ? `${library.watch.folder} · ${library.watch.every === 60 ? 'every hour' : library.watch.every === 1 ? 'every minute' : `every ${library.watch.every} minutes`}` : 'Off'}
        note={`New albums that land there are identified with ${library.name}’s profile, and move into ${library.name} once their release is used.`}
        marks="N"
        onTap={() => (sheet = { kind: 'watch', id: library.id })}
      />
      {#if library.watch?.unopened?.length}<p class="cq-hint cq-warn" style="margin: 0; overflow-wrap: anywhere;">{unopened(library.watch.unopened)}</p>{/if}
    </div>
  {:else}
    {#if lib.loaded && !lib.failed}
      <div class="cq-empty" style="margin: 12px auto;">
        <h2 class="cq-h2" style="margin: 0;">No library yet</h2>
        <p class="cq-sub" style="margin: 0;">Add the folder that holds your music. Your profiles, keys and settings are kept.</p>
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => (newLibrary.open = true)}>New library</button>
      </div>
    {:else}
      <NotRead failed={lib.failed} again={loadLibraries} />
    {/if}
  {/each}
</div>

{#if open && sheet?.kind === 'profile'}
  <LibraryProfileSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'mode'}
  <ModeSheet library={open} source={lib.libraries.find((l) => l.id === sheet?.source) ?? null} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'loose'}
  <LooseSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'remove'}
  <RemoveLibrarySheet library={open} close={() => (sheet = null)} />
{/if}
<Held of={sheet?.kind === 'watch' ? open : null}>
  {#snippet children(library)}
    <WatchSheet {library} close={() => (sheet = null)} />
  {/snippet}
</Held>

<style>
  .lb-sethead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }
  .lb-sethead h2 {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
  }
</style>
