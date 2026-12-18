<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Settings.dc.html. -->
<script>
  import SettingRow from '../lib/ds/SettingRow.svelte';
  import { onMount } from 'svelte';
  import { say, failed } from '../lib/toast.svelte.js';
  import { go } from '../lib/router.svelte.js';
  import { api } from '../lib/api.js';
  import { session } from '../lib/session.svelte.js';
  import Libraries from './settings/Libraries.svelte';
  import KeySheet from './settings/KeySheet.svelte';
  import PasswordSheet from './settings/PasswordSheet.svelte';
  import HomeSheet from './settings/HomeSheet.svelte';
  import MirrorSheet from './settings/MirrorSheet.svelte';
  import ServiceKeySheet from './settings/ServiceKeySheet.svelte';
  import SourcesSheet from './settings/SourcesSheet.svelte';
  import ClearUndoSheet from './settings/ClearUndoSheet.svelte';
  import ThresholdSheet from './settings/ThresholdSheet.svelte';
  import SureSheet from './settings/SureSheet.svelte';
  import SoundSheet from './settings/SoundSheet.svelte';
  import LyricsSheet from './settings/LyricsSheet.svelte';
  import Diagnostics from './settings/Diagnostics.svelte';
  import { diagView } from '../lib/diagnostics.svelte.js';
  import { lyrics, loadLyrics } from '../lib/lyrics.svelte.js';
  import { sound, loadSound } from '../lib/sound.svelte.js';
  import { settings as matching, loadSettings, distance, DEFAULT_THRESHOLD } from '../lib/matching.svelte.js';
  import { undo, loadUndo, size } from '../lib/applying.svelte.js';
  import { TABS, SURE, TOPICS, SOURCE_NAMES, WHEN, PRIORITY, LEVELS } from './settings/mock.js';

  // An error's Show in log opens Diagnostics at its entry (decision 0061).
  let tab = $state(diagView.ref ? 'diagnostics' : 'libraries');
  $effect(() => {
    if (diagView.ref) tab = 'diagnostics';
  });
  let clearSheet = $state(false);
  $effect(() => {
    if (tab === 'undo') loadUndo();
    if (tab === 'sound') loadSound();
  });
  // While the models download, their row follows it (George's rc.6 findings).
  $effect(() => {
    if (tab !== 'sound' || sound.models !== 'downloading') return;
    const timer = setInterval(loadSound, 1000);
    return () => clearInterval(timer);
    if (tab === 'keys') loadLyrics();
  });
  // Lyrics from LRCLIB (Phase 17; Lyrics.dc.html, canvas version 124).
  let lyricsSheet = $state(false);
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
  let version = $state('');
  /** @type {import('../lib/acoustid.svelte.js').Shown} */
  let acoustid = $state({ set: false, end: null });
  // fanart.tv's and TheAudioDB's keys, the user's own, and each topic's sources in order
  // (Phase 15, decision 0044).
  let fanart = $state(/** @type {{ set: boolean, end: string | null }} */ ({ set: false, end: null }));
  let theaudiodb = $state(/** @type {{ set: boolean, end: string | null }} */ ({ set: false, end: null }));
  let keySheet2 = $state(/** @type {'' | 'fanart' | 'theaudiodb'} */ (''));
  let order = $state(/** @type {Record<string, { id: string, on: boolean }[]>} */ ({}));
  let topicSheet = $state('');
  const keyed = $derived({ fanart: fanart.set, theaudiodb: theaudiodb.set });
  /** A topic's sources as the row says them: those on, with their key, in order. @param {string} topic */
  const line = (topic) =>
    (order[topic] ?? [])
      .filter((s) => s.on && (!(s.id in keyed) || keyed[/** @type {'fanart' | 'theaudiodb'} */ (s.id)]))
      .map((s) => SOURCE_NAMES[s.id])
      .join(', then ') || 'None';
  let keySheet = $state(/** @type {'' | 'open'} */ (''));
  let passwordSheet = $state(false);
  let homeSheet = $state(false);
  // The MusicBrainz server: null for the public one, else the mirror's address (Phase 11).
  let mirror = $state(/** @type {string | null} */ (null));
  let mirrorSheet = $state(false);
  let thresholdSheet = $state(false);
  let sureSheet = $state(false);
  const sure = $derived(SURE.find(([id]) => id === matching.sure) ?? SURE[0]);

  /** @param {boolean} ask */
  async function askAtHome(ask) {
    if (!ask) {
      homeSheet = true;
      return;
    }
    const result = await api('/api/access/home', { ask: true });
    if (result.status !== 200) {
      failed(result, 'The setting wasn’t saved');
      return;
    }
    session.askAtHome = true;
    say('The password is asked at home again');
  }

  onMount(() => {
    api('/api/health').then(({ data }) => (version = data.version ?? ''));
    api('/api/keys').then(({ status, data }) => {
      if (status === 200) {
        acoustid = data.acoustid;
        fanart = data.fanart ?? fanart;
        theaudiodb = data.theaudiodb ?? theaudiodb;
      }
    });
    api('/api/musicbrainz').then(({ status, data }) => {
      if (status === 200) mirror = data.mirror;
    });
    loadSettings();
    api('/api/sources').then(({ status, data }) => {
      if (status === 200) order = data.order;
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

  {#if tab === 'diagnostics'}
    <Diagnostics />
  {/if}

  {#if tab === 'matching'}
    <!-- Matching's settings (K-Threshold.dc.html, K-Sure.dc.html; decision 0041). -->
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Matching" accent="var(--group-display)" />
      <SettingRow
        type="number"
        label="Sure enough below distance"
        value={matching.loaded ? distance(matching.threshold) : ''}
        note={matching.threshold > DEFAULT_THRESHOLD
          ? 'Fewer albums wait for review, and more of those chosen without asking can be the wrong release.'
          : 'Albums this close are chosen without asking. A higher value asks about fewer, but chooses the wrong release more often.'}
        marks="N"
        onTap={() => (thresholdSheet = true)}
      />
      <SettingRow type="choice" label="Matches that are sure enough" value={matching.loaded ? sure[1] : ''} note={sure[3]} marks="N" onTap={() => (sureSheet = true)} />
      {#if mirror}
        <SettingRow type="readonly" label="Gap between MusicBrainz requests" value="None" note="Your mirror is asked as fast as it answers. Set in Services and keys." marks="N" />
      {:else}
        <SettingRow type="number" label="Gap between MusicBrainz requests" value="2 s" note="Never below 1 s, MusicBrainz’s limit. Leaves room for other tools on the same connection." marks="R" />
      {/if}
    </div>
  {/if}

  {#if tab === 'sound'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Sound analysis" accent="var(--group-enrich)" />
      <SettingRow type="choice" label="When it runs" value={sound.loaded ? whenRow[0] : ''} note={whenRow[1]} marks="N" onTap={() => (soundSheet = 'when')} />
      <SettingRow
        type="choice"
        label="Albums at the same time"
        value={sound.loaded ? String(sound.settings.at) : ''}
        note={sound.settings.at === 1 ? 'One processor core, and up to 2.4 GB of memory.' : `${sound.settings.at} cores, and up to ${(2.4 * sound.settings.at).toFixed(1)} GB of memory.`}
        marks="N"
        onTap={() => (soundSheet = 'at')}
      />
      <SettingRow type="choice" label="Priority" value={sound.loaded ? pick(PRIORITY, sound.settings.priority)[1] : ''} note={pick(PRIORITY, sound.settings.priority)[2]} marks="N" onTap={() => (soundSheet = 'priority')} />
      <SettingRow type="choice" label="Written when the analysis is" value={sound.loaded ? pick(LEVELS, sound.settings.sure)[1] : ''} note={pick(LEVELS, sound.settings.sure)[2]} marks="N" onTap={() => (soundSheet = 'sure')} />
      <SettingRow type="text" label="Mood and style models" value={sound.loaded ? modelsRow[0] : ''} note={modelsRow[1]} marks="N" onTap={() => (soundSheet = 'models')} />
      {#if sound.models === 'downloading'}
        {@const pct = sound.download ? Math.round((100 * sound.download.bytes) / sound.download.total) : 0}
        <div class="st-bar" role="progressbar" aria-label="Models downloaded" aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100"><i style="width: {pct}%"></i></div>
      {/if}
    </div>
  {/if}
  {#if lyricsSheet}
    <LyricsSheet close={() => (lyricsSheet = false)} />
  {/if}
  {#if soundSheet}
    <SoundSheet what={soundSheet} close={() => (soundSheet = '')} />
  {/if}

  {#if tab === 'keys'}
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Services and keys" accent="var(--group-device)" />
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
        note={fanart.set ? 'Artist pictures, backgrounds and album covers, in the order below.' : 'Add a key for fanart.tv’s pictures. Until then, the next source in Sources, in order, is used.'}
        marks="N"
        onTap={() => (keySheet2 = 'fanart')}
      />
      <SettingRow
        type="text"
        label="TheAudioDB"
        value={theaudiodb.set ? `•••• •••• ${theaudiodb.end}` : 'None'}
        note={theaudiodb.set ? 'Artist pictures, backgrounds, biographies and album covers, in the order below.' : 'A paid key gives TheAudioDB’s pictures, backgrounds, biographies and covers.'}
        marks="N"
        onTap={() => (keySheet2 = 'theaudiodb')}
      />
      <SettingRow type="readonly" label="Cover Art Archive" value="No key needed" marks="R" />
    </div>
    <div class="cq-card" style="gap: 8px;">
      <SettingRow type="group" label="Lyrics" accent="var(--group-enrich)" />
      <SettingRow
        type="choice"
        label="Lyrics from LRCLIB"
        value={lyrics.loaded ? (lyrics.on ? 'On' : 'Off') : ''}
        note={lyrics.on ? 'Lyrics are looked up when you start it from Home. LRCLIB states no licence for them.' : 'Turn on to find lyrics, synced where they exist, for tracks that have none.'}
        marks="N"
        onTap={() => (lyricsSheet = true)}
      />
      <SettingRow type="group" label="Sources, in order" accent="var(--group-enrich)" />
      {#each TOPICS as [id, label, note] (id)}
        <SettingRow type="choice" {label} value={line(id)} {note} marks="N" onTap={() => (topicSheet = id)} />
      {/each}
    </div>
  {/if}

  {#if keySheet}
    <KeySheet shown={acoustid} changed={(next) => (acoustid = next)} close={() => (keySheet = '')} />
  {/if}

  {#if passwordSheet}
    <PasswordSheet close={() => (passwordSheet = false)} />
  {/if}
  {#if thresholdSheet}
    <ThresholdSheet close={() => (thresholdSheet = false)} />
  {/if}
  {#if sureSheet}
    <SureSheet close={() => (sureSheet = false)} />
  {/if}
  {#if keySheet2}
    <ServiceKeySheet
      service={keySheet2}
      shown={keySheet2 === 'fanart' ? fanart : theaudiodb}
      changed={(next) => (keySheet2 === 'fanart' ? (fanart = next) : (theaudiodb = next))}
      close={() => (keySheet2 = '')}
    />
  {/if}
  {#if topicSheet && order[topicSheet]}
    <SourcesSheet topic={topicSheet} sources={order[topicSheet]} keys={keyed} changed={(next) => (order = next)} close={() => (topicSheet = '')} />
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

<style>
  .st-bar { height: 8px; border-radius: 99px; background: rgba(255, 255, 255, 0.08); overflow: hidden; margin: 0 4px 6px; }
  .st-bar > i { display: block; height: 100%; background: var(--accent-lms); border-radius: 99px; transition: width 0.4s ease; }
</style>
