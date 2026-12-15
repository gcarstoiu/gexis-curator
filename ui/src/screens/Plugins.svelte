<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Plugins.dc.html -->
<script>
  import Toggle from '../lib/ds/Toggle.svelte';
  import { say } from '../lib/toast.svelte.js';
  import { BUILT, CATALOGUE } from './plugins/mock.js';

  const tabs = [
    ['installed', 'Installed'],
    ['catalogue', 'Catalogue']
  ];
  let tab = $state('installed');
  let installedIds = $state(['discogs']);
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
    ...BUILT.map(([id, name, kinds, note]) => ({
      id, name, kinds, origin: 'built in', note, noteCls: '', on: on[id] !== false, canRemove: false, hasUpdate: false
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
      hasUpdate: id === 'discogs' && !updated
    }))
  ]);
</script>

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
    <div class="cq-card" style="gap: 0;" data-unwired="ph-foundations">
      {#each installed as p (p.id)}
        {@const name = p.name}
        <div class="cq-li" style="padding: 14px 2px;">
          <div class="cq-li__main">
            <span class="cq-li__title">{p.name}</span>
            <span class="cq-li__meta">{p.kinds} · {p.origin}</span>
            <span class="cq-hint {p.noteCls}">{p.note}</span>
          </div>
          {#if p.canRemove}
            <button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-plugin-catalogue" onclick={() => remove(p.id, name)}>Remove</button>
          {/if}
          {#if p.hasUpdate}
            <button type="button" class="cq-btn cq-btn--quiet" data-unwired="ph-plugin-catalogue" onclick={update}>Update to 0.1.1</button>
          {/if}
          <Toggle checked={p.on} onChange={(next) => flip(p.id, name, next)} label={'Use ' + p.name} />
        </div>
      {/each}
    </div>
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
