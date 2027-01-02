<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One of Library's actions for several albums, in one go (decision 0107;
     design/screens/OneGo.dc.html): Start says for which albums, what it changes, what it asks
     and how long, and is the only go-ahead: each album is written as soon as something is
     found for it. Covers and Artist pictures say which sources they ask, and which are skipped
     for want of a key, before Start (decision 0123). While it goes on, how far it is; then what was written, what wasn't, and
     why, with Undo for all of it and Try again for what a reason stopped. -->
<script>
  import { lasting } from '../../lib/lasting.js';
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, failed, takeBack, why } from '../../lib/toast.svelte.js';
  import { current, lib, pokeJobs } from '../../lib/library.svelte.js';
  import { loadAlbums } from '../../lib/albums.svelte.js';
  import { sound, duration, loadSound } from '../../lib/sound.svelte.js';
  import { artists as artistInfo, loadArtists, putBackArtists, unpicturedOf } from '../../lib/artists.svelte.js';
  import { undoJob, size } from '../../lib/applying.svelte.js';
  import { heldBy, left as timeLeft } from '../../lib/jobs.svelte.js';
  import { runOfKey, sawRun } from '../../lib/runs.svelte.js';
  import { TEMPLATE } from '../../lib/names.js';
  import { ACTIONS, COLOR, icon } from '../../lib/actions.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { onTop } from '../../lib/onTop.js';
  import { KEYED, keys, loadKeys, skipped } from '../../lib/keys.svelte.js';
  import { profiles, loadProfiles } from '../../lib/profiles.svelte.js';
  import { SOURCE_NAMES } from '../settings/mock.js';
  import Held from '../shared/Held.svelte';
  import SourceOrder from '../shared/SourceOrder.svelte';
  import ServiceKeySheet from '../settings/ServiceKeySheet.svelte';
  import SourcesSheet from '../settings/SourcesSheet.svelte';
  import RunCame from '../shared/RunCame.svelte';
  import HealthCame from '../shared/HealthCame.svelte';
  import ListWait from '../shared/ListWait.svelte';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** show: the albums a reason is for, on Library.
   * @type {{ action: string, albums?: Album[], run?: string, close: () => void, show?: (folders: string[]) => void }} */
  let { action, albums = [], run = '', close, show = () => {} } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  /** @param {number} x @param {string} one @param {string} [many] */
  const count = (x, one, many) => `${n(x)} ${x === 1 ? one : (many ?? one + 's')}`;
  /** @param {string[]} names @param {number} [of] */
  const listed = (names, of = names.length) => (of <= 3 ? names.slice(0, 3).join(', ').replace(/, ([^,]*)$/, ' and $1') : `${names.slice(0, 2).join(', ')} and ${n(of - 2)} more`);
  // svelte-ignore state_referenced_locally
  const name = ACTIONS.find(([id]) => id === action)?.[1] ?? action;
  // svelte-ignore state_referenced_locally
  const unit = action === 'artists' ? 'artist' : 'album';

  // svelte-ignore state_referenced_locally
  let key = $state(run);
  let busy = $state(false);
  const live = $derived(key ? runOfKey(key) : null);
  const phase = $derived(!key ? 'ask' : !live || live.state === 'going' ? 'going' : 'done');
  const job = $derived(live ? lib.jobs.find((j) => j.id === live.job) : null);

  // ---- Start: for which albums, what it changes, what it asks, how long
  // svelte-ignore state_referenced_locally
  const folders = albums.map((a) => a.folder);
  // svelte-ignore state_referenced_locally
  const tracks = albums.reduce((sum, a) => sum + (a.files ?? 0), 0);
  const artistNames = $derived(action === 'artists' ? unpicturedOf(albums) : []);

  let old = $state(/** @type {{ name: string, plain?: string | null, files: number, albums: number, example: string, read_by?: string[], over?: boolean }[] | null} */ (null));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  let oldFault = $state('');
  // The health check: how much there is to play, and how long that took last time.
  let much = $state(/** @type {{ albums: number, files: number, bytes: number, seconds: number | null } | null} */ (null));
  // ---- The sources it asks, in the library's profile's order
  /** @type {Record<string, string[][]>} */
  const ASKED = {
    covers: [['cover', 'Album cover']],
    artists: [
      ['picture', 'Picture'],
      ['background', 'Background'],
      ['biography', 'Biography'],
    ],
  };
  // svelte-ignore state_referenced_locally
  const topics = ASKED[action] ?? [];
  const profile = $derived(topics.length ? (profiles.list.find((p) => p.id === current()?.profile?.id) ?? null) : null);
  const lost = $derived(profile && keys.read ? skipped(profile, topics.map(([topic]) => topic)) : { without: [], costs: '' });
  let topic = $state('');
  let service = $state(/** @type {'' | import('../../lib/keys.svelte.js').Keyed} */ (''));

  onMount(async () => {
    dialog?.focus();
    if (topics.length && !key) {
      loadProfiles();
      loadKeys();
    }
    if (action === 'sound') loadSound();
    if (action === 'artists') loadArtists();
    if (action === 'health' && !key && folders.length) {
      const { status, data } = await api(`/api/libraries/${current()?.id}/health/about`, { folders });
      if (isOk(status)) much = /** @type {any} */ (data);
    }
    if (key || action !== 'clean' || !folders.length) return;
    const result = await api(`/api/libraries/${current()?.id}/old-tags`, { folders });
    const data = result.data;
    if (!isOk(result.status)) {
      oldFault = `The old tags couldn’t be read: ${why(result).text}`;
      return;
    }
    const used = (data.tags ?? []).filter((/** @type {{ read_by?: string[], over?: boolean }} */ t) => t.read_by?.length && !t.over).map((/** @type {{ name: string }} */ t) => t.name);
    keep = Object.fromEntries([...(data.keep ?? []), ...used].map((/** @type {string} */ x) => [x, true]));
    old = data.tags;
  });
  const clearing = $derived((old ?? []).filter((t) => !keep[t.name]));

  const facts = $derived.by(() => {
    const whom = action === 'artists' ? `${count(artistNames.length, 'artist')}: ${listed(artistNames)}` : `${count(albums.length, 'album')}: ${listed(albums.map((a) => a.title))}`;
    const minutes = Math.max(1, Math.round((tracks * 1.5) / 90));
    const long = duration(tracks, sound.settings, sound.models === 'ready');
    // Before its first check, by what it read of a modelled array of disks that turn, and a little more.
    const seconds = much ? (much.seconds ?? much.bytes / 60e6) : 0;
    const playing = lasting(seconds).replace(/^./, (c) => c.toUpperCase());
    const back = 'Undo puts them all back, or one alone from its Changes.';
    /** @type {Record<string, [string, string, string, string]>} */
    const what = {
      rename: [`Folder and file names, by the library’s pattern, ${current()?.template || TEMPLATE}. Disc folders, an album in two folders and a folder holding two albums are put right. No tag is touched; an album already named so is left as it is.`, 'No outside service.', 'A moment for each album.', `Each album is renamed as it is read. ${back}`],
      covers: ['A front cover for each, embedded in its files and saved as cover.jpg in its folder, from the first source that has one for its release, or another edition of it.', '', 'A request or two for each album.', `Each album is written as soon as its cover is found. ${back}`],
      clean: ['Clears the tags ticked below, which other programs left. The tags your players read stay.', 'No outside service.', 'A moment for each album.', `Each album is written as it is read. ${back}`],
      sound: [`Each track’s tempo and key${sound.models === 'ready' ? ', moods and styles' : ''}, worked out from the sound on this server. Styles are added to the genres; a tempo or key already in a file is kept.`, 'None: it runs here. Nothing is sent anywhere.', long ? `${long[0].toUpperCase() + long.slice(1)} at your settings in Settings → Sound; slower processors take longer.` : 'The analysis is paused in Settings → Sound: it starts once you choose when it runs.', `Each album is written once it is analysed. ${back}`],
      lyrics: ['Lyrics for each track without synced lyrics, by its title, artist, album and length; synced where LRCLIB has them, as a file beside the track.', 'LRCLIB.', `About ${minutes < 60 ? count(minutes, 'minute') : count(Math.round(minutes / 60), 'hour')}: LRCLIB is asked about 90 times a minute.`, `Each album is written as soon as its lyrics are found. ${back}`],
      artists: ['A picture, a background and a biography for each artist, with its source and licence, in the artist’s own folder. For an artist without one, they are kept in the curator.', '', 'A few requests for each artist.', 'Each artist’s files are written as soon as they are found. A file that is there already is never replaced. Put back removes them.'],
      health: [
        'Nothing. Files that don’t play are listed, for you to decide.',
        'No outside service.',
        much ? `${playing} for ${count(much.files, 'file')}, ${size(much.bytes)}${much.seconds == null ? '. Every file is read whole, so it is your disks that decide' : ', as fast as the last check went'}.` : 'Every file is read whole.',
        'It goes on beside the other actions, two albums at a time and at low priority. It can be stopped at any time: what was played stays known.',
      ],
    };
    const [changes, asks, takes, then] = what[action] ?? ['', '', '', ''];
    const does = 'Plays every file from beginning to end, without a sound. It finds files that can’t be opened, stop early or are damaged inside, and FLAC files that no longer hold what was recorded, by their own checksum.';
    return [['For', whom], ...(action === 'health' ? [['Does', does]] : []), ['Changes', changes], ...(asks ? [['Asks', asks]] : []), ['Takes', takes], ['Then', then]];
  });
  const canStart = $derived(!busy && albums.length > 0 && (action !== 'clean' || clearing.length > 0));

  /** What each action asks the service, for these albums. @param {string[]} whose */
  function request(whose) {
    if (action === 'rename') return api(`/api/libraries/${current()?.id}/edit`, { folders: whose, album: {}, rename: true });
    if (action === 'covers') return api(`/api/libraries/${current()?.id}/edit`, { folders: whose, album: {}, find_cover: true });
    if (action === 'clean') return api(`/api/libraries/${current()?.id}/edit`, { folders: whose, album: {}, clean: job?.params?.clean ?? clearing.map((t) => t.name), ...(old ? { keep: old.filter((t) => keep[t.name]).map((t) => t.name) } : {}) });
    if (action === 'artists') return api(`/api/libraries/${current()?.id}/artists/look-up`, { folders: whose });
    return api(`/api/libraries/${current()?.id}/${action}`, { folders: whose });
  }
  /** @param {Promise<{ status: number, data: Record<string, any> }>} asked */
  async function begun(asked) {
    busy = true;
    const result = await asked;
    busy = false;
    if (!isOk(result.status)) return fail([{ head: `${name} didn’t start.`, text: why(result).text }], why(result).ref);
    // Artists the service couldn't read are asked for no look-up: said, with the rest going on.
    const unread = /** @type {string[]} */ (result.data.unread ?? []);
    if (unread.length) fail([{ head: `${listed(unread)} couldn’t be read.`, text: 'Nothing was looked up for them. Their files are as they were; the others are being looked up.' }]);
    if (live) sawRun(live.job);
    found = null;
    key = `job:${result.data.job?.id}`;
    await pokeJobs();
  }

  // ---- What it came to, as RunCame reads it
  /** @type {{ whys: { subjects: string[] }[] } | null} */
  let found = $state(null);
  $effect(() => {
    if (phase === 'done' && live)
      untrack(() => {
        sawRun(live.job);
        loadAlbums();
        if (action === 'artists') loadArtists();
      });
  });
  const pct = $derived(live?.total ? Math.round((100 * live.done) / live.total) : 0);
  const held = $derived(heldBy(job) || (job?.waiting === undefined ? '' : job.waiting ? `Waits until ${job.waiting}, as set in Settings → Sound.` : 'Paused in Settings → Sound.'));

  async function stop() {
    if (!live) return;
    const number = live.job;
    takeBack(`stop:${number}`);
    const result = await api(`/api/jobs/${number}/cancel`, {});
    await Promise.all([pokeJobs(), loadAlbums()]);
    // Stopped only where the service says so; the answer alone may have been lost on its way.
    const state = lib.jobs.find((j) => j.id === number)?.state;
    if (isOk(result.status) || state === 'cancelled') say(`Stopped: ${name} · ${action === 'health' ? 'what was played stays known' : 'what it had written stays, and can be undone'}`);
    else if (state === 'finished') say(`${name} had finished already`);
    else failed(result, `${name} wasn’t stopped`, `stop:${number}`);
  }
  async function undo() {
    if (!live || busy) return;
    busy = true;
    const result = action === 'artists' ? await putBackArtists(artistIds(), live.job) : await undoJob(live.job);
    busy = false;
    if (!isOk(result.status)) return fail([{ head: 'It wasn’t undone.', text: why(result).text }], why(result).ref);
    await pokeJobs();
    close();
    say(startedOf(result.data.job));
  }
  /** The artists this run wrote files for, by their number in the curator. */
  function artistIds() {
    const others = new Set((found?.whys ?? []).flatMap((w) => w.subjects));
    const asked = new Set(Object.keys(job?.params?.names ?? {}));
    return artistInfo.list.filter((a) => a.id != null && asked.has(a.mbid) && !others.has(a.mbid)).map((a) => /** @type {number} */ (a.id));
  }
  /** @param {{ subjects: string[] }} w */
  const again = (w) => begun(action === 'artists' ? api(`/api/libraries/${current()?.id}/artists/look-up`, { artists: w.subjects }) : request(w.subjects));

  const title = $derived(`${name} · ${count(live ? live.total : action === 'artists' ? artistNames.length : albums.length, unit)}`);
  const start = () => canStart && begun(request(folders));
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal rs-sheet {phase === 'done' ? 'is-wide' : topics.length && phase === 'ask' ? 'asks' : ''}" role="dialog" aria-modal="true" aria-labelledby="rs-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 14px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <div class="cq-row" style="gap: 12px; flex-wrap: nowrap; min-width: 0;">
        <span class="rs-ico" style="background: {COLOR[action]}26;">{@html icon(action)}</span>
        <h2 id="rs-title" class="cq-h2" style="margin: 0;">{title}</h2>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>

    {#if phase === 'ask'}
      {#if topics.length}
        {#if lost.without.length}
          <div class="rs-lost" role="note">
            <p><strong>{lost.without.length === 1 ? `${SOURCE_NAMES[lost.without[0]]} is skipped, as it has no key.` : 'Two of your sources are skipped, as they have no key.'}</strong> {lost.costs} Not using {lost.without.length === 1 ? 'it' : 'one'}? Switch it off with Change.</p>
            <div class="cq-row">
              {#each KEYED.filter(([id]) => lost.without.includes(id)) as [id, price] (id)}
                <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (service = id)}>Add {SOURCE_NAMES[id]}’s key · {price}</button>
              {/each}
            </div>
          </div>
        {/if}
        <div class="cq-stack" style="gap: 8px;">
          <div class="cq-stack" style="gap: 2px;"><strong>Asked in this order</strong><span class="cq-hint">{action === 'artists' ? 'After MusicBrainz, which knows who each artist is. ' : ''}The first source that has something is used.</span></div>
          {#if profile && keys.read}
            <SourceOrder {profile} {topics} change={(which) => (topic = which)} />
          {:else}
            <ListWait line what="sources" failed={profiles.failed || keys.failed} again={() => (loadProfiles(), loadKeys())} />
          {/if}
        </div>
      {/if}
      <dl class="rs-facts">
        {#each facts as [k, v] (k)}<dt>{k}</dt><dd>{v}</dd>{/each}
      </dl>
      {#if action === 'rename'}
        {@const first = albums.filter((a) => a.rename && a.to).slice(0, 4)}
        {#if first.length}
          <div class="cq-stack" role="group" aria-label="What the first folders become" style="gap: 6px;">
            <strong>{albums.length > first.length ? `The first ${first.length} of ${n(albums.length)}` : 'What they become'}</strong>
            {#each first as a (a.folder)}<span class="rs-became"><span class="cq-path">{a.folder}</span><span aria-hidden="true">→</span><span class="cq-path">{a.to}</span></span>{/each}
          </div>
        {/if}
      {/if}
      {#if action === 'clean'}
        {#if oldFault}<p class="cq-fielderr" role="alert" style="margin: 0;">{oldFault}</p>
        {:else if !old}<p class="cq-hint">Reading the old tags in these albums…</p>
        {:else if !old.length}<p class="cq-hint">None of these albums has old tags to clear.</p>
        {:else}
          <div class="cq-stack" role="group" aria-label="Old tags" style="gap: 6px;">
            {#each old as t (t.name)}
              <label class="rs-tag">
                <input type="checkbox" checked={!keep[t.name]} onchange={() => (keep = { ...keep, [t.name]: !keep[t.name] })} />
                <span><strong>{t.plain ?? t.name}</strong><small>{t.plain ? `${t.name} · ` : ''}{count(t.files, 'file')} in {count(t.albums, 'album')}{t.read_by?.length ? ` · read by ${t.read_by.join(', ')}` : ''}{t.example ? ` · ${t.example}` : ''}</small></span>
              </label>
            {/each}
          </div>
        {/if}
      {/if}
      <div class="cq-actions" style="justify-content: flex-end;">
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" disabled={!canStart} onclick={start}>{action === 'clean' && clearing.length ? `Start · clear ${count(clearing.length, 'tag')}` : `Start · ${count(action === 'artists' ? artistNames.length : albums.length, unit)}`}</button>
      </div>
    {:else}
      {#if phase === 'going'}
        <div class="rs-busy" role="status">
          <strong>{live?.paused ? 'Paused · ' : ''}{live ? `${n(live.done)} of ${count(live.total, unit)}` : 'Starting…'}{job?.seconds_left != null && live && live.done < live.total && !held ? ` · ${timeLeft(job.seconds_left)}` : ''}</strong>
          <div class="rs-bar"><i style="width: {pct}%;"></i></div>
          {#if held}<span class="cq-hint">{held}</span>{/if}
        </div>
      {:else if job?.state === 'cancelled'}
        <p class="cq-sub" style="margin: 0;">Stopped after {n(live?.done ?? 0)} of {count(live?.total ?? 0, unit)}. {action === 'health' ? 'What was played stays known.' : 'What it had written stays.'}</p>
      {/if}
      {#if live && action === 'health'}<HealthCame run={live} library={current()?.id ?? 0} show={(folders) => (close(), show(folders))} />
      {:else if live}<RunCame run={live} {busy} {again} show={(w) => (close(), show(w.subjects))} came={(all) => (found = all)} />{/if}
      {#if phase === 'going'}
        <p class="cq-hint" style="margin: 0;">You can close this: it carries on. {action === 'health' ? 'What doesn’t play is listed as it is found.' : 'What is written shows in Library at once.'}</p>
        <div class="cq-actions" style="justify-content: flex-end;">
          <button type="button" class="cq-btn cq-btn--ghost" disabled={!live} onclick={stop}>Stop</button>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={close}>Close</button>
        </div>
      {:else}
        <div class="cq-actions" style="justify-content: flex-end;">
          {#if live?.written && action !== 'health'}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={undo}>{action === 'artists' ? 'Put back' : 'Undo'} {live.written === 1 ? 'it' : `all ${n(live.written)}`}</button>{/if}
          <button type="button" class="cq-btn cq-btn--primary" onclick={close}>Close</button>
        </div>
      {/if}
    {/if}
  </div>
</div>

<!-- Over the sheet, which stays as it is beneath. -->
{#if topic && profile}
  <SourcesSheet
    profile={profile.id}
    {topic}
    sources={profile.sources[topic]}
    keys={keys.read ? { fanart: keys.fanart.set, theaudiodb: keys.theaudiodb.set } : {}}
    changed={() => loadProfiles()}
    close={() => (topic = '')}
  />
{/if}
<Held of={service || null}>
  {#snippet children(of)}
    <ServiceKeySheet service={of} shown={keys[of]} changed={(which, now) => (keys[which] = now)} close={() => (service = '')} />
  {/snippet}
</Held>

<style>
  .rs-became { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 8px; align-items: baseline; font-size: 14px; }
  @media (max-width: 640px) {
    .rs-became { grid-template-columns: minmax(0, 1fr); gap: 2px; padding-bottom: 6px; }
    .rs-became > span[aria-hidden] { color: var(--ink-quiet); }
  }
  .rs-sheet.asks { width: min(680px, calc(100vw - 32px)); }
  .rs-lost { display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.5); background: rgba(224, 167, 88, 0.09); }
  .rs-lost p { margin: 0; font-size: 15px; color: var(--ink-body); }
  .rs-lost strong { color: var(--ink); }
  .rs-sheet.is-wide { width: min(780px, calc(100vw - 32px)); }
  .rs-ico { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 14px; }
  .rs-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .rs-facts { margin: 0; display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 8px 14px; font-size: 15px; }
  .rs-facts dt { color: var(--ink-quiet); }
  .rs-facts dd { margin: 0; overflow-wrap: anywhere; }
  .rs-tag { display: flex; gap: 10px; align-items: flex-start; padding: 8px 10px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); cursor: pointer; }
  .rs-tag input { margin-top: 3px; width: 18px; height: 18px; accent-color: var(--accent-lms); }
  .rs-tag span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .rs-tag small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rs-busy { display: flex; flex-direction: column; gap: 8px; padding: 8px 0; }
  .rs-busy strong { font-size: 16px; }
  .rs-bar { height: 6px; border-radius: 3px; background: var(--fill-raised); overflow: hidden; }
  .rs-bar i { display: block; height: 100%; border-radius: 3px; background: var(--accent-lms); }
  @media (max-width: 640px) {
    .rs-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .rs-facts dd { margin-bottom: 8px; }
  }
</style>
