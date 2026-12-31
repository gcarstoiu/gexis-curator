<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start: the library's profile, made with the usual choices (decision 0123; canvas page
     "First setup"). Each change is saved as it is made, by the sheets of Settings → Profiles. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { failed } from '../../lib/toast.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';
  import { players, loadPlayers, setPlayers } from '../../lib/players.svelte.js';
  import { needed } from '../../lib/matching.svelte.js';
  import { TEMPLATE, example } from '../../lib/names.js';
  import { SURE, SAME } from '../settings/mock.js';
  import ListWait from '../shared/ListWait.svelte';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, open: (sheet: 'threshold' | 'names' | 'same' | 'id3') => void }} */
  let { profile, open } = $props();
  let busy = $state(false);
  onMount(() => {
    if (!players.loaded) loadPlayers();
  });

  /** @param {string} id */
  async function flip(id) {
    const on = profile.players.includes(id);
    // At least one player reads a library.
    if (busy || (on && profile.players.length === 1)) return;
    const next = players.offered.map((p) => p.id).filter((p) => (p === id ? !on : profile.players.includes(p)));
    busy = true;
    await setPlayers(profile, next, null);
    busy = false;
  }

  /** @param {string} id */
  async function sure(id) {
    if (busy || id === profile.sure) return;
    busy = true;
    const result = await changeProfile('/api/matching' + profileQuery(profile.id), { sure: id });
    busy = false;
    if (!isOk(result.status)) failed(result, 'The choice wasn’t saved');
  }

  /** @type {['threshold' | 'names' | 'same' | 'id3', string, string, string][]} */
  const rows = $derived([
    ['threshold', 'Sure enough at', 'A lower score asks you less often, and lets more wrong releases through.', `${needed(profile.threshold)}% or more`],
    ['names', 'Folder and file names', example(profile.template || TEMPLATE), profile.template ? 'Your own pattern' : 'By artist, year and album'],
    ['same', 'Same new folder', 'When two folders are identified as one release.', (SAME.find(([id]) => id === profile.same) ?? SAME[0])[1]],
    ['id3', 'ID3 version for MP3', 'Some players read only ID3v2.3.', 'ID3v' + (profile.id3 ?? '2.4')],
  ]);
</script>

<h1 class="cq-h1">Your library’s profile</h1>
<p class="cq-sub" style="margin: 0;">
  A profile says how files are tagged and named, and when a release is sure enough. The usual choices are made for you: keep them, or change any of them here. They stay in Settings → Profiles.
</p>
<div class="fs-lab"><span class="cq-label">The players that read it</span><span class="cq-hint">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</span></div>
{#if !players.loaded}
  <ListWait line what="players" path="/api/players" failed={players.failed} again={loadPlayers} />
{:else}
  <div class="cq-checks" role="group" aria-label="Players that read it">
    {#each players.offered as p (p.id)}
      {@const on = profile.players.includes(p.id)}
      <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" onclick={() => flip(p.id)}
        ><span class="cq-check__box" aria-hidden="true"></span>{p.name}</button
      >
    {/each}
  </div>
{/if}
<div class="fs-lab"><span class="cq-label">Releases that are sure enough</span></div>
<div class="cq-stack" role="radiogroup" aria-label="Releases that are sure enough" style="gap: 10px;">
  {#each SURE as [id, title, note] (id)}
    {@const on = id === profile.sure}
    <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => sure(id)}
      ><span class="cq-radio" aria-hidden="true"></span><span class="cq-stack" style="gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
    >
  {/each}
</div>
<div class="fs-lab"><span class="cq-label">More of the profile</span></div>
<div class="cq-box">
  {#each rows as [id, title, note, value] (id)}
    <button type="button" class="fs-row" onclick={() => open(id)}
      ><span><strong>{title}</strong><small>{note}</small></span><b>{value}</b><i aria-hidden="true"></i></button
    >
  {/each}
</div>
