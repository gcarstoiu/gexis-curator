<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Settings → Profiles (decision 0070; canvas page "Library profiles", Profiles.dc.html):
     each library profile, the libraries that use it, and its settings, grouped as drawn. A
     profile opens beside the list on a wide screen, in its place on a phone. -->
<script>
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail } from '../../lib/toast.svelte.js';
  import { lib, loadLibraries } from '../../lib/library.svelte.js';
  import { profiles, loadProfiles } from '../../lib/profiles.svelte.js';
  import { players, loadPlayers, setPlayers, severalRow, andList } from '../../lib/players.svelte.js';
  import { needed, DEFAULT_PERCENT } from '../../lib/matching.svelte.js';
  import { typesLine } from '../../lib/artists.svelte.js';
  import { TEMPLATE, example } from '../../lib/names.js';
  import { SURE, SAME, TOPICS, SOURCE_NAMES, LEVELS } from './mock.js';
  import ModeSheet from './ModeSheet.svelte';
  import SeveralSheet from './SeveralSheet.svelte';
  import Id3Sheet from './Id3Sheet.svelte';
  import NamesSheet from './NamesSheet.svelte';
  import ThresholdSheet from './ThresholdSheet.svelte';
  import SameFolderSheet from './SameFolderSheet.svelte';
  import SureSheet from './SureSheet.svelte';
  import SourcesSheet from './SourcesSheet.svelte';
  import LyricsSheet from './LyricsSheet.svelte';
  import SoundSheet from './SoundSheet.svelte';
  import ProfileNameSheet from './ProfileNameSheet.svelte';
  import RemoveProfileSheet from './RemoveProfileSheet.svelte';
  import ReleaseTypesSheet from '../shared/ReleaseTypesSheet.svelte';

  /** @typedef {import('../../lib/profiles.svelte.js').Profile} Profile */

  let openId = $state(/** @type {number | null} */ (null));
  // On a wide screen the first profile shows until another is picked; on a phone the list
  // shows until one is (Profiles.dc.html).
  let picked = $state(false);
  /** @type {'' | 'mode' | 'several' | 'id3' | 'names' | 'threshold' | 'same' | 'sure' | 'lyrics' | 'sound' | 'types' | 'rename' | 'copy' | 'remove' | `source:${string}`} */
  let sheet = $state('');
  let saving = $state(false);
  let keyed = $state(/** @type {Record<string, boolean>} */ ({ fanart: false, theaudiodb: false }));

  onMount(() => {
    loadProfiles();
    if (!lib.loaded) loadLibraries();
    if (!players.loaded) loadPlayers();
    api('/api/keys').then(({ status, data }) => {
      if (isOk(status)) keyed = { fanart: !!data.fanart?.set, theaudiodb: !!data.theaudiodb?.set };
    });
  });

  const shown = $derived(/** @type {Profile | null} */ (profiles.list.find((p) => p.id === openId) ?? profiles.list[0] ?? null));
  // A library that uses it, for what depends on the files' formats (tracks with several
  // artists): the first that writes its own way.
  const sample = $derived(shown ? (lib.libraries.find((l) => shown.libraries.some((u) => u.id === l.id && !u.set_by)) ?? null) : null);
  const several = $derived(sample ? severalRow(sample) : null);
  const nameOf = (/** @type {number | null} */ id) => lib.libraries.find((l) => l.id === id)?.name ?? 'another library';
  const sentFrom = $derived(shown ? shown.libraries.filter((l) => l.set_by) : []);

  /** @param {Profile} p */
  const usedBy = (p) => (p.libraries.length ? 'Used by ' + andList(p.libraries.map((l) => l.name)) : 'Used by no library');
  /** @param {Profile} p */
  const summary = (p) =>
    [p.mode === 'copy' ? 'A clean copy' : 'Cleaned in place', andList(players.offered.filter((o) => p.players.includes(o.id)).map((o) => o.name)), 'ID3v' + (p.id3 ?? '2.4')].join(' · ');
  /** A topic's sources as the row says them: those on, with their key, in order. @param {Profile} p @param {string} topic */
  const line = (p, topic) =>
    (p.sources[topic] ?? [])
      .filter((s) => s.on && (!(s.id in keyed) || keyed[s.id]))
      .map((s) => SOURCE_NAMES[s.id])
      .join(', then ') || 'None';
  const pick = (/** @type {string[][]} */ list, /** @type {string} */ id) => list.find(([x]) => x === id) ?? list[0];

  /** @param {Profile} p */
  function choose(p) {
    openId = p.id;
    picked = true;
  }

  /** @param {Profile} profile @param {string} id */
  async function flip(profile, id) {
    if (saving) return;
    const on = profile.players.includes(id);
    if (on && profile.players.length === 1) {
      fail([{ head: 'The players weren’t changed:', text: 'at least one player reads a library.' }]);
      return;
    }
    const order = players.offered.map((p) => p.id);
    const next = (on ? profile.players.filter((x) => x !== id) : [...profile.players, id]).sort((a, b) => order.indexOf(a) - order.indexOf(b));
    const favour = profile.favour && next.includes(profile.favour) ? profile.favour : null;
    saving = true;
    const reshaped = await setPlayers(profile, next, favour);
    saving = false;
    if (reshaped) say(`${reshaped === 1 ? '1 album' : reshaped + ' albums'} waiting to be written updated for the players`);
  }
</script>

<p class="pf-intro">A profile says how a library’s files are written and what is looked up for them. Each library uses one profile, and several libraries can share it. Libraries are added in Library.</p>

{#if !profiles.loaded}
  <p class="cq-hint">Loading the profiles…</p>
{:else if shown}
  <div class="pf-split {picked ? 'is-editing' : ''}">
    <div class="pf-list">
      {#each profiles.list as p (p.id)}
        <button type="button" class="pf-prof {p.id === shown.id ? 'is-on' : ''}" aria-current={p.id === shown.id ? 'true' : undefined} onclick={() => choose(p)}>
          <strong>{p.name}</strong>
          <span class="pf-prof__line">{summary(p)}</span>
          <span class="pf-prof__used">{usedBy(p)}</span>
        </button>
      {/each}
      <button type="button" class="cq-btn cq-btn--quiet" style="align-self: flex-start;" onclick={() => (sheet = 'copy')}>New profile</button>
    </div>

    <div class="pf-edit">
      <button type="button" class="cq-btn cq-btn--ghost pf-back" onclick={() => (picked = false)}>‹ Profiles</button>
      <div class="pf-edithead">
        <div class="cq-stack" style="gap: 4px; min-width: 0;">
          <h2 class="cq-h2">{shown.name}</h2>
          <p class="cq-sub" style="margin: 0;">{usedBy(shown)}. Every library that uses it changes with it; it can be removed once none does.</p>
        </div>
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = 'rename')}>Rename</button>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = 'copy')}>Make a copy</button>
          <button type="button" class="cq-btn cq-btn--ghost" disabled={shown.libraries.length > 0} onclick={() => (sheet = 'remove')}>Remove</button>
        </div>
      </div>

      <div class="cq-card" style="gap: 8px;">
        <SettingRow type="group" label="Files" accent="var(--group-audio)" />
        <SettingRow
          type="choice"
          label="What it does with the files"
          value={shown.mode === 'copy' ? 'Builds a clean copy' : 'Cleans them in place'}
          note={shown.mode === 'copy' ? 'The originals stay as they are. Where the copies go is set on each library.' : 'Tags, covers and names are written into the files themselves. Each album can be put back from Jobs.'}
          marks="R"
          onTap={() => (sheet = 'mode')}
        />

        <SettingRow type="group" label="Players and tags" accent="var(--group-sources)" />
        <div class="cq-setrow">
          <div class="cq-setrow__text">
            <span class="cq-setrow__label">Players that read it</span>
            <span class="cq-setrow__note">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</span>
          </div>
          <div class="cq-checks" role="group" aria-label="Players that read {shown.name}’s libraries">
            {#each players.offered as p (p.id)}
              {@const on = shown.players.includes(p.id)}
              <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" disabled={saving} onclick={() => flip(shown, p.id)}
                ><span class="cq-check__box" aria-hidden="true"></span>{p.name}</button
              >
            {/each}
          </div>
        </div>
        {#if several?.conflict}
          <SettingRow type="choice" label="Tracks with several artists" value={several.value} note={several.note} marks="N" onTap={() => (sheet = 'several')} />
        {:else if several}
          <SettingRow type="readonly" label="Tracks with several artists" value={several.value} note={several.note} marks="N" />
        {:else}
          <SettingRow type="readonly" label="Tracks with several artists" value="Shown once a library uses it" note="What each player shows depends on the formats in a library’s files." marks="N" />
        {/if}
        <SettingRow
          type="choice"
          label="ID3 version for MP3"
          value={'ID3v' + (shown.id3 ?? '2.4')}
          note={(shown.id3 ?? '2.4') === '2.3' ? 'Several artists can’t be kept apart in MP3s, except for Lyrion.' : 'Some players read only ID3v2.3.'}
          marks="N"
          onTap={() => (sheet = 'id3')}
        />
        {#each sentFrom as l (l.id)}
          <p class="cq-hint" style="margin: 0 4px;">{l.name}’s copies land among {nameOf(l.set_by)}’s files, so they take {nameOf(l.set_by)}’s players, names and ID3 version: one folder never mixes two styles.</p>
        {/each}

        <SettingRow type="group" label="Names" accent="var(--group-display)" />
        <SettingRow
          type="text"
          label="Folder and file names"
          value={shown.template || TEMPLATE}
          note={'Gives ' + example(shown.template || TEMPLATE) + ', inside each library’s own folder or the folder its copies go to.'}
          marks="N"
          onTap={() => (sheet = 'names')}
        />
        <SettingRow
          type="choice"
          label="Same new folder"
          value={pick(SAME, shown.same ?? 'leave')[1]}
          note={`${(shown.same ?? 'leave') === 'leave' ? 'The default. ' : ''}When two folders are identified as one release, such as a FLAC and an MP3 copy. ${pick(SAME, shown.same ?? 'leave')[2]}`}
          marks="N"
          onTap={() => (sheet = 'same')}
        />

        <SettingRow type="group" label="Identify" accent="var(--group-display)" />
        <SettingRow
          type="choice"
          label="Sure enough at"
          value={`${needed(shown.threshold)}% or more`}
          note={needed(shown.threshold) < DEFAULT_PERCENT
            ? `Lower than the default ${DEFAULT_PERCENT}%: more folders are sure, and more of those may be the wrong release.`
            : needed(shown.threshold) > DEFAULT_PERCENT
              ? `Stricter than the default ${DEFAULT_PERCENT}%: you pick the release for more folders.`
              : 'The default. A lower score asks you to pick for fewer folders, and lets more wrong releases through.'}
          marks="N"
          onTap={() => (sheet = 'threshold')}
        />
        <SettingRow type="choice" label="Releases that are sure enough" value={pick(SURE, shown.sure)[1]} note={pick(SURE, shown.sure)[3]} marks="N" onTap={() => (sheet = 'sure')} />

        <SettingRow type="group" label="Look-ups" accent="var(--group-enrich)" />
        {#each TOPICS as [id, label, note] (id)}
          <SettingRow type="choice" {label} value={line(shown, id)} {note} marks="N" onTap={() => (sheet = `source:${id}`)} />
        {/each}
        <SettingRow
          type="choice"
          label="Lyrics from LRCLIB"
          value={shown.lyrics ? 'On' : 'Off'}
          note={shown.lyrics ? 'Looked up when you start it from Home. LRCLIB states no licence for them.' : 'Turn on to find lyrics, synced where they exist, for tracks that have none.'}
          marks="N"
          onTap={() => (sheet = 'lyrics')}
        />

        <SettingRow type="group" label="Sound" accent="var(--group-audio)" />
        <SettingRow type="choice" label="Written when the analysis is" value={pick(LEVELS, shown.sound_sure)[1]} note={pick(LEVELS, shown.sound_sure)[2]} marks="N" onTap={() => (sheet = 'sound')} />

        <SettingRow type="group" label="Artist pages" accent="var(--group-enrich)" />
        <SettingRow
          type="choice"
          label="Release types"
          value={typesLine(shown.release_types)}
          note="Which of an artist’s releases its page lists from MusicBrainz. Its albums in your library always show."
          marks="N"
          onTap={() => (sheet = 'types')}
        />
      </div>
      <p class="cq-hint">
        A change works out again what waits to be written in {shown.libraries.length ? andList(shown.libraries.map((l) => l.name)) : 'the libraries that use it'}, with no new look-ups; albums already written stay as they are, and Put
        back returns each the way it was written.
      </p>
    </div>
  </div>

  {#if sheet === 'mode'}
    <ModeSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'several' && sample}
    <SeveralSheet profile={shown} library={sample} close={() => (sheet = '')} />
  {:else if sheet === 'id3'}
    <Id3Sheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'names'}
    <NamesSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'same'}
    <SameFolderSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'threshold'}
    <ThresholdSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'sure'}
    <SureSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'lyrics'}
    <LyricsSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'sound'}
    <SoundSheet what="sure" profile={shown} close={() => (sheet = '')} />
  {:else if sheet === 'types'}
    <ReleaseTypesSheet profile={shown} close={() => (sheet = '')} />
  {:else if sheet.startsWith('source:') && shown.sources[sheet.slice(7)]}
    <SourcesSheet profile={shown.id} topic={sheet.slice(7)} sources={shown.sources[sheet.slice(7)]} keys={keyed} changed={() => loadProfiles()} close={() => (sheet = '')} />
  {:else if sheet === 'rename' || sheet === 'copy'}
    <ProfileNameSheet
      profile={shown}
      making={sheet === 'copy'}
      done={(id) => {
        if (id !== null) choose(/** @type {Profile} */ ({ ...shown, id }));
      }}
      close={() => (sheet = '')}
    />
  {:else if sheet === 'remove'}
    <RemoveProfileSheet profile={shown} close={() => ((sheet = ''), (openId = null), (picked = false))} />
  {/if}
{/if}

<style>
  .pf-intro {
    margin: 0;
    color: var(--ink-muted);
    max-width: 760px;
  }
  .pf-split {
    display: grid;
    grid-template-columns: minmax(0, 340px) minmax(0, 1fr);
    gap: 24px;
    align-items: start;
  }
  .pf-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
    min-width: 0;
  }
  .pf-prof {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 6px;
    width: 100%;
    min-width: 0;
    padding: 16px 40px 16px 16px;
    border-radius: var(--r-lg);
    border: 1px solid var(--line-strong);
    background: var(--fill-card);
    color: var(--ink);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .pf-prof::after {
    content: '';
    position: absolute;
    top: 22px;
    right: 18px;
    width: 6px;
    height: 6px;
    border-left: 2px solid rgba(233, 238, 242, 0.42);
    border-bottom: 2px solid rgba(233, 238, 242, 0.42);
    transform: rotate(225deg);
  }
  .pf-prof.is-on {
    border-color: var(--accent-lms);
    box-shadow: inset 0 0 0 1px var(--accent-lms);
  }
  .pf-prof strong {
    font-size: 17px;
    overflow-wrap: anywhere;
  }
  .pf-prof__line {
    font-size: 14px;
    color: var(--ink-body);
    overflow-wrap: anywhere;
  }
  .pf-prof__used {
    font: 13px var(--font-mono);
    letter-spacing: var(--track-mono);
    color: var(--ink-quiet);
    overflow-wrap: anywhere;
  }
  .pf-edit {
    display: flex;
    flex-direction: column;
    gap: 18px;
    min-width: 0;
  }
  .pf-edithead {
    display: flex;
    flex-wrap: wrap;
    gap: 10px 16px;
    align-items: flex-end;
    justify-content: space-between;
  }
  .pf-back {
    display: none;
  }
  @media (hover: hover) {
    .pf-prof:hover {
      background: var(--fill-raised);
    }
  }
  @media (max-width: 999px) {
    .pf-split {
      grid-template-columns: minmax(0, 1fr);
    }
    .pf-split.is-editing .pf-list {
      display: none;
    }
    .pf-split:not(.is-editing) .pf-edit {
      display: none;
    }
    .pf-back {
      display: inline-flex;
      align-self: flex-start;
      padding-left: 0;
    }
  }
</style>
