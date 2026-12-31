<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Settings.dc.html. -->
<script>
  import SettingRow from '../lib/ds/SettingRow.svelte';
  import { onMount, untrack } from 'svelte';
  import { say, failed } from '../lib/toast.svelte.js';
  import { go } from '../lib/router.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import { session } from '../lib/session.svelte.js';
  import Libraries from './settings/Libraries.svelte';
  import { settingsView } from '../lib/library.svelte.js';
  import { cameBack } from '../lib/acoustid.svelte.js';
  import Profiles from './settings/Profiles.svelte';
  import Held from './shared/Held.svelte';
  import NotRead from './settings/NotRead.svelte';
  import KeySheet from './settings/KeySheet.svelte';
  import PasswordSheet from './settings/PasswordSheet.svelte';
  import HomeSheet from './settings/HomeSheet.svelte';
  import MirrorSheet from './settings/MirrorSheet.svelte';
  import WebPicturesSheet from './settings/WebPicturesSheet.svelte';
  import ServiceKeySheet from './settings/ServiceKeySheet.svelte';
  import ClearUndoSheet from './settings/ClearUndoSheet.svelte';
  import SoundSheet from './settings/SoundSheet.svelte';
  import Diagnostics from './settings/Diagnostics.svelte';
  import { diagView } from '../lib/diagnostics.svelte.js';
  import { sound, loadSound, holds } from '../lib/sound.svelte.js';
  import { undo, loadUndo, size } from '../lib/applying.svelte.js';
  import { TABS, WHEN, PRIORITY } from './settings/mock.js';

  // An error's Show in log opens Diagnostics at its entry (decision 0061).
  let tab = $state(diagView.ref ? 'diagnostics' : 'libraries');
  $effect(() => {
    if (diagView.ref) tab = 'diagnostics';
  });
  $effect(() => {
    if (settingsView.tab) {
      tab = settingsView.tab;
      settingsView.tab = '';
    }
  });
  let clearSheet = $state(false);
  // The tabs whose settings couldn't be read, the last time they were asked for.
  let failedTabs = $state(/** @type {string[]} */ ([]));
  /** @param {string} of @param {() => Promise<boolean>} load */
  async function read(of, load) {
    failedTabs = failedTabs.filter((t) => t !== of);
    if (!(await load())) failedTabs = [...failedTabs.filter((t) => t !== of), of];
  }
  $effect(() => {
    if (tab === 'undo') untrack(() => read('undo', loadUndo));
    if (tab === 'sound') untrack(() => read('sound', loadSound));
  });
  // While the models download, their row follows it (George's rc.6 findings).
  $effect(() => {
    if (tab !== 'sound' || sound.models !== 'downloading') return;
    const timer = setInterval(loadSound, 1000);
    return () => clearInterval(timer);
  });
  // The sound analysis (Phase 16; SoundAnalysis.dc.html, canvas version 121).
  let soundSheet = $state(/** @type {'' | 'when' | 'at' | 'priority' | 'sure' | 'models'} */ (''));
  const pick = (/** @type {string[][]} */ list, /** @type {string} */ id) => list.find(([x]) => x === id) ?? list[0];
  const whenRow = $derived(
    sound.settings.when === 'between'
      ? [`Between ${sound.settings.from} and ${sound.settings.until}`, 'Only in those hours, every day.']
      : [pick(WHEN, sound.settings.when)[1], pick(WHEN, sound.settings.when)[2]],
  );
  const modelsRow = $derived(
    sound.models === 'ready'
      ? ['Downloaded · 25.2 MB', 'Moods and styles are analysed too. CC BY-NC-ND 4.0, from essentia.upf.edu.']
      : sound.models === 'downloading'
        ? [
            sound.download ? `Downloading · ${sound.download.files} of ${sound.download.of} files` : 'Starting the download',
            sound.download
              ? `${(sound.download.bytes / 1e6).toFixed(1)} of ${(sound.download.total / 1e6).toFixed(1)} MB from essentia.upf.edu. You can leave this page; it carries on.`
              : 'From essentia.upf.edu. You can leave this page; it carries on.',
          ]
        : ['Not downloaded', 'Needed for moods and styles; tempo and key work without them.'],
  );
  let version = $state('Reading…');
  /** @type {import('../lib/acoustid.svelte.js').Shown} */
  let acoustid = $state({ set: false, end: null });
  // fanart.tv's and TheAudioDB's keys, the user's own, and each topic's sources in order
  // (Phase 15, decision 0044).
  let fanart = $state(/** @type {{ set: boolean, end: string | null }} */ ({ set: false, end: null }));
  let theaudiodb = $state(/** @type {{ set: boolean, end: string | null }} */ ({ set: false, end: null }));
  let keySheet2 = $state(/** @type {'' | 'fanart' | 'theaudiodb'} */ (''));
  let keySheet = $state(/** @type {'' | 'open'} */ (''));
  let passwordSheet = $state(false);
  let homeSheet = $state(false);
  // The MusicBrainz server: null for the public one, else the mirror's address (Phase 11).
  let mirror = $state(/** @type {string | null} */ (null));
  let mirrorSheet = $state(false);
  // The web picture search Find a picture asks (decision 0112).
  let web = $state(/** @type {{ kind: 'off' | 'searxng' | 'brave', url: string | null, key: { set: boolean, end: string | null } }} */ ({ kind: 'off', url: null, key: { set: false, end: null } }));
  let webSheet = $state(false);

  /** @param {HTMLElement} node @param {boolean} on */
  function inView(node, on) {
    const show = (/** @type {boolean} */ is) => is && node.scrollIntoView({ inline: 'nearest', block: 'nearest' });
    show(on);
    return { update: show };
  }

  /** @param {boolean} ask */
  async function askAtHome(ask) {
    if (!ask) {
      homeSheet = true;
      return;
    }
    const result = await api('/api/access/home', { ask: true });
    if (!isOk(result.status)) {
      failed(result, 'The setting wasn’t saved');
      return;
    }
    session.askAtHome = true;
    say('The password is asked at home again');
  }

  let keysRead = $state(false);
  /** Services and keys: shown once all of it is here. */
  async function loadKeys() {
    const [keys, pictures, server] = await Promise.all([api('/api/keys'), api('/api/pictures/web'), api('/api/musicbrainz')]);
    if (![keys, pictures, server].every((x) => isOk(x.status))) return false;
    acoustid = keys.data.acoustid;
    fanart = keys.data.fanart ?? fanart;
    theaudiodb = keys.data.theaudiodb ?? theaudiodb;
    web = /** @type {typeof web} */ (pictures.data);
    mirror = server.data.mirror;
    keysRead = true;
    return true;
  }
  onMount(async () => {
    api('/api/health').then(({ status, data }) => (version = isOk(status) ? data.version : 'Couldn’t be read'));
    // Back from acoustid.org: the AcoustID sheet as it was left.
    const back = cameBack();
    if (back) tab = 'keys';
    await read('keys', loadKeys);
    if (back) keySheet = 'open';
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
    </div>
    <div class="cq-seg st-tabs" role="tablist" aria-label="Settings sections">
      {#each TABS as [id, label] (id)}
        <button type="button" role="tab" aria-selected={tab === id} class={tab === id ? 'is-on' : ''} onclick={() => (tab = id)} use:inView={tab === id}>{label}</button>
      {/each}
    </div>
  </div>

  {#if tab === 'libraries'}
    <Libraries />
  {/if}

  {#if tab === 'profiles'}
    <Profiles />
  {/if}

  {#if tab === 'diagnostics'}
    <Diagnostics />
  {/if}

  {#if tab === 'sound'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Sound analysis" accent="var(--group-enrich)" />
      {#if !sound.loaded || failedTabs.includes('sound')}
        <NotRead failed={failedTabs.includes('sound')} again={() => read('sound', loadSound)} />
      {:else}
        <SettingRow type="choice" label="When it runs" value={whenRow[0]} note={whenRow[1]} marks="N" onTap={() => (soundSheet = 'when')} />
        <SettingRow
          type="choice"
          label="Albums at the same time"
          value={String(sound.settings.at)}
          note={sound.settings.at === 1 ? 'One processor core, and about 1 GB of memory.' : `${sound.settings.at} processor cores, and about ${Math.round(holds(sound.settings.at).all)} GB of memory.`}
          marks="N"
          onTap={() => (soundSheet = 'at')}
        />
        <SettingRow type="choice" label="Priority" value={pick(PRIORITY, sound.settings.priority)[1]} note={pick(PRIORITY, sound.settings.priority)[2]} marks="N" onTap={() => (soundSheet = 'priority')} />
        <SettingRow type="text" label="Mood and style models" value={modelsRow[0]} note={modelsRow[1]} marks="N" onTap={() => (soundSheet = 'models')} />
        {#if sound.models === 'downloading'}
          {@const pct = sound.download ? Math.round((100 * sound.download.bytes) / sound.download.total) : 0}
          <div class="st-bar" role="progressbar" aria-label="Models downloaded" aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100"><i style="width: {pct}%"></i></div>
        {/if}
      {/if}
    </div>
    <p class="cq-hint">How sure the analysis must be before a value is written is set in each profile, in Profiles.</p>
  {/if}
  {#if soundSheet}
    <SoundSheet what={soundSheet} close={() => (soundSheet = '')} />
  {/if}

  {#if tab === 'keys'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Services and keys" accent="var(--group-device)" />
      {#if !keysRead}
        <NotRead failed={failedTabs.includes('keys')} again={() => read('keys', loadKeys)} />
      {:else}
        <SettingRow
          type="text"
          label="AcoustID"
          value={acoustid.set ? `•••• •••• ${acoustid.end}` : 'None'}
          note={acoustid.set ? 'Connected. AcoustID needs it for fingerprint lookups from 1 January 2027.' : 'Files with wrong or missing tags can’t be identified until a key is added.'}
          marks="N"
          onTap={() => (keySheet = 'open')}
        />
        <SettingRow
          type="text"
          label="MusicBrainz server"
          value={mirror ? `Your mirror · ${mirror.replace(/^https?:\/\//, '')}` : 'The public MusicBrainz'}
          note={mirror ? 'Asked as fast as it answers. Sends as gexis-curator.' : 'No key needed. At most one request every 2 seconds; sends as gexis-curator.'}
          marks="N"
          onTap={() => (mirrorSheet = true)}
        />
        <SettingRow
          type="text"
          label="fanart.tv"
          value={fanart.set ? `•••• •••• ${fanart.end}` : 'None'}
          note={fanart.set ? 'Artist pictures, backgrounds and album covers, in each profile’s order.' : 'Add a key for fanart.tv’s pictures. Until then, the next source in a profile’s order is used.'}
          marks="N"
          onTap={() => (keySheet2 = 'fanart')}
        />
        <SettingRow
          type="text"
          label="TheAudioDB"
          value={theaudiodb.set ? `•••• •••• ${theaudiodb.end}` : 'None'}
          note={theaudiodb.set ? 'Artist pictures, backgrounds, biographies and album covers, in each profile’s order.' : 'A paid key gives TheAudioDB’s pictures, backgrounds, biographies and covers.'}
          marks="N"
          onTap={() => (keySheet2 = 'theaudiodb')}
        />
        <SettingRow
          type="text"
          label="Web picture search"
          value={web.kind === 'searxng' ? `Your SearXNG · ${(web.url ?? '').replace(/^https?:\/\//, '')}` : web.kind === 'brave' ? 'Brave Search' : 'None'}
          note={web.kind === 'off' ? 'For pictures no service has: your own SearXNG server, or Brave with a key.' : 'Asked while you look for a picture or a cover.'}
          marks="N"
          onTap={() => (webSheet = true)}
        />
        <SettingRow type="readonly" label="Cover Art Archive" value="No key needed" marks="R" />
      {/if}
    </div>
    <p class="cq-hint">Which sources are asked, in what order, and whether lyrics are looked up are set in each profile, in Profiles.</p>
  {/if}

  {#if keySheet}
    <KeySheet shown={acoustid} changed={(next) => (acoustid = next)} close={() => (keySheet = '')} />
  {/if}

  {#if passwordSheet}
    <PasswordSheet close={() => (passwordSheet = false)} />
  {/if}
  <Held of={keySheet2 || null}>
    {#snippet children(service)}
      <ServiceKeySheet
        {service}
        shown={service === 'fanart' ? fanart : theaudiodb}
        changed={(of, next) => (of === 'fanart' ? (fanart = next) : (theaudiodb = next))}
        close={() => (keySheet2 = '')}
      />
    {/snippet}
  </Held>
  {#if webSheet}
    <WebPicturesSheet current={web} changed={(next) => (web = next)} close={() => (webSheet = false)} />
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
      {#if !undo.loaded || failedTabs.includes('undo')}
        <NotRead failed={failedTabs.includes('undo')} again={() => read('undo', loadUndo)} />
      {:else}
        <SettingRow type="readonly" label="Space used" value={`${size(undo.bytes)} · ${undo.albums} ${undo.albums === 1 ? 'album' : 'albums'}`} note="What each file had around its audio, and each distinct cover once." marks="N" />
        <SettingRow type="action" label="Clear undo records" danger={true} marks="N" onTap={() => (undo.albums || undo.bytes ? (clearSheet = true) : say('Nothing to clear'))} />
      {/if}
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
        note={session.askAtHome ? 'Every device asks for it.' : 'Devices on your home network open the curator without it. Elsewhere it is still asked.'}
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

<style>
  /* One row on a phone, as Library's views: the tab open is brought into view. */
  @media (max-width: 640px) {
    .st-tabs {
      flex-wrap: nowrap;
      max-width: 100%;
      overflow-x: auto;
      /* A thin bar, and a fade at the end, say that the tabs go on past the edge. */
      scrollbar-width: thin;
      scrollbar-color: var(--line-strong) transparent;
      padding-right: 28px;
      -webkit-mask-image: linear-gradient(to right, #000 calc(100% - 36px), transparent);
      mask-image: linear-gradient(to right, #000 calc(100% - 36px), transparent);
    }
    .st-tabs button {
      flex: none;
      white-space: nowrap;
    }
  }
  .st-bar { height: 8px; border-radius: 99px; background: rgba(255, 255, 255, 0.08); overflow: hidden; margin: 0 4px 6px; }
  .st-bar > i { display: block; height: 100%; background: var(--accent-lms); border-radius: 99px; transition: width 0.4s ease; }
</style>
