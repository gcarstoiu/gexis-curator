<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Plugins.dc.html. Plugins placed in the plugins folder are
     real (Phase 3, criterion 6); the built-in rows and the catalogue are still the
     design's, marked for the phases that build them. -->
<script>
  import { onMount } from 'svelte';
  import Toggle from '../lib/ds/Toggle.svelte';
  import { say } from '../lib/toast.svelte.js';
  import { api } from '../lib/api.js';
  import PluginSheet from './plugins/PluginSheet.svelte';
  import { andList } from '../lib/players.svelte.js';
  import { BUILT, CATALOGUE } from './plugins/mock.js';

  // MusicBrainz and AcoustID come from the service as built-in plugins (Phase 5), and so do
  // the player profiles (Phase 7), shown as one row with no switch (canvas version 55). The
  // Cover Art Archive row is still the design's.
  const BUILT_IN = { caa: 'ph-first-release' };
  const NOTES = /** @type {Record<string, string>} */ (Object.fromEntries(BUILT.map(([id, , , note]) => [id, note])));

  /** @type {import('./plugins/types').Plugin[]} */
  let found = $state([]);
  /** @type {{ folder: string, reason: string }[]} */
  let refused = $state([]);
  let sheet = $state('');
  const open = $derived(found.find((p) => p.id === sheet));
  const profiles = $derived(found.filter((p) => p.builtin && p.kinds.includes('player_profile')));

  onMount(async () => {
    const { status, data } = await api('/api/plugins');
    if (status !== 200) return;
    found = data.plugins;
    refused = data.refused;
  });

  /** @param {import('./plugins/types').Plugin} plugin */
  function changed(plugin) {
    found = found.map((p) => (p.id === plugin.id ? plugin : p));
  }

  /** @param {import('./plugins/types').Plugin} plugin @param {boolean} on */
  async function flipFound(plugin, on) {
    const { status, data } = await api(`/api/plugins/${plugin.id}/switch`, { on });
    if (status !== 200) return;
    changed(data.plugin);
    say(plugin.name + (on ? ' switched on' : ' switched off'));
  }

  /** @param {{ host: string }[]} hosts */
  const contacts = (hosts) => (hosts.length ? 'Contacts ' + hosts.map((h) => h.host).join(', ') + '.' : 'Contacts nothing outside.');

  const tabs = [
    ['installed', 'Installed'],
    ['catalogue', 'Catalogue']
  ];
  let tab = $state('installed');
  let installedIds = $state(/** @type {string[]} */ ([]));
  /** @type {Record<string, boolean>} */
  let on = $state({ musicbrainz: true, acoustid: true, caa: true, profiles: true, discogs: false });
  let updated = $state(false);

  const strip = (/** @type {string} */ s) => s.replace(' (mock)', '');

  /** @param {string} id @param {string} name @param {boolean} next */
  function flip(id, name, next) {
    on[id] = next;
    say(name + (next ? ' switched on' : ' switched off'));
  }

  /** @param {string} id @param {string} name */
  function remove(id, name) {
    installedIds = installedIds.filter((x) => x !== id);
    say(name + ' removed · its settings are kept for a reinstall');
  }

  function update() {
    updated = true;
    say('Discogs updated to 0.1.1');
  }

  /** @param {string} id @param {string} name */
  function install(id, name) {
    if (installedIds.includes(id)) {
      tab = 'installed';
      return;
    }
    installedIds = [...installedIds, id];
    on[id] = false;
    say(name + ' installed, switched off · fill in its settings, then switch it on');
  }

  const installed = $derived([
    ...BUILT.filter(([id]) => id in BUILT_IN).map(([id, name, kinds, note]) => ({
      id, name, kinds, origin: 'built in', note, noteCls: '', on: on[id] !== false, canRemove: false, hasUpdate: false,
      unwired: BUILT_IN[/** @type {keyof typeof BUILT_IN} */ (id)]
    })),
    ...CATALOGUE.filter((c) => installedIds.includes(c[0])).map(([id, name, what, kinds, , licence, , needs]) => ({
      id,
      name,
      kinds,
      origin: (id === 'discogs' ? (updated ? '0.1.1' : '0.1.0') : '0.1.0') + ' · ' + strip(licence),
      note: on[id] ? what : 'Switched off. ' + (needs || 'Check its settings, then switch it on.'),
      noteCls: on[id] ? '' : 'cq-warn',
      on: !!on[id],
      canRemove: true,
      hasUpdate: id === 'discogs' && !updated,
      unwired: 'ph-plugin-catalogue'
    }))
  ]);
</script>

{#snippet plugin(/** @type {import('./plugins/types').Plugin} */ p)}
        <div class="cq-li" style="padding: 14px 2px;">
          <div class="cq-li__main">
            <span class="cq-li__title">{p.name}</span>
            <span class="cq-li__meta">{p.kinds.map((k) => k.replace('_', ' ')).join(', ')} · {p.builtin ? 'built in' : `${p.version} · ${p.licence}`}</span>
            <span class="cq-hint {p.enabled ? '' : 'cq-warn'}">{p.builtin ? (p.enabled ? NOTES[p.id] : `Switched off. ${p.id === 'musicbrainz' ? 'Matching can’t run without it.' : 'Fingerprints aren’t looked up.'}`) : p.enabled ? contacts(p.hosts) : 'Switched off. Check its settings, then switch it on.'}</span>
          </div>
          {#if p.settings.length}
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = p.id)}>Settings</button>
          {/if}
          <Toggle checked={p.enabled} onChange={(next) => flipFound(p, next)} label={'Use ' + p.name} />
        </div>
{/snippet}

{#snippet mockRow(/** @type {(typeof installed)[number]} */ p)}
        <div class="cq-li" style="padding: 14px 2px;" data-unwired={p.unwired}>
          <div class="cq-li__main">
            <span class="cq-li__title">{p.name}</span>
            <span class="cq-li__meta">{p.kinds} · {p.origin}</span>
            <span class="cq-hint {p.noteCls}">{p.note}</span>
          </div>
          {#if p.canRemove}
            <button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-plugin-catalogue" onclick={() => remove(p.id, p.name)}>Remove</button>
          {/if}
          {#if p.hasUpdate}
            <button type="button" class="cq-btn cq-btn--quiet" data-unwired="ph-plugin-catalogue" onclick={update}>Update to 0.1.1</button>
          {/if}
          <Toggle checked={p.on} onChange={(next) => flip(p.id, p.name, next)} label={'Use ' + p.name} />
        </div>
{/snippet}

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Plugins</h1>
      <p class="cq-sub">Plugins propose changes and never write files. Every listing in the catalogue is reviewed before it is published.</p>
    </div>
    <div class="cq-seg" role="tablist" aria-label="Plugins">
      {#each tabs as [id, label] (id)}
        <button type="button" role="tab" aria-selected={tab === id} class={tab === id ? 'is-on' : ''} onclick={() => (tab = id)}>{label}</button>
      {/each}
    </div>
  </div>

  {#if tab === 'installed'}
    <div class="cq-card" style="gap: 0;">
      {#each found.filter((p) => p.builtin && !p.kinds.includes('player_profile')) as p (p.id)}{@render plugin(p)}{/each}
      {#each installed.filter((p) => !p.canRemove) as p (p.id)}{@render mockRow(p)}{/each}
      {#if profiles.length}
        <div class="cq-li" style="padding: 14px 2px;">
          <div class="cq-li__main">
            <span class="cq-li__title">Player profiles</span>
            <span class="cq-li__meta">player profile · built in</span>
            <span class="cq-hint">{andList(profiles.map((p) => p.name))}, as checked on running players. Always on: each library picks the players that read it, in Settings.</span>
          </div>
        </div>
      {/if}
      {#each installed.filter((p) => p.canRemove) as p (p.id)}{@render mockRow(p)}{/each}
      {#each found.filter((p) => !p.builtin) as p (p.id)}{@render plugin(p)}{/each}
      {#each found.filter((p) => !p.builtin) as p (p.id)}{@render plugin(p)}{/each}
      {#each refused as r (r.folder)}
        <div class="cq-li" style="padding: 14px 2px;">
          <div class="cq-li__main">
            <span class="cq-li__title">{r.folder}</span>
            <span class="cq-li__meta">Not loaded · plugins/{r.folder}</span>
            <span class="cq-hint cq-warn">{r.reason}</span>
          </div>
        </div>
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">Plugins placed in the plugins folder are listed here when this page opens, switched off until you switch them on.</p>
  {/if}

  {#if open}
    <PluginSheet plugin={open} {changed} close={() => (sheet = '')} />
  {/if}

  {#if tab === 'catalogue'}
    <div class="cq-stack">
      <div class="cq-grid">
        {#each CATALOGUE as [id, name, what, kinds, hosts, licence, container] (id)}
          {@const has = installedIds.includes(id)}
          <div class="cq-tile" style="gap: 10px;" data-unwired="ph-plugin-catalogue">
            <span class="cq-li__title">{name}</span>
            <span class="cq-tile__label">{what}</span>
            <span class="cq-li__meta">{kinds}</span>
            <span class="cq-li__meta">Contacts {hosts}</span>
            <span class="cq-li__meta">{'Licence ' + strip(licence)}</span>
            {#if container}<span class="cq-chip cq-chip--warn" style="align-self: flex-start;">runs as its own container</span>{/if}
            <button type="button" class="cq-btn {has ? 'cq-btn--ghost' : 'cq-btn--quiet'}" style="align-self: flex-start;" onclick={() => install(id, name)}>{has ? 'Installed' : 'Install'}</button>
          </div>
        {/each}
      </div>
    </div>
  {/if}
</div>
