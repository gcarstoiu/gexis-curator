<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Settings.dc.html. -->
<script>
  import SettingRow from '../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { say } from '../lib/toast.svelte.js';
  import { go } from '../lib/router.svelte.js';
  import { api } from '../lib/api.js';
  import { session } from '../lib/session.svelte.js';
  import Libraries from './settings/Libraries.svelte';
  import KeySheet from './settings/KeySheet.svelte';
  import PasswordSheet from './settings/PasswordSheet.svelte';
  import HomeSheet from './settings/HomeSheet.svelte';
  import MirrorSheet from './settings/MirrorSheet.svelte';
  import ClearUndoSheet from './settings/ClearUndoSheet.svelte';
  import { undo, loadUndo, size } from '../lib/applying.svelte.js';
  import { TABS } from './settings/mock.js';

  let tab = $state('libraries');
  let clearSheet = $state(false);
  $effect(() => {
    if (tab === 'undo') loadUndo();
  });
  const sheet = () => say('Opens a sheet to change it · designed with the settings details');
  let version = $state('');
  /** @type {import('../lib/acoustid.svelte.js').Shown} */
  let acoustid = $state({ set: false, end: null });
  let keySheet = $state(/** @type {'' | 'open' | 'connect'} */ (''));
  let passwordSheet = $state(false);
  let homeSheet = $state(false);
  // The MusicBrainz server: null for the public one, else the mirror's address (Phase 11).
  let mirror = $state(/** @type {string | null} */ (null));
  let mirrorSheet = $state(false);

  /** @param {boolean} ask */
  async function askAtHome(ask) {
    if (!ask) {
      homeSheet = true;
      return;
    }
    const { status } = await api('/api/access/home', { ask: true });
    if (status !== 200) return;
    session.askAtHome = true;
    say('The password is asked at home again');
  }

  onMount(() => {
    api('/api/health').then(({ data }) => (version = data.version ?? ''));
    api('/api/keys').then(({ status, data }) => {
      if (status === 200) acoustid = data.acoustid;
    });
    api('/api/musicbrainz').then(({ status, data }) => {
      if (status === 200) mirror = data.mirror;
    });
  });

  async function logOut() {
    await api('/api/logout', {});
    session.state = 'login';
    go('login');
    say('Logged out');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Settings</h1>
      <p class="cq-sub">An amber dot marks a default that is not decided yet.</p>
    </div>
    <div class="cq-seg" role="tablist" aria-label="Settings sections">
      {#each TABS as [id, label] (id)}
        <button type="button" role="tab" aria-selected={tab === id} class={tab === id ? 'is-on' : ''} onclick={() => (tab = id)}>{label}</button>
      {/each}
    </div>
  </div>

  {#if tab === 'libraries'}
    <Libraries />
  {/if}

  {#if tab === 'matching'}
    <!-- The values in use (decision 0007, docs/SETTINGS.md); changing them waits for the
         settings sheets, which aren't drawn yet. -->
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Matching" accent="var(--group-display)" />
      <SettingRow type="number" label="Sure enough below distance" value="0.04" note="Decision 0007. A match within it also needs AcoustID to agree on every file it knows (Finding 004)." marks="R" />
      <SettingRow type="readonly" label="Matches that are sure enough" value="Wait in the preview" note="Chosen without asking, written only when applied (decision 0021)." marks="R" />
      {#if mirror}
        <SettingRow type="readonly" label="Gap between MusicBrainz requests" value="None" note="Your mirror is asked as fast as it answers. Set in Services and keys." marks="N" />
      {:else}
        <SettingRow type="number" label="Gap between MusicBrainz requests" value="2 s" note="Never below 1 s, MusicBrainz’s limit. Leaves room for other tools on the same connection." marks="R" />
      {/if}
    </div>
  {/if}

  {#if tab === 'keys'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Services and keys" accent="var(--group-device)" />
      <SettingRow
        type="text"
        label="AcoustID user key"
        value={acoustid.set ? `•••• •••• ${acoustid.end}` : 'None'}
        note={acoustid.set ? 'Connected. AcoustID needs it for fingerprint lookups from 1 January 2027.' : 'Files with wrong or missing tags can’t be identified until a key is added.'}
        marks="N"
        onTap={() => (keySheet = 'open')}
      />
      <SettingRow type="action" label="Connect with AcoustID instead of pasting a key" marks="N" onTap={() => (keySheet = 'connect')} />
      <SettingRow
        type="text"
        label="MusicBrainz server"
        value={mirror ? `Your mirror · ${mirror.replace(/^https?:\/\//, '')}` : 'The public MusicBrainz'}
        note={mirror ? 'Asked as fast as it answers. Sends as gexis-curator.' : 'No key needed. At most one request every 2 seconds; sends as gexis-curator.'}
        marks="N"
        onTap={() => (mirrorSheet = true)}
      />
      <SettingRow type="readonly" label="Cover Art Archive" value="No key needed" marks="R" />
    </div>
  {/if}

  {#if keySheet}
    <KeySheet shown={acoustid} connect={keySheet === 'connect'} changed={(next) => (acoustid = next)} close={() => (keySheet = '')} />
  {/if}

  {#if passwordSheet}
    <PasswordSheet close={() => (passwordSheet = false)} />
  {/if}
  {#if mirrorSheet}
    <MirrorSheet current={mirror} changed={(url) => (mirror = url)} close={() => (mirrorSheet = false)} />
  {/if}
  {#if homeSheet}
    <HomeSheet close={() => (homeSheet = false)} />
  {/if}

  {#if clearSheet}
    <ClearUndoSheet close={() => (clearSheet = false)} />
  {/if}

  {#if tab === 'undo'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Undo" accent="var(--group-handoff)" />
      <SettingRow type="readonly" label="Keep undo records" value="Until cleared" marks="R" />
      <SettingRow type="readonly" label="Space used" value={undo.loaded ? `${size(undo.bytes)} · ${undo.albums} ${undo.albums === 1 ? 'album' : 'albums'}` : '…'} note="What each file had around its audio, and each distinct cover once." marks="N" />
      <SettingRow type="action" label="Clear undo records" danger={true} marks="N" onTap={() => (undo.albums || undo.bytes ? (clearSheet = true) : say('Nothing to clear'))} />
    </div>
  {/if}

  {#if tab === 'account'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Access" accent="var(--group-system)" />
      <SettingRow type="action" label="Change the password" marks="R" onTap={() => (passwordSheet = true)} />
      <SettingRow
        type="toggle"
        label="Ask for the password at home"
        value={session.askAtHome}
        note={session.askAtHome ? 'Every device asks for it.' : 'Devices on your home network open the curator without it. Elsewhere, and through a reverse proxy, it is still asked.'}
        marks="N"
        onChange={askAtHome}
      />
      {#if session.home && !session.askAtHome}
        <SettingRow type="readonly" label="This device" value="At home: let in without the password" marks="N" />
      {:else}
        <SettingRow type="action" label="Log out" marks="R" onTap={logOut} />
      {/if}
      <SettingRow type="readonly" label="Forgotten the password" value="Remove /config/password on the server" marks="R" />
      <SettingRow type="readonly" label="Version" value={version} marks="N" />
    </div>
  {/if}
</div>
