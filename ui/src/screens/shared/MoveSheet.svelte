<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Before albums go into the library from the folder its music comes from (decision 0092;
     Find24.dc.html, Copying.dc.html): how many get their release's tags and how many keep
     theirs, each one's folder now and after, by the library's names, what goes with them,
     how much there is to copy, and which music files stay. One album, from its row in
     Identify, or every one that can go (0105). Of the damaged ones only those come here that
     are to go (0127). -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { shownLibrary, pokeJobs } from '../../lib/library.svelte.js';
  import { movePlan, moveAlbums, staysSay } from '../../lib/moving.svelte.js';
  import LeftList from './LeftList.svelte';
  import { startedOf } from '../../lib/jobNames.js';
  import { size, leftOutCouldnt } from '../../lib/applying.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import { answerTo } from '../../lib/live.svelte.js';

  /** folders: the albums whose tags name their release already; sure: those that get its tags.
   *  @type {{ source: { library: number, folder: string, copy_to: string, mode: 'move' | 'copy' }, folders: string[],
   *   sure?: import('../../lib/folders.svelte.js').FolderRow[], close: () => void }} */
  let { source, folders: asked, sure: askedSure = [], close } = $props();
  const STEP = 100;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let plan = $state.raw(/** @type {import('../../lib/moving.svelte.js').Plan | null} */ (null));
  let names = $state.raw(/** @type {Map<string, import('../../lib/albums.svelte.js').Album>} */ (new Map()));
  let cap = $state(8);
  let busy = $state(false);
  let fault = $state('');

  onMount(async () => {
    dialog?.focus();
    const [found, listed] = await Promise.all([movePlan(source.library), api(`/api/libraries/${source.library}/albums`)]);
    if (!found || !isOk(listed.status)) {
      const told = answerTo(`/api/libraries/${source.library}/move`)?.text ?? '';
      fault = `What would go couldn’t be read. ${told ? `${told.charAt(0).toUpperCase()}${told.slice(1)} ` : ''}Close this and try again.`;
      return;
    }
    names = new Map(listed.data.albums.map((/** @type {any} */ a) => [a.folder, a]));
    plan = found;
  });

  const folders = $derived(asked);
  const sure = $derived(askedSure);
  // Single files set aside in albums that go, and albums that go as damaged as they are.
  const goingAll = $derived([...folders, ...sure.map((r) => r.folder)]);
  const tracksHeld = $derived(goingAll.reduce((sum, f) => sum + (plan?.without[f] ?? 0), 0));
  const hurt = $derived.by(() => {
    const there = new Set(plan?.hurt ?? []);
    return goingAll.filter((f) => there.has(f)).length;
  });

  const copy = $derived(source.mode === 'copy');
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const albums = (/** @type {number} */ x) => `${n(x)} ${x === 1 ? 'album' : 'albums'}`;
  /** Its folder after, by the library's names (the service's), or what it is now; '' where they are
   *  made from what the next check reads. @param {string} from */
  const after = (from) => {
    const a = names.get(from);
    return a?.to ?? (a?.rename ? '' : from);
  };
  const rows = $derived.by(() => {
    if (!plan) return [];
    // Folders of the library's that are there already, with the release each holds: an album
    // is never put into one, nor two of these into one. Another edition of an album there
    // gets a folder beside it (decision 0108).
    const { there, releases } = plan;
    const taken = new Map(shownLibrary()?.folder === plan.to ? Object.entries(there) : []);
    // Where the library has a release already: an album of it stays, whatever its folder would
    // be called.
    const holds = new Map([...taken].filter(([, release]) => release).map(([folder, release]) => [release, folder]));
    // A folder that holds two albums goes to a folder for each (decision 0077).
    const going = [
      ...sure.flatMap((r) => [
        { from: r.folder, to: r.to[0] ?? r.folder, release: r.release?.release ?? '', first: true, tagged: true },
        ...(r.parts ?? []).map((p) => ({ from: r.folder, to: p.to[0] ?? r.folder, release: p.release?.release ?? '', first: false, tagged: true })),
      ]),
      ...folders.map((from) => ({ from, to: after(from), release: releases[from] ?? '', first: true, tagged: false })),
    ];
    // An album the service says stays, and why (one it couldn't work out is among them).
    const stuck = new Map(plan.stayed.map((s) => [s.folder, s.reason]));
    const all = going.map(({ from, to, release, first, tagged }, i) => {
      const its = to ? taken.get(to) : undefined;
      const twin = its === undefined && first ? (holds.get(release) ?? '') : '';
      const beside = !!its && !!release && its !== release;
      const held = first && its === undefined && !twin ? (stuck.get(from) ?? '') : '';
      const stays = (its !== undefined && !beside) || !!twin || !!held;
      if (its === undefined && !held) taken.set(to, release);
      return { key: `${from}#${i}`, from, to, same: to === from, stays, beside, first, tagged, twin, held };
    });
    // Those that would stay come first, as they are what to look at.
    return [...all.filter((r) => r.stays), ...all.filter((r) => !r.stays)];
  });
  // Whether it is known which folders are there: the copies may go to one inside the library's.
  const known = $derived(shownLibrary()?.folder === plan?.to);
  // The music files of these albums that stay, each known from the check (0101).
  const going = $derived(new Set(folders));
  const behind = $derived([
    ...sure.flatMap((r) => [
      ...r.unread.map((file) => ({ folder: r.folder, file, why: /** @type {const} */ ('unread'), of: null })),
      ...r.extra.filter((name) => !r.gives.some((g) => g.file === name)).map((file) => ({ folder: r.folder, file, why: /** @type {'copy' | 'extra'} */ (file in (r.copies ?? {}) ? 'copy' : 'extra'), of: r.release?.title ?? null })),
      ...(r.strangers ?? []).map((file) => ({ folder: r.folder, file, why: /** @type {const} */ ('other'), of: null })),
    ]),
    ...(plan?.behind ?? []).filter((l) => going.has(l.folder)),
  ]);
  let which = $state(false);
  const stays = $derived(rows.filter((r) => r.stays).length);
  const held = $derived(rows.filter((r) => r.held).length);
  // Albums whose music files that stay behind couldn't be worked out: the album goes as shown.
  const unsaid = $derived((plan?.unsaid ?? []).filter((f) => going.has(f) || sure.some((r) => r.folder === f)).length);
  const beside = $derived(rows.filter((r) => r.beside).length);
  const renamed = $derived(rows.filter((r) => !r.same && !r.stays).length);
  const act = $derived(copy ? 'Copy' : 'Move');
  // Albums, not folders: a folder may hold two, and each goes to a folder of its own.
  const albumsOf = $derived(sure.reduce((sum, r) => sum + 1 + (r.parts?.length ?? 0), 0));
  const all = $derived(folders.length + albumsOf);
  const only = $derived(all !== 1 ? '' : sure.length ? (sure[0].release?.title ?? sure[0].title) : (names.get(folders[0])?.title ?? ''));
  // Those that stay are asked for with the others, which settles them, and aren't announced.
  const goes = $derived(all - stays || all);
  const title = $derived(`${act} ${all === 1 ? only || 'this album' : albums(goes)}`);
  // Every byte is written again when copying, and between two mounts when moving.
  const written = $derived(!!plan && (copy || !plan.renames));
  const bytes = $derived(rows.reduce((sum, r) => sum + (r.stays || !r.first ? 0 : (plan?.sizes[r.from] ?? 0)), 0));
  const room = $derived(!plan || !written || plan.free === null || plan.free > bytes);
  const withTags = $derived(rows.filter((r) => r.tagged && !r.stays).length);
  const kept = $derived(rows.filter((r) => !r.tagged && !r.stays).length);
  const tiles = $derived(
    [
      { num: withTags, label: withTags === 1 ? 'gets its release’s tags' : 'get their release’s tags', hint: `${withTags === 1 ? 'it has a match' : 'they have a match'}, or you picked ${withTags === 1 ? 'it' : 'them'}` },
      { num: kept, label: kept === 1 ? 'keeps its tags' : 'keep their tags', hint: `${kept === 1 ? 'it has' : 'they have'} a MusicBrainz ID already` },
      { num: stays - held, label: stays - held === 1 ? 'stays' : 'stay', hint: `${stays - held === 1 ? 'the library has it' : 'the library has them'} already` },
      { num: beside, label: beside === 1 ? 'goes beside another edition' : 'go beside another edition', hint: `in ${beside === 1 ? 'a folder of its own' : 'folders of their own'}` },
    ].filter((t) => t.num),
  );

  async function start() {
    if (busy || !plan || !rows.length) return;
    busy = true;
    fault = '';
    const results = /** @type {{ status: number, data: any }[]} */ ([]);
    if (sure.length) results.push(await api(`/api/libraries/${source.library}/use`, { proposals: sure.map((r) => r.proposal) }));
    if (folders.length) results.push(await moveAlbums(source.library, folders));
    busy = false;
    const bad = results.find((r) => !isOk(r.status));
    if (bad) {
      fault = sentence(bad, results.length > 1 ? `Some of them weren’t started. See Jobs, then try again.` : `Nothing was ${copy ? 'copied' : 'moved'}. Try again.`);
      return;
    }
    // Worded before the sheet closes: once closed, it no longer has its source.
    const said = startedOf({ name: { act, what: `${albums(goes)} into the library` } });
    await pokeJobs();
    close();
    const sum = (/** @type {string} */ key) => results.reduce((total, r) => total + (r.data?.[key] ?? 0), 0);
    leftOutCouldnt(sum('couldnt'));
    const [there, going] = [sum('there'), sum('going')];
    say([said, there ? `${n(there)} ${there === 1 ? 'was' : 'were'} in the library already, in ${there === 1 ? 'a folder' : 'folders'} of ${there === 1 ? 'another name' : 'other names'}, and stay` : '', going ? `${n(going)} ${going === 1 ? 'was' : 'were'} on ${going === 1 ? 'its' : 'their'} way already` : '', 'progress in Jobs'].filter(Boolean).join(' · '));
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="ms-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !busy && close()}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="ms-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">{title}</h2>
    {#if plan}
      <p class="cq-sub" style="margin: 0;">
        From <span class="cq-path">{plan.folder}</span> into <span class="cq-path">{plan.to}</span>, {all === 1 ? 'in a folder' : 'each in a folder'} named by the library’s pattern.
        {all === 1 ? (stays ? 'That folder is there already, so it would stay where it is.' : renamed ? 'It gets a new name.' : 'It keeps its name.') : ''}
        {all === 1 && folders.length && !stays ? 'No tag is changed.' : ''}
      </p>
      {#if all > 1}
        <div class="ms-tiles">
          {#each tiles as t (t.label)}<div><b>{n(t.num)}</b><span>{t.label}</span><small>{t.hint}</small></div>{/each}
        </div>
      {/if}
      {#if tracksHeld || hurt}
        <div class="ms-behind">
          {#if tracksHeld}<p><strong>{tracksHeld === 1 ? 'One damaged track is set aside' : `${n(tracksHeld)} damaged tracks are set aside`}</strong> and {tracksHeld === 1 ? 'stays where it is' : 'stay where they are'}; the rest of {tracksHeld === 1 ? 'its release' : 'each release'} goes.</p>{/if}
          {#if hurt}<p>{all === 1 ? 'It is damaged, and goes as it is, as you chose.' : `${hurt === 1 ? 'One album is' : `${n(hurt)} albums are`} damaged, and ${hurt === 1 ? 'goes' : 'go'} as ${hurt === 1 ? 'it is' : 'they are'}, as you chose.`}</p>{/if}
        </div>
      {/if}
      {#if unsaid}
        <div class="ms-behind" role="note">
          <p>Which music files stay behind couldn’t be worked out for {unsaid === 1 ? 'one album' : `${n(unsaid)} albums`}. {unsaid === 1 ? 'It goes' : 'They go'} as shown, and {unsaid === 1 ? 'its files are' : 'their files are'} as they were.</p>
        </div>
      {/if}
      {#if rows.length}<div class="ms-list">
        <div class="ms-row is-head"><span>Now, in {plan.folder}</span><span>After, in {plan.to}</span></div>
        {#each rows.slice(0, cap) as r (r.key)}
          <div class="ms-row"><span class="cq-path">{r.from}</span><span class="cq-path {r.same || r.stays ? 'is-same' : ''}">{r.held ? `stays: ${r.held}` : r.twin ? `stays: the library has it already, in ${r.twin}` : r.stays ? `stays: ${r.to} is there already` : r.beside ? `${r.to} (…), beside another edition` : r.same ? 'same name' : r.to || 'by the library’s pattern'}</span></div>
        {/each}
      </div>{/if}
      {#if rows.length > cap}
        <p class="cq-hint" style="margin: 0;">The first {n(cap)} of {n(rows.length)}. <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (cap += STEP)}>Show {n(Math.min(STEP, rows.length - cap))} more</button></p>
      {/if}
      <p class="cq-sub" style="margin: 0;">
        {#if copy}Every file is copied and checked, and the originals are left as they are.{:else if plan.renames}Both folders are on one mount, so each album takes a moment.{:else}The two folders are mounted separately, so each file is copied and checked before the old one goes.{/if}
        {written ? ` That is ${size(bytes)}${plan.free !== null ? `, with ${size(plan.free)} free there` : ''}.` : ''}
        Covers, booklets, lyrics, the artist’s own picture and whatever else {all === 1 ? 'its folder holds' : 'their folders hold'} go too, as they are.
        {#if !known && rows.length > 1}An album that is in <span class="cq-path">{plan.to}</span> already stays where it is; another edition of it goes beside it.{/if}
      </p>
      {#if plan.pairs}
        <p class="cq-sub" style="margin: 0;">{n(plan.pairs)} {plan.pairs === 1 ? 'copy of an album that goes' : 'copies of albums that go'} {plan.pairs === 1 ? 'stays' : 'stay'} where {plan.pairs === 1 ? 'it is' : 'they are'}: the better copy is {copy ? 'copied' : 'moved'}, and {plan.pairs === 1 ? 'the other is' : 'the others are'} left as {plan.pairs === 1 ? 'it was' : 'they were'}.</p>
      {/if}
      {#if behind.length}
        <div class="ms-behind">
          <p><strong>{staysSay(behind.filter((l) => l.why === 'unread').length, behind.filter((l) => l.why === 'extra').length, behind.filter((l) => l.why === 'other').length, behind.filter((l) => l.why === 'copy').length)}</strong> <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" aria-expanded={which ? 'true' : 'false'} onclick={() => (which = !which)}>{which ? 'Hide' : 'Show which'}</button></p>
          {#if which}<LeftList files={behind} />{/if}
        </div>
      {/if}
      <p class="cq-hint" style="margin: 0;">Each album’s Changes, in Library, can {copy ? 'remove the copy again' : 'move it back'}.</p>
      {#if !room}<p class="cq-fielderr" role="alert" style="margin: 0;">There isn’t room for them all in {plan.to}. Make some first, or {source.mode} a few at a time from Identify.</p>{/if}
    {:else if !fault}
      <p class="cq-hint" role="status" style="margin: 0;">Working out where each album goes…</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !plan || !rows.length || !room} onclick={start}>{busy ? 'Starting…' : `${act} ${albums(goes || 1)}`}</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
    </div>
  </div>
</div>

<style>
  .ms-list {
    display: flex;
    flex-direction: column;
    border-radius: 12px;
    border: 1px solid var(--line-strong);
    overflow: hidden;
  }
  .ms-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 14px;
    padding: 9px 14px;
    border-top: 1px solid var(--line);
    font-size: 14px;
  }
  .ms-row:first-child {
    border-top: 0;
  }
  .ms-row span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .ms-row.is-head {
    background: rgba(8, 12, 16, 0.28);
    color: var(--ink-quiet);
    font-size: 13px;
  }
  .ms-row .is-same {
    color: var(--ink-quiet);
    font-family: var(--font-ui);
  }
  .ms-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }
  .ms-tiles div { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: 12px; background: rgba(8, 12, 16, 0.3); }
  .ms-tiles b { font: 700 22px var(--font-mono); }
  .ms-tiles span { font-size: 14px; color: var(--ink-body); }
  .ms-tiles small { font-size: 13px; color: var(--ink-quiet); }
  .ms-behind { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; border-radius: 12px; background: rgba(224, 167, 88, 0.1); border: 1px solid rgba(224, 167, 88, 0.4); }
  .ms-behind p { margin: 0; }
  .ms-behind strong { font-weight: 600; }
  @media (max-width: 640px) {
    .ms-row {
      grid-template-columns: minmax(0, 1fr);
      gap: 4px;
    }
    .ms-row.is-head span:last-child {
      display: none;
    }
    .ms-row:not(.is-head) > span.cq-path:last-child::before {
      content: '→ ';
      color: var(--ink-quiet);
    }
  }
</style>
