<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Plugins.dc.html (canvas version 59). The built-ins come from the
     service (Phases 5 and 7); plugins in the plugins folder are real (Phase 3); the
     catalogue is read, installed from, updated and removed through the service (Phase 9,
     decision 0030). -->
<script>
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { onMount } from 'svelte';
  import Toggle from '../lib/ds/Toggle.svelte';
  import { say, failed as showFailed, why } from '../lib/toast.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import { when } from '../lib/library.svelte.js';
  import Held from './shared/Held.svelte';
  import PluginSheet from './plugins/PluginSheet.svelte';
  import { andList } from '../lib/players.svelte.js';
  import { BUILT, usedOf } from './plugins/mock.js';
  import { pluginsAt } from '../lib/router.svelte.js';
  import { onTop } from '../lib/onTop.js';

  // The built-ins' notes, as drawn; the profiles are one row with no switch (canvas version 55).
  const NOTES = /** @type {Record<string, string>} */ (Object.fromEntries(BUILT.map(([id, , , note]) => [id, note])));
  const OFF = /** @type {Record<string, string>} */ ({
    musicbrainz: 'Folders can’t be identified without it.',
    acoustid: 'Fingerprints aren’t looked up.',
    caa: 'Albums keep the covers their files have.',
  });

  /** @type {import('./plugins/types').Plugin[]} */
  let found = $state([]);
  let listed = $state(false);
  /** What the last try didn't get: the plugins, the catalogue. */
  let unread = $state({ plugins: false, catalogue: false });
  /** @type {{ folder: string, reason: string }[]} */
  let refused = $state([]);
  let catalogue = $state(/** @type {import('./plugins/types').Catalogue | null} */ (null));
  let reading = $state(false);
  let sheet = $state('');
  let tab = $state('installed');
  /** The tile whose notice is open, before a first install. */
  let asking = $state('');
  /** Plugins being installed, updated or removed. */
  let busy = $state(/** @type {string[]} */ ([]));
  /** Why the last install or update of a plugin didn't happen, by id. */
  let failed = $state(/** @type {Record<string, string>} */ ({}));

  const open = $derived(found.find((p) => p.id === sheet));
  const profiles = $derived(found.filter((p) => p.builtin && p.kinds.includes('player_profile')));
  const asked = $derived(catalogue?.plugins.find((c) => c.id === asking) ?? null);

  async function loadPlugins() {
    unread.plugins = false;
    const { status, data } = await api('/api/plugins');
    if (!isOk(status)) {
      unread.plugins = true;
      return;
    }
    found = data.plugins;
    refused = data.refused;
    listed = true;
  }

  /** Read the catalogue (again, when asked), then the plugins: a catalogue just read
      may have an update, a withdrawal or a block for them. */
  async function loadCatalogue(again = false) {
    reading = true;
    const { status, data } = await api('/api/catalogue' + (again ? '?refresh=1' : ''));
    reading = false;
    unread.catalogue = !isOk(status);
    if (!isOk(status)) return;
    catalogue = /** @type {import('./plugins/types').Catalogue} */ (data);
    await loadPlugins();
  }

  onMount(() => {
    loadPlugins();
    loadCatalogue();
  });

  /** @param {import('./plugins/types').Plugin} plugin */
  function changed(plugin) {
    found = found.map((p) => (p.id === plugin.id ? plugin : p));
  }

  /** @param {import('./plugins/types').Plugin} plugin @param {boolean} on */
  async function flip(plugin, on) {
    const result = await api(`/api/plugins/${plugin.id}/switch`, { on });
    if (!isOk(result.status)) {
      showFailed(result, `${plugin.name} wasn’t switched ${on ? 'on' : 'off'}`);
      return;
    }
    const { data } = result;
    changed(data.plugin);
    say(plugin.name + (on ? ' switched on' : ' switched off'));
  }

  /** @param {{ host: string }[]} hosts @param {string} [also] who else, when its settings say */
  function contacts(hosts, also = '') {
    const named = hosts.map((h) => h.host);
    if (also) named.push(also);
    return named.length ? `Contacts ${named.length > 1 ? named.slice(0, -1).join(', ') + ' and ' + named[named.length - 1] : named[0]}.` : 'Contacts nothing outside.';
  }
  /** @param {string[]} kinds */
  const kindsOf = (kinds) => kinds.map((k) => k.replace('_', ' ')).join(', ');

  /** @param {import('./plugins/types').Plugin} p */
  function origin(p) {
    if (p.builtin) return 'built in';
    return `${p.version} · ${p.licence} · ${p.origin === 'catalogue' ? 'from the catalogue' : 'added by hand'}`;
  }

  /** @param {import('./plugins/types').Plugin} p @returns {[string, string]} the note and its class */
  function note(p) {
    if (p.builtin) return p.enabled ? [NOTES[p.id] ?? '', ''] : [`Switched off. ${OFF[p.id] ?? ''}`, 'cq-warn'];
    if (p.blocked) return [`Blocked by the catalogue and switched off: ${p.blocked}`, 'cq-warn'];
    if (p.withdrawn) return [`Withdrawn from the catalogue: ${p.withdrawn} ${p.enabled ? 'It keeps working until you remove it.' : 'Switched off.'}`, 'cq-warn'];
    if (p.enabled && p.last && !p.last.ok) return [`The last message failed, ${when(p.last.at)}: ${p.last.error}`, 'cq-warn'];
    return p.enabled ? [contacts(p.hosts, p.contacts), ''] : ['Switched off. Check its settings, then switch it on.', 'cq-warn'];
  }

  /** Install, or update to, the catalogue's newest version. @param {string} id @param {string} name */
  async function install(id, name) {
    asking = '';
    const before = found.find((p) => p.id === id);
    busy = [...busy, id];
    const result = await api('/api/catalogue/install', { id });
    const { status, data } = result;
    busy = busy.filter((x) => x !== id);
    if (!isOk(status)) {
      const { text } = why(result);
      // An update's says which version stays, which is what "nothing was changed" means here.
      failed = { ...failed, [id]: before ? `Not updated: ${text.replace(/ Nothing was changed\.$/, '')} ${before.version} stays.` : `Not installed: ${text}` };
      return;
    }
    const { [id]: _, ...rest } = failed;
    failed = rest;
    await loadCatalogue();
    say(before ? `${name} updated to ${data.plugin.version}` : `${name} installed, switched off · fill in its settings, then switch it on`);
  }

  let removing = $state(/** @type {import('./plugins/types').Plugin | null} */ (null));
  /** @param {import('./plugins/types').Plugin} plugin */
  async function remove(plugin) {
    busy = [...busy, plugin.id];
    const result = await api(`/api/plugins/${plugin.id}/remove`, {});
    busy = busy.filter((x) => x !== plugin.id);
    if (!isOk(result.status)) {
      showFailed(result, `${plugin.name} wasn’t removed`);
      return;
    }
    const { [plugin.id]: _, ...rest } = failed;
    failed = rest;
    await loadCatalogue();
    say(plugin.name + ' removed · its settings are kept for a reinstall');
  }

  /** @param {import('./plugins/types').Listing} c */
  function press(c) {
    if (c.origin === 'hand' || (c.installed && !c.update)) {
      tab = 'installed';
      return;
    }
    // The notice comes before a first install only; an update and Try again go straight on.
    if (c.ever || c.installed || failed[c.id]) install(c.id, c.name);
    else asking = c.id;
  }

  /** @param {import('./plugins/types').Listing} c */
  function button(c) {
    if (busy.includes(c.id)) return c.installed ? 'Updating…' : 'Installing…';
    if (c.origin === 'hand') return 'Added by hand';
    if (c.update) return `Update to ${c.update}`;
    if (c.installed) return 'Installed';
    return failed[c.id] ? 'Try again' : 'Install';
  }

  const readLine = $derived(
    unread.catalogue && !reading
      ? 'Couldn’t be read.'
      : !catalogue
        ? 'Reading the catalogue…'
        : catalogue.read
          ? `Read ${when(catalogue.read)} · ${catalogue.plugins.length} ${catalogue.plugins.length === 1 ? 'plugin' : 'plugins'} listed`
          : 'No copy of the catalogue has been accepted yet.',
  );
  const banner = $derived(
    !catalogue?.error
      ? ''
      : catalogue.error.reason +
          (catalogue.read ? ` Showing the copy read on ${when(catalogue.read)}.` : ' Nothing is listed, and nothing can be installed from it.'),
  );

  // Another page may open it at the catalogue (Identify, about Discogs).
  onMount(() => {
    if (pluginsAt.tab) tab = pluginsAt.tab;
    pluginsAt.tab = '';
  });
  const tabs = [
    ['installed', 'Installed'],
    ['catalogue', 'Catalogue'],
  ];
</script>

{#snippet row(/** @type {import('./plugins/types').Plugin} */ p)}
  {@const [text, cls] = note(p)}
  <div class="cq-li" style="padding: 14px 2px;">
    <div class="cq-li__main">
      <span class="cq-li__title">{p.name}</span>
      <span class="cq-li__meta">{kindsOf(p.kinds)} · {origin(p)}</span>
      <span class="cq-hint {cls}">{text}</span>
      {#if failed[p.id]}<span class="cq-hint cq-warn" role="alert">{failed[p.id]}</span>{/if}
      {#if !p.builtin}{#each usedOf(p) as [where, how] (where)}<span class="pl-used"><strong>{where}</strong> {how}</span>{/each}{/if}
    </div>
    {#if p.settings.length}
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = p.id)}>Settings</button>
    {/if}
    {#if p.origin === 'catalogue'}
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy.includes(p.id)} onclick={() => (removing = p)}>Remove</button>
    {/if}
    {#if p.update && !p.blocked}
      <button type="button" class="cq-btn cq-btn--quiet" disabled={busy.includes(p.id)} onclick={() => install(p.id, p.name)}>
        {busy.includes(p.id) ? 'Updating…' : `Update to ${p.update}`}
      </button>
    {/if}
    <Toggle checked={p.enabled} disabled={!!p.blocked} onChange={(next) => flip(p, next)} label={'Use ' + p.name} />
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
      {#each found.filter((p) => p.builtin && !p.kinds.includes('player_profile')) as p (p.id)}{@render row(p)}{/each}
      {#if profiles.length}
        <div class="cq-li" style="padding: 14px 2px;">
          <div class="cq-li__main">
            <span class="cq-li__title">Player profiles</span>
            <span class="cq-li__meta">player profile · built in</span>
            <span class="cq-hint">{andList(profiles.map((p) => p.name))}, as checked on running players. Always on: each library picks the players that read it, in Settings.</span>
          </div>
        </div>
      {/if}
      {#if unread.plugins}
        <div class="cq-row" style="padding: 14px 2px;">
          <span class="cq-hint" role="alert">Couldn’t be read.</span>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={loadPlugins}>Try again</button>
        </div>
      {:else if !listed}<p class="cq-hint" role="status" style="margin: 0; padding: 14px 2px;">Reading the plugins…</p>{/if}
      {#each found.filter((p) => !p.builtin) as p (p.id)}{@render row(p)}{/each}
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
    <p class="cq-hint" style="margin: 0;">Plugins placed in the plugins folder by hand are listed here when this page opens, switched off until you switch them on. Only the catalogue’s plugins are installed from this page.</p>
  {/if}

  <Held of={open}>
    {#snippet children(plugin)}
      <PluginSheet {plugin} {changed} close={() => (sheet = '')} />
    {/snippet}
  </Held>

  {#if tab === 'catalogue'}
    <div class="cq-stack">
      <div class="cq-row" style="justify-content: space-between; flex-wrap: wrap; gap: 8px 16px;">
        <p class="cq-hint" style="margin: 0;">{readLine}</p>
        <button type="button" class="cq-btn cq-btn--ghost" disabled={reading} onclick={() => loadCatalogue(true)}>{reading ? 'Reading…' : unread.catalogue ? 'Try again' : 'Check again'}</button>
      </div>
      {#if banner}
        <div class="cq-banner" role="status" style="margin: 0;">
          <span class="cq-dot" aria-hidden="true"></span>
          <span>{banner}</span>
        </div>
      {/if}
      <p class="cq-hint" style="margin: 0;">Listed means checked and read by a person before it was published, not made or vouched for by the curator. A plugin runs inside the curator, with its access to your music folders.</p>
      {#if catalogue?.read && catalogue.plugins.length === 0}
        <p class="cq-hint" style="margin: 0;">Nothing is listed in the catalogue yet.</p>
      {/if}
      {#if catalogue?.plugins.length}
        <div class="cq-grid">
          {#each catalogue.plugins as c (c.id)}
            <div class="cq-tile" style="gap: 10px;">
              <span class="cq-li__title">{c.name}</span>
              <span class="cq-tile__label">{c.summary}</span>
              {#each usedOf(c) as [where, how] (where)}<span class="pl-used"><strong>{where}</strong> {how}</span>{/each}
              <span class="cq-li__meta">{kindsOf(c.kinds)} · {c.version}</span>
              <span class="cq-li__meta">{contacts(c.hosts, c.contacts).slice(0, -1)}</span>
              <span class="cq-li__meta">Licence {c.licence} · by {c.author} · <a href={c.source} target="_blank" rel="noopener noreferrer">source</a></span>
              {#if failed[c.id]}<span class="cq-hint cq-warn" role="alert">{failed[c.id]}</span>{/if}
              <button
                type="button"
                class="cq-btn {c.origin === 'hand' || (c.installed && !c.update) ? 'cq-btn--ghost' : 'cq-btn--quiet'}"
                style="align-self: flex-start;"
                disabled={busy.includes(c.id)}
                onclick={() => press(c)}>{button(c)}</button
              >
            </div>
          {/each}
        </div>
      {/if}
    </div>
  {/if}

  {#if asked}
    <button type="button" class="cq-scrim" aria-label="Close" onclick={() => (asking = '')}></button>
    <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="in-title" tabindex="-1" style="outline: none;" use:onTop={() => (asking = '')}>
      <h2 id="in-title" class="cq-h2">Install {asked.name}?</h2>
      <p class="cq-sub">{asked.name} is not part of the curator. It was checked and read before it was listed, and is installed and run at your own risk and responsibility.</p>
      <p class="cq-sub">It runs inside the curator, with the curator’s access to your music folders. It arrives switched off.</p>
      <div class="cq-stack" style="gap: 4px;">
        <span class="cq-li__meta">{contacts(asked.hosts, asked.contacts).slice(0, -1)}</span>
        <span class="cq-li__meta">Licence {asked.licence} · by {asked.author}</span>
      </div>
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => install(asked.id, asked.name)}>Install</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (asking = '')}>Cancel</button>
      </div>
    </div>
  {/if}
</div>

{#if removing}
  <ConfirmSheet
    title={`Remove ${removing.name}?`}
    lines={['It stops being used from the next job. Its settings are kept for a reinstall.']}
    confirm={`Remove ${removing.name}`}
    danger
    go={async () => { if (removing) await remove(removing); }}
    close={() => (removing = null)}
  />
{/if}

<style>
  .pl-used { font-size: 14px; color: var(--ink-body); }
</style>
