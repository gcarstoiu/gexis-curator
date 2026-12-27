<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start's last step: every choice, each with the way back to its step, then Load and
     identify or Load only, as New library ends (rc.25 findings; decision 0123). -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { keys, loadKeys, KEYED } from '../../lib/keys.svelte.js';
  import { players, loadPlayers, andList } from '../../lib/players.svelte.js';
  import { needed } from '../../lib/matching.svelte.js';
  import { SOURCE_NAMES } from '../settings/mock.js';
  import LoadChoice from '../shared/LoadChoice.svelte';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, chosen: import('../../lib/first.svelte.js').Chosen, busy: boolean, fault: string, to: (step: import('../../lib/first.svelte.js').Step) => void, back: () => void, add: (load: 'identify' | 'load') => void }} */
  let { profile, chosen, busy, fault, to, back, add } = $props();
  let server = $state('');
  onMount(async () => {
    if (!players.loaded) loadPlayers();
    loadKeys();
    const { status, data } = await api('/api/musicbrainz');
    server = !isOk(status) ? 'Couldn’t be read' : data.mirror ? `Your mirror, ${data.mirror.replace(/^https?:\/\//, '')}` : 'The public MusicBrainz';
  });

  const names = $derived(andList(players.offered.filter((p) => profile.players.includes(p.id)).map((p) => p.name)));
  const sources = $derived.by(() => {
    const [has, none] = [true, false].map((set) => KEYED.filter(([id]) => keys[id].set === set).map(([id]) => SOURCE_NAMES[id]));
    const have = has.length ? `${andList(has)} ${has.length === 1 ? 'has its key' : 'have their keys'}.` : '';
    return [have, none.length ? `${andList(none)} ${none.length === 1 ? 'has none, so it is' : 'have no key, so they are'} skipped.` : ''].filter(Boolean).join(' ');
  });
  const files = $derived(chosen.mode === 'inplace' ? 'cleaned in place' : `${chosen.mode === 'copy' ? 'copied into' : 'moved into'} ${chosen.copy_to}`);
</script>

<h1 class="cq-h1">Load your library</h1>
{#snippet line(/** @type {string} */ what, /** @type {string} */ value, /** @type {import('../../lib/first.svelte.js').Step} */ step, path = '')}
  <div class="ls-row">
    <span>{what}</span>
    <span>{#if path}<span class="cq-path">{path}</span>{' · '}{/if}{value}</span>
    <button type="button" class="cq-btn cq-btn--ghost" aria-label="Change: {what}" onclick={() => to(step)}>Change</button>
  </div>
{/snippet}
<div class="cq-box">
  {@render line('Library', files, 'library', chosen.folder)}
  {@render line('Profile', `${names ? names + ' · ' : ''}sure at ${needed(profile.threshold)}% · ${profile.sure === 'apply' ? 'written when identifying ends' : 'waits for Use'}`, 'profile')}
  {@render line('MusicBrainz', server, 'identify')}
  {@render line('AcoustID', !keys.read ? '' : keys.acoustid.set ? `Connected · •••• ${keys.acoustid.end}` : 'No key, so files with wrong or missing tags can’t be identified', 'identify')}
  {@render line('Sources', keys.read ? sources : '', 'sources')}
</div>
{#if fault}<p class="cq-fielderr" role="alert">{fault}</p>{/if}
<LoadChoice sure={profile.sure === 'apply' ? 'its profile' : ''} goes={chosen.mode === 'inplace' ? '' : chosen.mode} disabled={busy} {back} {add} />

<style>
  .ls-row { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 14px; padding: 11px 8px 11px 16px; border-bottom: 1px solid var(--line); }
  .ls-row:last-child { border-bottom: 0; }
  .ls-row > span:first-child { flex: none; width: 112px; font-size: 14px; color: var(--ink-quiet); }
  .ls-row > span:nth-child(2) { flex: 1 1 200px; min-width: 0; font-size: 15px; overflow-wrap: anywhere; }
  @media (max-width: 640px) {
    .ls-row > span:first-child { flex: 1 1 60%; }
    .ls-row > span:nth-child(2) { flex: 1 1 100%; order: 3; }
  }
</style>
