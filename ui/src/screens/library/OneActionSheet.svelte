<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One of an opened album's actions (decision 0079; design/screens/IdentLibAC.dc.html, canvas
     version 212): it works out what it would change for this album, shows it, and writes it
     when the user says, without the preview; Jobs can put it back. Clean up lists the old tags
     first and removes those ticked. -->
<script>
  import { onMount, onDestroy } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { current, lib, pokeJobs } from '../../lib/library.svelte.js';
  import { albums, loadAlbums } from '../../lib/albums.svelte.js';
  import { sound, loadSound, albumSound } from '../../lib/sound.svelte.js';
  import { albumLyrics, LOOKED } from '../../lib/lyrics.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { ACTIONS, COLOR, icon } from '../../lib/actions.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ action: 'rename' | 'clean' | 'sound' | 'lyrics', album: Album, close: () => void }} */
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

  // What the sheet is at: reading the old tags, asking which to remove, working it out,
  // showing what it found, nothing to change, refused or failed, or writing.
  let phase = $state(/** @type {'reading' | 'asking' | 'working' | 'shown' | 'nothing' | 'failed' | 'writing'} */ ('working'));
  let said = $state('');
  let job = $state(/** @type {number | null} */ (null));
  let proposal = $state(/** @type {number | null} */ (null));
  // Rename: files that fit no track of the album, which stay where they are (0072).
  let left = $state(0);
  /** @type {{ head: string[], rows: { a: string, b: string, c: string, cls?: string }[], more: string, lead: string }} */
  let found = $state({ head: [], rows: [], more: '', lead: '' });

  // Clean up: the album's old tags; those a player reads start unticked (decision 0065).
  let old = $state(/** @type {{ name: string, files: number, example: string, read_by?: string[], over?: boolean }[]} */ ([]));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  const clearing = $derived(old.filter((t) => !keep[t.name]));

  // Sound: about how long one album takes on one core (Finding 011, as Settings → Sound).
  const soundTakes = $derived.by(() => {
    const seconds = files * (sound.models === 'ready' ? 9.1 : 4.0);
    return seconds < 60 ? 'less than a minute' : `about ${count(Math.round(seconds / 60), 'minute')}`;
  });
  const working = $derived(
    {
      rename: `Working out its new names, by the library’s pattern…`,
      clean: `Working out what removing ${count(clearing.length, 'tag')} changes…`,
      sound: `Analysing ${title}… ${soundTakes}. Nothing is sent anywhere.`,
      lyrics: `Looking up its ${count(files, 'track')} on LRCLIB…`,
    }[action],
  );

  onMount(async () => {
    dialog?.focus();
    if (action === 'sound') loadSound();
    if (action === 'clean') {
      phase = 'reading';
      const { status, data } = await api(`/api/libraries/${current()?.id}/old-tags`, { folders: [folder] });
      if (!isOk(status)) return failed('Its old tags couldn’t be read. Try again.');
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
    if (action === 'rename') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, rename: true });
    else if (action === 'clean') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, clean: clearing.map((t) => t.name), keep: old.filter((t) => keep[t.name]).map((t) => t.name) });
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
    if (!['edited', 'proposed'].includes(result.state)) {
      phase = 'nothing';
      said =
        {
          'already named': 'Its names already follow the library’s pattern: nothing to rename.',
          'no old tags': 'None of those tags is in its files any more.',
          nothing: action === 'sound' ? 'Its tags already say what the analysis found: nothing to write.' : 'Nothing to add: no track got lyrics it doesn’t have.',
          waiting: 'Its files changed while it ran. Try again.',
        }[/** @type {string} */ (result.state)] ?? (result.reason || 'Nothing changes.');
      await loadAlbums();
      return;
    }
    left = Number(result.left ?? 0);
    await loadAlbums();
    proposal = albums.list.find((a) => a.folder === folder)?.proposal ?? null;
    if (proposal === null) return failed('What it found couldn’t be read. Try again.');
    // Clean up showed its tags before: what was asked is written at once.
    if (action === 'clean') return write();
    await show();
  }

  /** What was found, as the design draws each action's table. */
  async function show() {
    const library = current()?.id ?? 0;
    if (action === 'rename') {
      const { status, data } = await api(`/api/proposals/${proposal}`);
      if (!isOk(status)) return failed('What it found couldn’t be read. Try again.');
      const changes = /** @type {{ file: string, folder?: string, path: { from: string, to: string } | null }[]} */ (data.proposal?.chosen?.changes ?? []);
      /** @param {string} p */
      const dir = (p) => p.split('/').slice(0, -1).join('/');
      const moved = changes.filter((c) => c.path);
      // Files whose own names change, the tracks from other folders first (decision 0078).
      const named = moved.filter((c) => c.folder || c.file.split('/').pop() !== c.path?.to.split('/').pop()).sort((x, y) => Number(!!y.folder) - Number(!!x.folder));
      const discs = [...new Set(changes.filter((c) => !c.folder && c.file.includes('/')).map((c) => `${folder}/${dir(c.file)}`))];
      const strays = changes.filter((c) => c.folder);
      const before = [...new Set([...(discs.length ? discs : [folder]), ...strays.map((c) => c.folder ?? '')])];
      const afterAll = [...new Set(moved.map((c) => dir(c.path?.to ?? '')))];
      const after = afterAll.length ? afterAll : [folder];
      const stay = left === 1 ? ' One file fits no track of it and stays where it is.' : left > 1 ? ` ${left} files fit no track of it and stay where they are.` : '';
      found = {
        lead:
          (after.length > 1
            ? `Its folder holds ${after.length} albums. Rename puts each in its own folder, named by the library’s pattern. No tag is touched.`
            : strays.length
              ? `${strays.length === 1 ? 'One of its tracks is' : `${strays.length} of its tracks are`} in another album’s folder. Rename brings ${strays.length === 1 ? 'it' : 'them'} to its folder and names its files by the library’s pattern. No tag is touched.`
              : discs.length > 1
                ? `Its ${count(files, 'file')} are in ${count(discs.length, 'folder')}. Rename puts them in one folder and names them by the library’s pattern. No tag is touched.`
                : named.length
                  ? 'Folder and file names, by the library’s pattern. No tag is touched.'
                  : 'Its folder’s name, by the library’s pattern. Its files keep their names, and no tag is touched.') + stay,
        head: ['', 'Now', 'After'],
        rows: [
          ...Array.from({ length: Math.max(before.length, after.length) }, (_, i) => ({
            a: i ? '' : before.length > 1 || after.length > 1 ? 'Folders' : 'Folder',
            b: before[i] ?? '',
            c: after[i] ?? (after.length === 1 ? '↳ the same folder' : ''),
            cls: i && after.length === 1 ? 'is-same' : '',
          })),
          ...named.slice(0, 3).map((c, i) => ({ a: i ? '' : 'Files', b: c.folder ? `${c.folder}/${c.file}` : c.file, c: c.path?.to.split('/').pop() ?? '' })),
        ],
        more: named.length > 3 ? `and ${count(named.length - 3, 'file')} more, named the same way` : '',
      };
    } else if (action === 'sound') {
      const got = await albumSound(library, folder);
      const tracks = /** @type {any[]} */ (got?.tracks ?? []);
      found = {
        lead: `Worked out here from the music of its ${count(files, 'file')}. No outside service.`,
        head: ['Track', 'Tempo and key', 'Moods'],
        rows: tracks.slice(0, 4).map((t) => (t.skipped ? { a: track(t.file), b: t.skipped === 'long' ? 'Longer than 40 minutes: not analysed' : 'Couldn’t be analysed', c: '' } : { a: track(t.file), b: `${t.bpm} BPM · ${t.key}`, c: t.moods.length ? t.moods.map((/** @type {{ name: string }} */ m) => m.name).join(', ') : got.models ? 'no mood' : 'moods need the models' })),
        more: tracks.length > 4 ? `and ${count(tracks.length - 4, 'track')} more` : '',
      };
    } else {
      const got = await albumLyrics(library, folder);
      const tracks = Object.entries(/** @type {Record<string, { state: string }>} */ (got?.tracks ?? {}));
      const added = tracks.filter(([, t]) => ['synced', 'plain'].includes(t.state));
      found = {
        lead: `Looked up on LRCLIB for its ${count(tracks.length, 'track')}: ${added.length} found, ${tracks.filter(([, t]) => t.state === 'synced').length} of them synced.`,
        head: ['Track', 'Found', ''],
        rows: tracks.slice(0, 6).map(([file, t]) => ({ a: track(file), b: LOOKED[t.state] ?? t.state, c: '', cls: ['synced', 'plain'].includes(t.state) ? '' : 'is-quiet' })),
        more: tracks.length > 6 ? `and ${count(tracks.length - 6, 'track')} more` : '',
      };
    }
    phase = 'shown';
  }

  const writeLabel = $derived({ rename: 'Rename', clean: 'Remove them', sound: 'Write these tags', lyrics: 'Write lyrics' }[action]);

  async function write() {
    if (proposal === null) return;
    phase = 'writing';
    const result = await api(`/api/proposals/${proposal}/apply?now=1`, {});
    if (!isOk(result.status)) return failed(`It wasn’t written: ${why(result).text}`);
    const what = {
      rename: `Renaming ${title}: ${count(files, 'file')}`,
      clean: `Removing old tags from ${title}`,
      sound: `Writing tempo, key and moods to ${title}`,
      lyrics: `Writing lyrics to ${title}`,
    }[action];
    proposal = null;
    await pokeJobs();
    close();
    say(`${what} · Jobs can put it back`);
  }

  // Closed before writing: what it found is put back, and a job still working is stopped.
  let leaving = false;
  async function leave() {
    if (leaving) return;
    leaving = true;
    close();
  }
  onDestroy(() => {
    if (phase === 'working' && job !== null && !ended) api(`/api/jobs/${job}/cancel`, {}).then(() => pokeJobs());
    else if (phase !== 'writing' && proposal !== null) api(`/api/proposals/${proposal}/unedit`, {}).then(() => loadAlbums());
  });
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && leave()} />
<button type="button" class="cq-scrim" aria-label="Close" onclick={leave}></button>
<div class="cq-modal {action === 'rename' || action === 'sound' ? 'oa-wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="oa-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <div class="cq-row" style="gap: 12px; flex-wrap: nowrap; min-width: 0;">
        <span class="oa-ico" style="background: {COLOR[action]}26;">{@html icon(action)}</span>
        <h2 id="oa-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">{name} · {title}</h2>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Close</button>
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
    {:else if phase === 'working' || phase === 'writing'}
      <div class="oa-busy" role="status"><span class="oa-spin" aria-hidden="true"></span><span>{phase === 'writing' ? 'Starting to write…' : working}</span></div>
    {:else if phase === 'shown'}
      <p class="cq-sub" style="margin: 0;">{found.lead}</p>
      <div class="oa-table {action === 'rename' ? '' : 'is-tracks'}" role="table" aria-label={name}>
        <div class="oa-row is-head" role="row">{#each found.head as h, i (i)}<span role="columnheader">{h}</span>{/each}</div>
        {#each found.rows as r, i (i)}
          <div class="oa-row {r.cls ?? ''}" role="row"><span role="cell" class="oa-a">{r.a}</span><span role="cell" class="oa-b">{r.b}</span><span role="cell" class="oa-c">{r.c}</span></div>
        {/each}
      </div>
      {#if found.more}<p class="cq-hint" style="margin: 0;">{found.more}</p>{/if}
    {:else}
      <p class="{phase === 'failed' ? 'cq-fielderr' : 'cq-sub'}" role={phase === 'failed' ? 'alert' : undefined} style="margin: 0;">{said}</p>
    {/if}

    {#if phase === 'asking' || phase === 'shown'}
      <p class="cq-hint" style="margin: 0;">Written now, without the preview. Jobs can put it back.</p>
    {/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      {#if phase === 'asking'}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" disabled={!clearing.length} onclick={start}>{writeLabel}</button>
      {:else if phase === 'shown'}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" onclick={write}>{writeLabel}</button>
      {:else if phase === 'working' || phase === 'reading'}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Cancel</button>
      {:else if phase !== 'writing'}
        <button type="button" class="cq-btn cq-btn--primary" onclick={leave}>Close</button>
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
