<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A mixed folder on a screen of its own (decision 0130), as drawn in the clickable mock-up of
     30 December 2026: its files in groups, the complete albums first, and beside them the group
     being worked on. A group that was copied leaves the list and the next one opens, until
     nothing is left. What is chosen is kept by the service; only Copy writes. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { failed, say, sentence } from '../../lib/toast.svelte.js';
  import { route, goBack, openHere, stayHere } from '../../lib/router.svelte.js';
  import { SONGS, choose, count, tell, toGo, told, writeGroups } from '../../lib/mixed.svelte.js';
  import MixedAlbum from './MixedAlbum.svelte';
  import MixedSongs from './MixedSongs.svelte';

  /** @typedef {import('../../lib/folders.svelte.js').FolderRow} FolderRow */
  /** @typedef {import('../../lib/mixed.svelte.js').Pile} Pile */
  /** @typedef {import('../../lib/mixed.svelte.js').Group} Group */
  /** @typedef {import('../../lib/mixed.svelte.js').Singles} Singles */
  /** @typedef {import('../../lib/loose.svelte.js').Way} Way */
  /** goes: how its songs go into the library from the folder they are in, if that is another one's.
   *  @type {{ row: FolderRow, library: number, name: string, goes: 'copy' | 'move' | null, changed: string, identify: () => void, oneAlbum: () => void, edit: () => void }} */
  let { row, library, name, goes, changed, identify, oneAlbum, edit } = $props();

  const pid = $derived(/** @type {number} */ (row.proposal));
  const at = $derived(`/api/proposals/${pid}/sort`);
  const act = $derived(goes === 'move' ? 'Move' : goes === 'copy' ? 'Copy' : 'Use');
  const done = $derived(goes === 'move' ? 'moved' : goes === 'copy' ? 'copied' : 'written');
  // While its rows are read anew, one that went is of no state any more: then nothing is left.
  const loose = $derived(['review', 'applying'].includes(row.state) ? (row.loose ?? {}) : {});
  const piles = $derived(loose.piles ?? []);
  const kept = $derived(piles[0]?.kind === 'kept');
  const whole = $derived(piles.filter((p) => p.whole));
  const rest = $derived(piles.filter((p) => !p.whole));
  const keys = $derived([...whole, ...rest].map((p) => p.key).concat(loose.loose ? [SONGS] : []));
  // On a narrow window the list and a group are a page each.
  let narrow = $state(matchMedia('(max-width: 900px)').matches);
  $effect(() => {
    const query = matchMedia('(max-width: 900px)');
    const set = () => (narrow = query.matches);
    query.addEventListener('change', set);
    return () => query.removeEventListener('change', set);
  });
  const asked = $derived(route.opened?.group ?? '');
  const open = $derived(keys.includes(asked) ? asked : narrow && !asked ? '' : (keys[0] ?? ''));
  const pile = $derived(piles.find((p) => p.key === open) ?? null);

  let group = $state.raw(/** @type {Group | null} */ (null));
  let singles = $state.raw(/** @type {Singles | null} */ (null));
  let fault = $state('');
  let busy = $state(false);
  /** The folder as it lies there, once asked for. */
  let whole_ = $state(false);
  let files = $state.raw(/** @type {{ file: string, kind: string, title: string }[] | null} */ (null));
  let cap = $state(200);
  let reads = 0;

  /** What is open, read. @param {string} which */
  async function read(which) {
    const mine = (reads += 1);
    fault = '';
    const result = await api(`${at}?row=${encodeURIComponent(which)}`);
    if (mine !== reads) return;
    if (!isOk(result.status)) {
      // Gone from the folder meanwhile, or written: the list says so once it is read.
      if (keys.includes(which)) fault = sentence(result, 'What it holds couldn’t be read. Try again.');
      return;
    }
    if (which === SONGS) singles = /** @type {Singles} */ (result.data);
    else {
      const { loose: says_, ...rest_ } = result.data;
      group = /** @type {Group} */ (rest_);
      if (says_) told(pid, says_);
      // What it was told is of what was read just now.
      seen = mark;
    }
  }
  async function readFiles() {
    const result = await api(`${at}?row=files`);
    if (isOk(result.status)) files = result.data.files;
    else failed(result, 'The folder couldn’t be read');
  }
  // Another group is open: what the one before held isn't shown under its name.
  $effect(() => {
    const which = open;
    untrack(() => {
      if (which !== SONGS) singles = null;
      if (group?.key !== which) group = null;
      if (which) void read(which);
    });
  });
  // Something of the folder is another by now, as a job wrote some of it or it was changed here:
  // what is open is read again, unless the answer to that change was it.
  const mark = $derived(JSON.stringify([loose.piles, loose.loose]));
  let seen = untrack(() => mark);
  let answered = false;
  function look() {
    if (mark === seen) return;
    seen = mark;
    if (whole_) void readFiles();
    if (open && !answered) void read(open);
  }
  $effect(() => {
    void mark;
    if (!busy) untrack(look);
  });

  /** One thing at a time: what is shown is what the next press is about. @param {() => Promise<unknown>} what */
  async function press(what) {
    if (busy) return;
    [busy, answered] = [true, false];
    try {
      await what();
    } finally {
      look();
      [busy, answered] = [false, false];
    }
  }
  /** @param {string} key */
  function show(key) {
    if (key === open) return void read(key);
    const opened = { ...route.opened, from: route.opened?.from ?? 'Identify', group: key };
    if (narrow) openHere({ ...opened, deep: true });
    else stayHere(opened);
  }
  /** Identify's list again, whatever was opened on the way here. */
  const close = () => goBack(route.opened?.deep ? 2 : 1);
  /** The folder's list again, where a group is a page: a window made narrow has no step for that. */
  const back = () => (route.opened?.deep ? goBack() : stayHere({ ...route.opened, from: 'Identify', group: undefined }));
  /** The group after this one, once it left the list. @param {string} was @param {string[]} before */
  function next(was, before) {
    if (!was || keys.includes(was)) return;
    const after = before.slice(before.indexOf(was) + 1).find((k) => keys.includes(k)) ?? keys[0];
    if (after) stayHere({ ...route.opened, from: route.opened?.from ?? 'Identify', group: after });
    if (after) window.scrollTo(0, 0);
  }
  /** Something that takes the open group out of the list. @param {() => Promise<unknown>} what */
  const leaves = (what) =>
    press(async () => {
      const [was, before] = [open, keys];
      if (await what()) next(was, before);
    });

  /** @param {Pile} p */
  const called = (p) => (p.kind === 'kept' ? 'The whole folder' : p.kind === 'own' ? `Songs of ${p.title}` : (p.title ?? ''));
  /** What a group is called, by its key. @param {string} key */
  const titleOf = (key) => {
    const p = piles.find((x) => x.key === key);
    return p ? called(p) : 'Single songs';
  };
  /** @param {Pile} p */
  const small = (p) =>
    p.kind === 'kept' ? 'One collection' : p.kind === 'own' ? 'Going to their own albums' : p.kind === 'home' ? `${p.artist ?? ''} · missing in Library` : [p.artist, p.type?.toLowerCase(), count(p.files, 'file')].filter(Boolean).join(' · ');

  const change = (/** @type {Record<string, any>} */ what) =>
    leaves(async () => {
      const [key, title] = [open, titleOf(open)];
      const changedTo = await choose(pid, { row: key, ...what });
      if (!changedTo) return false;
      if (changedTo.row) {
        // Another group may have been opened meanwhile: this is no answer to that.
        if (open === key) {
          reads += 1;
          [group, answered] = [changedTo.row, true];
        }
        return false;
      }
      say(`${title}: Library has all of its songs already`, { label: 'Undo', go: () => void tell(pid, { back: true }, 'Undone') });
      return true;
    });
  const single = () =>
    leaves(async () => {
      const [n, title] = [group?.files ?? 0, group?.title ?? name];
      const put = await choose(pid, { row: open, single: true });
      if (put) say(`${count(n, 'file')} of ${title} ${n === 1 ? 'is a single song' : 'are single songs'} now`, { label: 'Undo', go: () => void tell(pid, { back: true }, 'Undone') });
      return put;
    });

  // ---- The songs that go
  const list = $derived(open === SONGS ? (singles?.songs ?? []) : group?.kind === 'own' ? (group.songs ?? []) : []);
  const going = $derived(list.filter((s) => s.to !== 'stay').map((s) => s.file));
  const way = $derived(/** @type {Way} */ (open === SONGS ? (singles?.way ?? 'albums') : 'albums'));
  const collection = $derived(singles?.name ?? name);
  const byOne = $derived(open === SONGS || group?.kind === 'own');
  /** @param {Way} to */
  const goWay = (to) =>
    press(async () => {
      if (singles) singles = { ...singles, way: to };
      if (await tell(pid, { way: to })) await read(SONGS);
    });

  // ---- Written, or left
  const missing = $derived(group && !byOne && group.kind !== 'home' && group.kind !== 'kept' ? group.tracks.filter((t) => !t.file).length : 0);
  const goesNow = $derived(byOne ? going.length : group?.kind === 'kept' ? (group.songs?.length ?? 0) : group?.kind === 'home' ? group.tracks.length : group ? group.tracks.length - missing : 0);
  const take = () =>
    leaves(() => {
      const them = goesNow === 1 ? 'its' : 'their';
      if (byOne) return writeGroups(pid, { songs: going, way, mark: open === SONGS ? singles?.mark : group?.mark }, `${count(going.length, 'single song')} on ${them} way`);
      const title = group?.kind === 'kept' ? name : group?.title;
      return writeGroups(pid, { rows: [{ key: open, mark: group?.mark }] }, `${title}: ${count(goesNow, 'track')} on ${them} way`);
    });
  const takeWhole = () => leaves(() => writeGroups(pid, { rows: whole.map((p) => ({ key: p.key, mark: p.mark })) }, `${count(whole.length, 'album')} on ${whole.length === 1 ? 'its' : 'their'} way`));
  const inIt = $derived(open === SONGS ? (loose.loose?.files ?? 0) : (pile?.files ?? 0));
  const leave = () =>
    leaves(() => {
      const songs = [...(singles?.songs ?? []), ...(singles?.look ?? [])].map((s) => s.file);
      const whom = `${count(inIt, 'file')} left where ${inIt === 1 ? 'it is' : 'they are'}`;
      return open === SONGS ? tell(pid, { files: songs, as: 'left' }, whom, { files: songs, as: null }) : tell(pid, { row: open, as: 'left' }, whom);
    });
  const after = $derived(keys[keys.indexOf(open) + 1] ?? (keys[0] === open ? '' : keys[0]));
  const says = $derived.by(() => {
    const next_ = after ? ` Next: ${titleOf(after)}.` : '';
    if (byOne) {
      const stay = (open === SONGS ? (loose.loose?.files ?? 0) : list.length) - going.length;
      return `${stay > 0 ? `${count(stay, 'song')} ${stay === 1 ? 'stays' : 'stay'} in the list.` : ''}${next_}`.trim();
    }
    if (!group) return '';
    if (group.kind === 'home') return `They go into ${group.folder}.${next_}`;
    if (group.kind === 'kept') return `Players show it as one album by Various Artists, called “${name}”.`;
    const second = group.second ? ` ${count(group.second, 'second copy', 'second copies')} ${group.second === 1 ? 'stays' : 'stay'} where ${group.second === 1 ? 'it is' : 'they are'}.` : '';
    return `${missing ? `${count(missing, 'track')} ${missing === 1 ? 'stays' : 'stay'} missing.` : 'The album is complete.'}${second}${next_}`;
  });

  const left = $derived(toGo(loose));
  const beside = $derived.by(() => {
    /** @type {[number | undefined, string][]} */
    const parts_ = [[loose.went, done], [loose.on, 'on their way'], [loose.already, 'in Library already'], [loose.twice, loose.twice === 1 ? 'second copy, stays' : 'second copies, stay'], [loose.aside, 'damaged, set aside'], [loose.left, 'left where they are'], [row.unread.length, 'can’t be read']];
    return parts_.filter(([n]) => n).map(([n, what]) => `${n?.toLocaleString('en-GB')} ${what}`).join(' · ');
  });
  const stopped = $derived(open === SONGS ? loose.loose?.fault : pile?.fault);
  const WAYS_ = /** @type {[Way, string, string][]} */ ([
    ['albums', 'Each into its own album', 'Under the name of its album'],
    ['artist', 'One folder for each artist', 'For all their loose tracks'],
    ['together', 'One collection', ''],
  ]);
  const KINDS = /** @type {Record<string, string>} */ ({ kept: 'kept together', loose: 'a single song', look: 'a single song, to look at', already: 'in Library already', left: 'left where it is', aside: 'damaged, set aside', on: 'on its way', unread: 'can’t be read', new: 'not looked at yet' });
  /** @param {{ kind: string, title: string }} f */
  const what = (f) => (f.kind === 'went' ? done : f.kind === 'twice' ? (f.title ? `${f.title}, a second copy` : 'a second copy') : f.kind === 'rest' ? `with ${f.title}, on no track` : f.title || (KINDS[f.kind] ?? ''));
</script>

{#snippet item(/** @type {string} */ key, /** @type {string} */ title, /** @type {string} */ tells, /** @type {string} */ more, /** @type {boolean} */ all, /** @type {string | null | undefined} */ why)}
  <button type="button" class="mx-g {all ? 'is-all' : ''}" aria-current={open === key ? 'true' : undefined} onclick={() => show(key)}><b>{title}</b><span>{tells}</span><small>{more}</small>{#if why}<small class="mx-why">Not {done}: {why}</small>{/if}</button>
{/snippet}

<div class="cq-page mx" style="max-width: none;">
  {#if !narrow || !open}
    <button type="button" class="lb-goback" onclick={close}>‹ Identify</button>
    <header class="mx-head">
      <div>
        <h1 class="cq-h1">{name}</h1>
        <p class="cq-sub">{left ? `${count(left, 'file')} to go` : 'Nothing left to do'}{#if beside}<span>{beside}</span>{/if}</p>
      </div>
      <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={whole_} onclick={() => ((whole_ = !whole_), (files = null), whole_ && void readFiles())}>{whole_ ? 'Hide the folder' : 'Show the folder'}</button>
    </header>
    {#if changed}<div class="mx-note"><p>{changed}</p><button type="button" class="cq-btn cq-btn--quiet" onclick={identify}>Identify again</button></div>{/if}
    {#if row.error}<p class="cq-fielderr" role="alert">Not {done}: {row.error}</p>{/if}
    {#if loose.taken}<p class="cq-hint">{loose.taken === 1 ? 'One file stayed, as a file of its name is there already.' : `${loose.taken} files stayed, as files of their names are there already.`}</p>{/if}
    {#if whole_}
      <section class="mx-folder" aria-label="The folder">
        <p class="cq-path">{row.folder || name}</p>
        {#if files}
          <ul>
            {#each files.slice(0, cap) as f (f.file)}
              <li><code>{f.file}</code><span>{what(f)}{#if f.kind === 'left'}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => press(() => tell(pid, { files: [f.file], as: null }))}>List it again</button>{/if}</span></li>
            {/each}
          </ul>
          {#if files.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 1000)}>Show {files.length - cap > 1000 ? '1,000 more' : 'all'} of {files.length.toLocaleString('en-GB')}</button>{/if}
        {:else}<p class="cq-hint" role="status">Reading the folder…</p>{/if}
        <div class="mx-acts">
          {#if !loose.went && !loose.on}
            {#if !kept}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => press(() => tell(pid, { together: true }, `${name} stays together`, { together: false }))}>Keep the folder together</button>{/if}
            <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={oneAlbum}>It is one album</button>
          {/if}
          {#if keys.length || loose.left}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => press(() => tell(pid, { again: true }, 'What you chose here is forgotten', { back: true }))}>Start this folder again</button>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={edit}>Edit</button>
        </div>
        <p class="cq-hint">Start this folder again forgets what you chose in it. What was {done} stays {done}.</p>
      </section>
    {/if}
  {/if}

  {#if !keys.length}
    <div class="cq-empty">
      <h2 class="cq-h2">{loose.on ? 'The last of it is on its way' : `Nothing is left in ${name}`}</h2>
      <p class="cq-sub">{loose.on ? 'It leaves Identify once that is done. Progress in Jobs.' : 'The folder is gone from Identify.'}</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={close}>Back to Identify</button>
    </div>
  {:else}
    <div class="mx-two">
      {#if !narrow || !open}
        <nav aria-label="What is in the folder">
          {#if whole.length}
            <div class="mx-of"><h2>Complete albums</h2><button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={takeWhole}>{whole.length > 1 ? `${act} all ${whole.length.toLocaleString('en-GB')}` : `${act} it`}</button></div>
            {#each whole as p (p.key)}{@render item(p.key, called(p), `${p.has} of ${p.of}`, small(p), true, p.fault)}{/each}
          {/if}
          {#if rest.length || loose.loose}<div class="mx-of"><h2>{whole.length ? 'The rest' : 'To look at'}</h2></div>{/if}
          {#each rest as p (p.key)}{@render item(p.key, called(p), ['own', 'home', 'kept'].includes(p.kind) ? count(p.has, p.kind === 'home' ? 'track' : 'song') : `${p.has} of ${p.of}`, small(p), false, p.fault)}{/each}
          {#if loose.loose}{@render item(SONGS, 'Single songs', count(loose.loose.files, 'song'), loose.loose.look ? `${loose.loose.look.toLocaleString('en-GB')} to look at` : 'On no album in this folder', false, loose.loose.fault)}{/if}
        </nav>
      {/if}
      {#if open}
        <div class="mx-one" aria-busy={busy}>
          {#if narrow}<button type="button" class="lb-goback" onclick={back}>‹ All of {name}</button>{/if}
          <h2 class="mx-title">{titleOf(open)}</h2>
          {#if stopped}<p class="cq-fielderr" role="alert">Not {done}: {stopped}</p>{/if}
          {#if fault}
            <div class="mx-note"><p role="alert">{fault}</p><button type="button" class="cq-btn cq-btn--quiet" onclick={() => read(open)}>Try again</button></div>
          {:else if open === SONGS && singles}
            {#if singles.songs.length}
              <section>
                <h2 class="cq-h2">Where {singles.songs.length === 1 ? 'does it' : 'do these songs'} go?</h2>
                <div class="mx-ways" role="radiogroup" aria-label="Where they go">
                  {#each WAYS_ as [id, title, note] (id)}<button type="button" class="mx-way {way === id ? 'is-on' : ''}" role="radio" aria-checked={way === id} disabled={busy} onclick={() => way !== id && goWay(id)}><b>{title}</b><small>{note || `Called “${collection}”`}</small></button>{/each}
                </div>
              </section>
            {/if}
            <section>
              <h2 class="cq-h2">The songs</h2>
              <MixedSongs {pid} songs={singles.songs} look={singles.look} {way} {collection} {act} along={!!goes} {busy} {press} changed={() => read(SONGS)} />
            </section>
          {:else if group?.kind === 'kept'}
            <section>
              <h2 class="cq-h2">All its songs, as one collection</h2>
              <div class="mx-songs">{#each group.songs ?? [] as s (s.file)}<div><code>{s.file}</code><span>{[s.title, s.artist].filter(Boolean).join(' · ') || 'Not recognised'}</span></div>{/each}</div>
              <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => press(() => tell(pid, { together: false }))}>Take it apart again</button>
            </section>
          {:else if group && open !== SONGS}
            {#key open}<MixedAlbum {pid} {library} folder={row.folder} {name} {group} {busy} {titleOf} {change} {single} {collection} {act} along={!!goes} {press} changed={() => read(open)} />{/key}
          {:else}<p class="cq-hint" role="status">{open === SONGS || kept ? 'Reading the songs…' : 'Asking MusicBrainz for its versions…'}</p>{/if}
          <footer>
            <p>{says}</p>
            <button type="button" class="cq-btn cq-btn--quiet" disabled={busy || !inIt} onclick={leave}>Leave {inIt === 1 ? 'it' : `all ${inIt.toLocaleString('en-GB')}`} here</button>
            <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !!fault || !goesNow} onclick={take}>{act} {count(goesNow, byOne ? 'song' : 'file')}{#if group?.title && !byOne}<span class="mx-as">{group.kind === 'home' ? 'into' : 'as'} {group.title}</span>{/if}</button>
          </footer>
        </div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .mx small { display: block; font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .mx code { font: 14px/1.4 var(--font-mono); color: var(--ink-body); overflow-wrap: anywhere; }
  .mx h2 { margin: 0; }
  .mx-head { display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: flex-end; justify-content: space-between; }
  .mx-head h1, .mx-head p { margin: 0; overflow-wrap: anywhere; }
  .mx-head p span { display: block; font-size: 14px; color: var(--ink-quiet); }
  .mx-note { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; padding: 12px 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.5); background: rgba(224, 167, 88, 0.09); }
  .mx-note p { margin: 0; flex: 1 1 260px; }
  .mx-folder { display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: var(--r-xl); border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.28); }
  .mx-folder p { margin: 0; }
  .mx-folder > .cq-btn { align-self: flex-start; }
  .mx-folder ul { columns: 2; column-gap: 28px; margin: 0; padding: 0; list-style: none; }
  .mx-folder li { break-inside: avoid; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--line-faint); font-size: 14px; }
  .mx-folder li span { max-width: 240px; text-align: right; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .mx-acts { display: flex; flex-wrap: wrap; gap: 8px; }
  .mx-two { display: grid; grid-template-columns: 310px minmax(0, 1fr); gap: 26px; align-items: start; }
  nav { display: grid; gap: 8px; }
  .mx-of { display: flex; justify-content: space-between; align-items: center; gap: 10px; min-height: 44px; padding-left: 4px; }
  .mx-of:not(:first-child) { margin-top: 12px; }
  .mx-of h2 { font-size: 15px; font-weight: 700; color: var(--ink-quiet); }
  .mx-g { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 12px; width: 100%; padding: 12px 14px; border: 1px solid var(--line); border-radius: var(--r-lg); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .mx-g b { font-size: 17px; overflow-wrap: anywhere; }
  .mx-g span { align-self: center; font-weight: 700; font-size: 15px; white-space: nowrap; color: var(--ink-body); }
  .mx-g small { grid-column: 1 / -1; }
  .mx-g .mx-why { color: var(--accent-warn); }
  .mx-g.is-all span { color: var(--accent-lms); }
  .mx-g[aria-current='true'] { background: var(--bg-panel); border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); }
  .mx-one { display: flex; flex-direction: column; gap: 26px; padding: 22px 24px 0; border-radius: 20px; border: 1px solid var(--line); background: var(--bg-panel); }
  .mx-one > section { display: flex; flex-direction: column; gap: 12px; }
  .mx-one > section > .cq-btn { align-self: flex-start; }
  .mx-one > p { margin: 0; }
  .mx-title { display: none; }
  .mx-ways { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
  .mx-way { display: flex; flex-direction: column; gap: 3px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .mx-way b { font-size: 17px; line-height: 1.25; }
  .mx-way.is-on { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); background: rgba(126, 214, 188, 0.08); }
  .mx-songs { border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); padding: 4px 16px; }
  .mx-songs > div { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 16px; padding: 9px 0; border-top: 1px solid var(--line-faint); font-size: 15px; }
  .mx-songs > div:first-child { border-top: 0; }
  footer .cq-btn--primary { margin-left: auto; }
  .mx-as { max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  footer { position: sticky; bottom: 0; z-index: 3; display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; margin: 0 -24px; padding: 14px 24px; border-top: 1px solid var(--line-strong); border-radius: 0 0 20px 20px; background: #1d2e39; }
  footer p { flex: 1 1 150px; margin: 0; font-size: 15px; color: var(--ink-body); }
  /* A message stands over the footer, not on its buttons. */
  :global(body:has(.mx-one footer) .cq-toasts) { bottom: calc(92px + env(safe-area-inset-bottom, 0px)); }
  @media (hover: hover) {
    .mx-g:not([aria-current='true']):hover, .mx-way:not(.is-on):not(:disabled):hover { background: var(--fill-raised); }
  }
  @media (max-width: 900px) {
    .mx-two { grid-template-columns: minmax(0, 1fr); }
    .mx-title { display: block; font-size: 24px; line-height: 1.15; overflow-wrap: anywhere; }
    .mx-one > .lb-goback { align-self: flex-start; margin-bottom: -14px; }
    .mx-folder ul { columns: 1; }
  }
  @media (max-width: 640px) {
    .mx-one { padding: 16px 14px 0; margin: 0 -8px; gap: 22px; }
    footer { margin: 0 -14px; padding: 10px 14px; }
    footer p { flex: 1 1 100%; }
    :global(body:has(.mx-one footer) .cq-toasts) { bottom: calc(128px + env(safe-area-inset-bottom, 0px)); }
    footer .cq-btn { flex: 1 1 auto; }
    .mx-as { display: none; }
    .mx-songs > div { grid-template-columns: minmax(0, 1fr); }
  }
</style>
