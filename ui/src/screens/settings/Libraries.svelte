<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Libraries tab of design/screens/Settings.dc.html (canvas version 55), on the real
     libraries: since decision 0070 (canvas page "Library profiles"), what is each library's own,
     its profile, what happens to its files and where they end up (0090), and its watched folder. How its files are
     written is its profile's, in Settings → Profiles; libraries are added in Library. -->
<script>
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { lib, loadLibraries } from '../../lib/library.svelte.js';
  import { profiles, loadProfiles } from '../../lib/profiles.svelte.js';
  import { players, loadPlayers, andList } from '../../lib/players.svelte.js';
  import WatchSheet from './WatchSheet.svelte';
  import LibraryProfileSheet from './LibraryProfileSheet.svelte';
  import ModeSheet from './ModeSheet.svelte';
  import RemoveLibrarySheet from './RemoveLibrarySheet.svelte';

  const ACCENTS = ['var(--group-audio)', 'var(--group-sources)'];

  /** @type {{ kind: 'profile' | 'mode' | 'watch' | 'remove', id: number } | null} */
  let sheet = $state(null);
  const open = $derived(sheet ? (lib.libraries.find((l) => l.id === sheet?.id) ?? null) : null);

  onMount(() => {
    if (!lib.loaded) loadLibraries();
    if (!profiles.loaded) loadProfiles();
    if (!players.loaded) loadPlayers();
  });

  /** @param {number | null} id */
  const nameOf = (id) => lib.libraries.find((l) => l.id === id)?.name ?? 'another library';
  /** What the library's profile does, in a line. @param {import('../../lib/library.svelte.js').Library} library */
  function profileNote(library) {
    const who = library.set_by ? `Written the way ${nameOf(library.set_by)} is, as its copies land there` : 'Written for ' + andList(library.player_names);
    return `${who}. Another profile works its waiting albums out again, with no new look-ups.`;
  }
</script>

{#snippet flow(/** @type {import('../../lib/library.svelte.js').Library} */ library)}
  {@const copy = library.mode === 'copy'}
  <div class="cq-setrow cq-setrow--stack">
    <span class="cq-setrow__label">Where the tidied files end up</span>
    <div class="cq-flow {copy ? '' : 'is-one'}">
      <div class="cq-flow__end">
        <span class="gx-label">{copy ? 'Originals' : 'The files'}</span>
        <span class="cq-path cq-after">{library.folder}</span>
        <span class="cq-hint">{copy ? 'Read only from now on. Never written to again.' : 'Tidied where they are, once you have checked the changes.'}</span>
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

<div class="cq-stack">
  <p class="cq-sub" style="margin: 0;">
    What is each library’s own: its profile, what happens to its files and where they end up, and its watched folder. How its files are written is set by its profile, in Profiles. Libraries are added in Library.
  </p>
  <!-- A watched folder is set on the library its albums move into (decision 0056). -->
  {#each lib.libraries.filter((l) => !l.watched_for) as library, i (library.id)}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label={library.name} accent={ACCENTS[i % ACCENTS.length]} />
      <SettingRow type="choice" label="Profile" value={library.profile?.name ?? 'None'} note={profileNote(library)} marks="N" onTap={() => (sheet = { kind: 'profile', id: library.id })} />
      <SettingRow
        type="choice"
        label="What happens to the files"
        value={library.mode === 'copy' ? 'A clean copy is built' : 'Cleaned in place'}
        note={library.mode === 'copy' ? 'The originals stay as they are. Tap to change where the copies go.' : 'Tags, covers and names are written into the files themselves. Each album can be put back.'}
        marks="R"
        onTap={() => (sheet = { kind: 'mode', id: library.id })}
      />
      {@render flow(library)}
      {#if library.mode === 'inplace'}
        <SettingRow
          type="choice"
          label="Watched folder"
          value={library.watch?.folder ? `${library.watch.folder} · ${library.watch.every === 60 ? 'every hour' : library.watch.every === 1 ? 'every minute' : `every ${library.watch.every} minutes`}` : 'Off'}
          note={`New albums that land there are matched with ${library.name}’s profile, and moved into ${library.name} when applied.`}
          marks="N"
          onTap={() => (sheet = { kind: 'watch', id: library.id })}
        />
      {/if}
      <!-- Only what the curator keeps goes, never the music (decision 0091). -->
      <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost cq-warn" onclick={() => (sheet = { kind: 'remove', id: library.id })}>Remove {library.name} from the curator…</button></div>
    </div>
  {/each}
</div>

{#if open && sheet?.kind === 'profile'}
  <LibraryProfileSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'mode'}
  <ModeSheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'remove'}
  <RemoveLibrarySheet library={open} close={() => (sheet = null)} />
{:else if open && sheet?.kind === 'watch'}
  <WatchSheet library={open} close={() => (sheet = null)} />
{/if}
