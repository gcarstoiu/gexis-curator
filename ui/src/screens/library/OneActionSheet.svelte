<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One of an opened album's actions, in one go (decisions 0079, 0107): it finds what it
     would change for this album, writes it, and shows what it wrote, with Undo. Clean up lists
     the old tags first and removes those ticked. -->
<script>
  import { lasting } from '../../lib/lasting.js';
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { stayedOf, undoJob } from '../../lib/applying.svelte.js';
  import { current, lib, pokeJobs } from '../../lib/library.svelte.js';
  import { albums, loadAlbums } from '../../lib/albums.svelte.js';
  import { sound, loadSound, albumSound } from '../../lib/sound.svelte.js';
  import { albumLyrics, LOOKED } from '../../lib/lyrics.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { ACTIONS, COLOR, icon } from '../../lib/actions.js';
  import { runOfKey } from '../../lib/runs.svelte.js';
  import { heldBy } from '../../lib/jobs.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import HealthCame from '../shared/HealthCame.svelte';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ action: 'rename' | 'clean' | 'sound' | 'lyrics' | 'health', album: Album, close: () => void }} */
  let { action, album, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** A track as the design names it, "3 Title", from the album's files as read; else its file. @param {string} file */
  const track = (file) => {
    const t = albums.details[folder]?.files.find((f) => f.name === file)?.tags;
    return t?.title ? `${t.track ? `${t.track} ` : ''}${t.title}` : file;
  };
  // svelte-ignore state_referenced_locally
  const name = (ACTIONS.find(([id]) => id === action) ?? [action, action])[1];
  // svelte-ignore state_referenced_locally
  const { folder, title, files } = album;

  // What the sheet is at: reading the old tags, asking which to remove, at work, showing what
  // it wrote, nothing to change, or refused or failed.
  let phase = $state(/** @type {'reading' | 'asking' | 'working' | 'shown' | 'nothing' | 'failed'} */ ('working'));
  let said = $state('');
  let job = $state(/** @type {number | null} */ (null));
  /** @type {{ head: string[], rows: { a: string, b: string, c: string, cls?: string }[], more: string, lead: string }} */
  let found = $state({ head: [], rows: [], more: '', lead: '' });

  // Clean up: the album's old tags; those a player reads start unticked (decision 0065).
  let old = $state(/** @type {{ name: string, files: number, example: string, read_by?: string[], over?: boolean }[]} */ ([]));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  const clearing = $derived(old.filter((t) => !keep[t.name]));

  // Sound: about how long one album takes on one core (Finding 011, as Settings → Sound).
  const soundTakes = $derived.by(() => {
    const seconds = files * (sound.models === 'ready' ? 9.1 : 4.0);
    return lasting(seconds);
  });
  const working = $derived(
    {
      rename: `Renaming it by the library’s pattern…`,
      clean: `Removing ${count(clearing.length, 'tag')} from its ${count(files, 'file')}…`,
      sound: `Analysing ${title}… ${soundTakes}. Nothing is sent anywhere.`,
      lyrics: `Looking up its ${count(files, 'track')} on LRCLIB…`,
      health: `Playing its ${count(files, 'file')} from beginning to end, without a sound…`,
    }[action],
  );

  onMount(async () => {
    dialog?.focus();
    if (action === 'sound') loadSound();
    if (action === 'clean') {
      phase = 'reading';
      const result = await api(`/api/libraries/${current()?.id}/old-tags`, { folders: [folder] });
      const data = result.data;
      if (!isOk(result.status)) return failed(`Its old tags couldn’t be read: ${why(result).text}`);
      const used = (data.tags ?? []).filter((/** @type {{ read_by?: string[], over?: boolean }} */ t) => t.read_by?.length && !t.over).map((/** @type {{ name: string }} */ t) => t.name);
      keep = Object.fromEntries([...(data.keep ?? []), ...used].map((/** @type {string} */ n) => [n, true]));
      old = data.tags ?? [];
      phase = old.length ? 'asking' : 'nothing';
      said = 'No old tags are left in its files.';
      return;
    }
    await start();
  });

  /** @param {string} text */
  function failed(text) {
    phase = 'failed';
    said = text;
  }

  async function start() {
    const library = current()?.id;
    phase = 'working';
    /** @type {{ status: number, data: Record<string, any> }} */
    let result;
    const folders = [folder];
    if (action === 'rename') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, rename: true, now: true });
    else if (action === 'clean') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, clean: clearing.map((t) => t.name), keep: old.filter((t) => keep[t.name]).map((t) => t.name), now: true });
    else result = await api(`/api/libraries/${library}/${action}`, { folders, now: true });
    if (!isOk(result.status)) return failed(`${name} didn’t start: ${why(result).text}`);
    job = result.data.job?.id ?? null;
    await pokeJobs();
  }

  // The job's end, as the job list has it (read every 2 seconds while a job runs).
  const ended = $derived.by(() => {
    if (job === null) return null;
    const j = lib.jobs.find((x) => x.id === job);
    return j && ['finished', 'cancelled', 'failed'].includes(j.state) ? j.state : null;
  });
  const run = $derived(job === null ? null : runOfKey(`job:${job}`));
  let read = false;
  $effect(() => {
    if (ended && !read) {
      read = true;
      finished(ended);
    }
  });

  /** @param {string} state */
  async function finished(state) {
    if (state === 'cancelled') return failed('It was stopped in Jobs before it finished.');
    const { status, data } = await api(`/api/jobs/${job}/units`);
    const unit = isOk(status) ? data.units?.[0] : null;
    if (!unit) return failed('What it found couldn’t be read. Try again.');
    if (unit.state === 'failed') return failed(`It didn’t finish: ${unit.error ?? 'no reason was given'}.`);
    const result = unit.result ?? {};
    await loadAlbums();
    if (action === 'health') {
      if (result.state === 'waiting') return failed('Its files were renamed or are gone since. Try again.');
      if (result.state === 'plays') found = { lead: `${result.files === 1 ? 'Its one file plays' : `Its ${result.files} files play`} from beginning to end.`, head: [], rows: [], more: '' };
      else if (result.state === 'hurt') found = { lead: `${result.hurt} of its ${count(result.files, 'file')} ${result.hurt === 1 ? 'is' : 'are'} damaged, though ${result.hurt === 1 ? 'it plays' : 'they play'}.`, head: [], rows: [], more: '' };
      else found = { lead: `${result.wrong} of its ${count(result.files, 'file')} ${result.wrong === 1 ? 'doesn’t' : 'don’t'} play as ${result.wrong === 1 ? 'it' : 'they'} should.`, head: [], rows: [], more: '' };
      phase = 'shown';
      return;
    }
    if (result.state !== 'applied') {
      phase = ['nothing', 'no old tags', 'already named'].includes(result.state) ? 'nothing' : 'failed';
      said =
        {
          'already named': 'Its names already follow the library’s pattern: nothing to rename.',
          'no old tags': 'None of those tags is in its files any more.',
          nothing: action === 'sound' ? 'Its tags already say what the analysis found: nothing to write.' : 'Nothing to add: no track got lyrics it doesn’t have.',
          waiting: 'Its files changed while it ran. Try again.',
        }[/** @type {string} */ (result.state)] ?? (result.reason ? `It wasn’t written: ${result.reason}` : 'Nothing changes.');
      return;
    }
    await show(result);
  }

  /** What was written. @param {Record<string, any>} result */
  async function show(result) {
    const library = current()?.id ?? 0;
    if (action === 'rename') {
      const moved = result.to !== result.from;
      const unread = /** @type {string[]} */ (result.unread_lists ?? []);
      found = {
        lead: `${count(result.renamed ?? 0, 'file')} renamed by the library’s pattern${result.pieces?.length ? `, from ${result.pieces.length} disc folders into one` : ''}. No tag was touched.`,
        head: ['', 'Before', 'Now'],
        rows: [
          moved ? { a: 'Folder', b: result.from, c: result.to } : { a: 'Folder', b: result.from, c: 'the same', cls: 'is-same' },
          ...stayedOf(result.rest).map(({ at, n, why }) => ({ a: 'Stayed', b: `${count(n, 'file')} in ${at}`, c: why === 'names' ? 'the pattern has no folder for an artist' : 'beside other albums, a box set’s, or a name that can’t be read', cls: 'is-same' })),
          ...unread.map((name) => ({ a: 'List', b: name, c: 'can’t be opened, so it names the files as they were called', cls: 'is-same' })),
        ],
        more: result.lists ? `${count(result.lists, 'cue sheet or playlist', 'cue sheets and playlists')} now ${result.lists === 1 ? 'names' : 'name'} the files as they are called.` : '',
      };
    } else if (action === 'clean') {
      found = { lead: `${count(clearing.length, 'old tag')} removed from ${count(result.written ?? 0, 'file')}: ${clearing.map((t) => t.name).join(', ')}.`, head: [], rows: [], more: '' };
    } else if (action === 'sound') {
      const { sound: got, error } = await albumSound(library, folder);
      const tracks = /** @type {any[]} */ (got?.tracks ?? []);
      found = {
        lead: `Written into ${count(result.written ?? 0, 'file')}: worked out here from the music. No outside service.`,
        head: ['Track', 'Tempo and key', 'Moods'],
        rows: tracks.slice(0, 4).map((t) => (t.skipped ? { a: track(t.file), b: t.skipped === 'long' ? 'Longer than 40 minutes: not analysed' : 'Couldn’t be analysed', c: '' } : { a: track(t.file), b: `${t.bpm} BPM · ${t.key}`, c: t.moods.length ? t.moods.map((/** @type {{ name: string }} */ m) => m.name).join(', ') : got.models ? 'no mood' : 'moods need the models' })),
        more: error ? `What it found can’t be shown here. ${error}` : tracks.length > 4 ? `and ${count(tracks.length - 4, 'track')} more` : '',
      };
    } else {
      const { lyrics: got, error } = await albumLyrics(library, folder);
      const tracks = Object.entries(/** @type {Record<string, { state: string }>} */ (got?.tracks ?? {}));
      const added = tracks.filter(([, t]) => ['synced', 'plain'].includes(t.state));
      found = {
        lead: error ? 'Written.' : `Written. Looked up on LRCLIB for its ${count(tracks.length, 'track')}: ${added.length} found, ${tracks.filter(([, t]) => t.state === 'synced').length} of them synced.`,
        head: ['Track', 'Found', ''],
        rows: tracks.slice(0, 6).map(([file, t]) => ({ a: track(file), b: LOOKED[t.state] ?? t.state, c: '', cls: ['synced', 'plain'].includes(t.state) ? '' : 'is-quiet' })),
        more: error ? `What it found can’t be shown here. ${error}` : tracks.length > 6 ? `and ${count(tracks.length - 6, 'track')} more` : '',
      };
    }
    phase = 'shown';
  }

  async function undo() {
    if (job === null) return;
    const result = await undoJob(job);
    if (!isOk(result.status)) return fail([{ head: 'It wasn’t undone.', text: why(result).text }], why(result).ref);
    close();
    say(startedOf(result.data.job, title));
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal {['rename', 'sound', 'health'].includes(action) ? 'oa-wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="oa-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <div class="cq-row" style="gap: 12px; flex-wrap: nowrap; min-width: 0;">
        <span class="oa-ico" style="background: {COLOR[action]}26;">{@html icon(action)}</span>
        <h2 id="oa-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">{name} · {title}</h2>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>

    {#if phase === 'reading'}
      <p class="cq-hint" style="margin: 0;">Reading the old tags in its files…</p>
    {:else if phase === 'asking'}
      <p class="cq-sub" style="margin: 0;">Tags other programs left in its files. The tags your players read stay.</p>
      <div class="cq-stack" role="group" aria-label="Old tags" style="gap: 6px;">
        {#each old as t (t.name)}
          <label class="oa-tag">
            <input type="checkbox" checked={!keep[t.name]} onchange={() => (keep = { ...keep, [t.name]: !keep[t.name] })} />
            <span><strong>{t.name}</strong><small>{count(t.files, 'file')}{t.read_by?.length ? ` · read by ${t.read_by.join(', ')}` : ''}{t.example ? ` · ${t.example}` : ''}</small></span>
          </label>
        {/each}
      </div>
    {:else if phase === 'working'}
      <div class="oa-busy" role="status"><span class="oa-spin" aria-hidden="true"></span><span>{heldBy(lib.jobs.find((x) => x.id === job)) || working}</span></div>
    {:else if phase === 'shown'}
      <p class="cq-sub" style="margin: 0;">{found.lead}</p>
      {#if found.rows.length}<div class="oa-table {action === 'rename' ? '' : 'is-tracks'}" role="table" aria-label={name}>
        <div class="oa-row is-head" role="row">{#each found.head as h, i (i)}<span role="columnheader">{h}</span>{/each}</div>
        {#each found.rows as r, i (i)}
          <div class="oa-row {r.cls ?? ''}" role="row"><span role="cell" class="oa-a">{r.a}</span><span role="cell" class="oa-b">{r.b}</span><span role="cell" class="oa-c">{r.c}</span></div>
        {/each}
      </div>{/if}
      {#if found.more}<p class="cq-hint" style="margin: 0;">{found.more}</p>{/if}
      {#if action === 'health' && run}<HealthCame {run} library={current()?.id ?? 0} one />{/if}
    {:else}
      <p class="{phase === 'failed' ? 'cq-fielderr' : 'cq-sub'}" role={phase === 'failed' ? 'alert' : undefined} style="margin: 0;">{said}</p>
    {/if}

    {#if phase === 'asking' || phase === 'working'}
      <p class="cq-hint" style="margin: 0;">{action === 'health' ? 'You can close this: it carries on. Nothing is changed.' : ''}{#if action !== 'health'}{phase === 'asking' ? 'Written at once.' : 'You can close this: it carries on.'} The album’s Changes can undo it.{/if}</p>
    {/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      {#if phase === 'asking'}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" disabled={!clearing.length} onclick={start}>Remove them</button>
      {:else}
        {#if phase === 'shown' && action !== 'health'}<button type="button" class="cq-btn cq-btn--ghost" onclick={undo}>Undo</button>{/if}
        <button type="button" class="cq-btn cq-btn--primary" onclick={close}>Close</button>
      {/if}
    </div>
  </div>
</div>

<style>
  .oa-wide { width: min(720px, calc(100vw - 32px)); }
  .oa-ico { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 14px; }
  .oa-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .oa-tag { display: flex; gap: 10px; align-items: flex-start; padding: 8px 10px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); cursor: pointer; }
  .oa-tag input { margin-top: 3px; width: 18px; height: 18px; accent-color: var(--accent-lms); }
  .oa-tag span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .oa-tag small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .oa-busy { display: flex; gap: 12px; align-items: center; color: var(--ink-quiet); }
  .oa-spin { flex: none; width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--line-strong); border-top-color: var(--accent-lms); animation: oa-turn 0.9s linear infinite; }
  @keyframes oa-turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .oa-spin { animation: none; } }
  .oa-table { display: flex; flex-direction: column; border: 1px solid var(--line-strong); border-radius: var(--r-md); overflow: hidden; }
  .oa-row { display: grid; grid-template-columns: minmax(70px, 0.6fr) minmax(0, 1.2fr) minmax(0, 1.2fr); gap: 12px; padding: 8px 12px; font-size: 14px; border-top: 1px solid var(--line-soft, var(--line-strong)); }
  .is-tracks .oa-row { grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr) minmax(0, 1fr); }
  .oa-row.is-head { border-top: 0; font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink-quiet); }
  .oa-row span { min-width: 0; overflow-wrap: anywhere; }
  .oa-a { color: var(--ink-quiet); }
  .oa-c { color: var(--accent-lms); }
  .oa-row.is-same .oa-c, .oa-row.is-quiet .oa-b { color: var(--ink-quiet); }
  @media (max-width: 640px) {
    .oa-row, .is-tracks .oa-row { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .oa-row.is-head { display: none; }
  }
</style>
