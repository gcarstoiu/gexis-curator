<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A mixed folder on a screen of its own (decision 0130), as drawn in the clickable mock-up of
     30 December 2026: its files in groups, the complete albums first, and beside them the group
     being worked on. A group that was copied leaves the list and the next one opens, until
     nothing is left. What is chosen is kept by the service; only Copy writes. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { failed, say, sentence, unsay } from '../../lib/toast.svelte.js';
  import { route, goBack, openHere, stayHere } from '../../lib/router.svelte.js';
  import { undoBody, undoKey, undoLabel } from '../../lib/mixedUndo.js';
  import { SONGS, choose, count, leavingOf, remaining, starting, holdOf, takeBack, tell, toGo, told, undoing, writeGroups } from '../../lib/mixed.svelte.js';
  import MixedAlbum from './MixedAlbum.svelte';
  import MixedSongs from './MixedSongs.svelte';
  import Asking from '../shared/Asking.svelte';
  import { lib } from '../../lib/library.svelte.js';
  import { act as jobAct, pressed } from '../../lib/jobs.svelte.js';
  import Toggle from '../../lib/ds/Toggle.svelte';
  import { down } from '../../lib/live.svelte.js';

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
  // A folder all of which went keeps what it says of what went, for its Undo.
  const stored = $derived(['review', 'applying'].includes(row.state) || row.loose?.came?.length ? (row.loose ?? {}) : {});
  // A group that was pressed on is gone from the lists at once, and back if it is refused.
  const loose = $derived(remaining(pid, stored));
  const going_ = $derived(starting(pid, stored));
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
  // What is waiting for the service: each group's own press, or the folder's (FOLDER). Only what
  // waits is off, so another group, the folder and Copy of another group go on working, and an
  // answer that comes later is that group's own.
  const FOLDER = '*';
  let waiting = $state.raw(/** @type {string[]} */ ([]));
  /** Whether what is open waits (it, or the whole folder), so its buttons are off. */
  const busy = $derived(waiting.includes(open) || waiting.includes(FOLDER));
  /** Whether anything waits: what changes the whole folder then waits too. */
  const anything = $derived(waiting.length > 0);
  /** The folder as it lies there, once asked for. */
  let whole_ = $state(false);
  let files = $state.raw(/** @type {{ file: string, kind: string, title: string }[] | null} */ (null));
  let cap = $state(200);
  // Whether the files that went are left out of the folder's list: one choice for all folders,
  // off until it is pressed.
  const HIDE = 'curator.mixed.hide-done';
  let hide = $state(localStorage.getItem(HIDE) === '1');
  /** @param {boolean} on */
  function hiding(on) {
    hide = on;
    cap = 200;
    localStorage.setItem(HIDE, on ? '1' : '0');
  }
  const listed = $derived(files ? (hide ? files.filter((f) => f.kind !== 'went') : files) : null);
  // On its way, and what went: from what the service keeps of the folder.
  /** @type {import('../../lib/mixed.svelte.js').Going[]} */
  const goingNow = $derived(stored.going ?? []);
  /** @param {import('../../lib/mixed.svelte.js').Going | import('../../lib/mixed.svelte.js').Came} g */
  const titled = (g) => (g.kind === 'songs' || g.key === SONGS ? 'Single songs' : (g.title ?? ''));
  /** @param {string} key @param {number} n */
  const lineOf = (key, n) => (key === SONGS ? count(n, 'single song') : '');
  const onWay = $derived.by(() => {
    const out = new Set(leavingOf(pid));
    const asked = [...out].map((key) => {
      const p = (stored.piles ?? []).find((x) => x.key === key);
      return { id: `s-${key}`, title: key === SONGS ? lineOf(key, stored.loose?.files ?? 0) : p ? called(p) : '', files: key === SONGS ? (stored.loose?.files ?? 0) : (p?.files ?? 0), says: 'Starting…', paused: false, job: undefined };
    });
    // Waiting its turn is only while its job has not begun: from then on it is at work, until it
    // is under Copied, also in the moment between its job's end and the list being read anew.
    const told_ = goingNow.filter((g) => !came.some((c) => c.job === g.job && c.key === g.key)).map((g) => {
      const job = lib.jobs.find((j) => j.id === g.job);
      const waits = job === undefined || job.state === 'queued';
      // What holds the job is said as it is, never a turn or work it is not in.
      const held = holdOf(job);
      const says = held || (waits ? 'Waiting its turn' : goes === 'move' ? 'Moving…' : goes === 'copy' ? 'Copying…' : 'Writing…');
      return { id: `j-${g.job}-${g.key}`, title: g.kind === 'songs' ? count(g.files, 'single song') : (g.title ?? ''), files: g.files, says, paused: job?.state === 'paused', job };
    });
    return [...asked.filter((a) => !goingNow.some((g) => g.key === a.id.slice(2))), ...told_];
  });
  const came = $derived(stored.came ?? []);
  /** Whether another of what went has the same title: the folder it went to tells them apart.
   *  @param {import('../../lib/mixed.svelte.js').Came} c */
  const alike = (c) => came.some((o) => o !== c && titled(o) === titled(c));
  // What was not copied, whole or in part, stands first with its reason; Undo only where something went.
  /** @param {import('../../lib/mixed.svelte.js').Came} c */
  const notWhole = (c) => !!c.why || c.went < c.asked;
  const faulty = $derived(came.filter(notWhole));
  const good = $derived(came.filter((c) => !notWhole(c)));
  let cameOpen = $state(/** @type {boolean | null} */ (null));
  const showCame = $derived(cameOpen ?? false);
  /** What each job wrote, newest first, as one card of what went whole; its Undo takes back all that went from this folder. */
  const jobs = $derived([...good.reduce((m, c) => m.set(c.job, [...(m.get(c.job) ?? []), c]), new Map())].map(([job, lines]) => ({ job, lines, back: came.filter((c) => c.job === job && c.went) })));
  /** The library its albums go into: an album there is named by it for its Undo. */
  const into = $derived(lib.libraries.find((l) => l.id === library)?.source_for ?? library);
  let reads = 0;
  /** Why the versions of the open group couldn't be read, if they couldn't. */
  let vfault = $state('');

  /** The versions of the open group, which MusicBrainz is asked for: what came before is kept
   *  and shown meanwhile. Its answer is taken if nothing else was read or chosen since.
   *  @param {string} which */
  async function versions(which) {
    const mine = (reads += 1);
    vfault = '';
    if (group?.key === which && !group.looking) group = { ...group, looking: true };
    const result = await api(`${at}?row=${encodeURIComponent(which)}&versions=1`);
    if (mine !== reads || open !== which) return;
    if (!isOk(result.status)) {
      vfault = sentence(result, 'MusicBrainz couldn’t be asked. Try again.');
      if (group) group = { ...group, looking: false };
      return;
    }
    const { loose: says_, ...rest_ } = result.data;
    group = /** @type {Group} */ ({ ...rest_, looking: false });
    if (says_) told(pid, says_);
    seen = mark;
  }

  /** What is open, read. @param {string} which */
  async function read(which) {
    const mine = (reads += 1);
    fault = vfault = '';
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
      if (rest_.looking) void versions(which);
    }
  }
  async function readFiles() {
    const result = await api(`${at}?row=files`);
    if (isOk(result.status)) files = result.data.files;
    // A folder that is no longer a mixed one is closed by the list: no error is due for that.
    else if (row.loose?.piles) failed(result, 'The folder couldn’t be read');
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
  const mark = $derived(JSON.stringify([stored.piles, stored.loose]));
  let seen = untrack(() => mark);
  /** The groups (or the folder) whose own answer was just taken in as what they are now. @type {Set<string>} */
  const answered = new Set();
  function look() {
    if (mark === seen || busy) return;
    seen = mark;
    if (whole_) void readFiles();
    if (open && !answered.has(open)) void read(open);
  }
  $effect(() => {
    void mark;
    void busy;
    untrack(look);
  });

  // The curator was away and is back: what is open, and the folder's files, are read again.
  let backSeen = untrack(() => down.back);
  $effect(() => {
    if (down.back === backSeen) return;
    backSeen = down.back;
    untrack(() => {
      if (whole_) void readFiles();
      if (open) void read(open);
    });
  });

  /** One thing at a time for what it is about, the open group unless it says the folder: what is
   *  shown is what the next press is about. @param {() => Promise<unknown>} what @param {string} [key] */
  async function press(what, key = open) {
    if (waiting.includes(key)) return;
    waiting = [...waiting, key];
    answered.delete(key);
    try {
      await what();
    } finally {
      waiting = waiting.filter((k) => k !== key);
      look();
      answered.delete(key);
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
  // Once a group has left and the next one is shown, the buttons that act on a group take no
  // press for a moment, and look it: the second click of a double click would copy the group
  // that was never seen. Both Copy all and the footer's buttons are meant.
  const SETTLE = 800;
  let settling = $state(false);
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let settled;
  function settle() {
    settling = true;
    clearTimeout(settled);
    settled = setTimeout(() => (settling = false), SETTLE);
  }
  $effect(() => () => clearTimeout(settled));
  /** The group after this one, once it left the list: not where another group was opened
   *  meanwhile, which the user is looking at. @param {string} was @param {string[]} before @param {string} there the route's group when it was pressed */
  function next(was, before, there) {
    if (!was || keys.includes(was) || asked !== there) return;
    settle();
    const after = before.slice(before.indexOf(was) + 1).find((k) => keys.includes(k)) ?? keys[0];
    if (after) stayHere({ ...route.opened, from: route.opened?.from ?? 'Identify', group: after });
    if (after) window.scrollTo(0, 0);
  }
  /** Something that takes the open group out of the list. @param {() => Promise<unknown>} what */
  const leaves = (what) =>
    press(async () => {
      const [was, before, there] = [open, keys, asked];
      if (await what()) next(was, before, there);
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
          [group, vfault] = [changedTo.row, ''];
          answered.add(key);
          if (changedTo.row.looking) void versions(key);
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
  // No version of its album is known yet: nothing is known of which track each file is.
  const unknown = $derived(!!group && !byOne && group.kind !== 'home' && group.kind !== 'kept' && !group.tracks.length);
  const goesNow = $derived(unknown ? (group?.names?.length ?? 0) : byOne ? going.length : group?.kind === 'kept' ? (group.songs?.length ?? 0) : group?.kind === 'home' ? group.tracks.length : group ? group.tracks.length - missing : 0);
  /** A press on Copy, Move or Use: the group leaves the list as it is pressed and the next one
   *  opens, and every other button goes on working; the answer comes when it comes.
   *  @param {string} starts @param {() => Promise<boolean>} write */
  function goes_(starts, write) {
    const [was, before, there] = [open, keys, asked];
    // The list of what is on its way may not be in view: say it at once; the answer's message replaces this.
    const starting_ = `${starts}: starting…`;
    say(starting_);
    // Refused, it did not start: the message that it was starting goes, and the refusal is said.
    void write().then((ok) => ok || unsay(starting_));
    next(was, before, there);
  }
  const take = () =>
    goes_(byOne ? count(going.length, 'single song') : group?.kind === 'kept' ? name : (group?.title ?? name), () => {
      const them = goesNow === 1 ? 'its' : 'their';
      if (byOne) return writeGroups(pid, row.folder, { songs: going, way, mark: open === SONGS ? singles?.mark : group?.mark }, `${count(going.length, 'single song')} on ${them} way`, count(going.length, 'single song'));
      const title = group?.kind === 'kept' ? name : group?.title;
      return writeGroups(pid, row.folder, { rows: [{ key: open, mark: group?.mark }] }, `${title}: ${count(goesNow, 'track')} on ${them} way`, title ?? name);
    });
  const takeWhole = () => goes_(whole.length === 1 ? called(whole[0]) : count(whole.length, 'album'), () => writeGroups(pid, row.folder, { rows: whole.map((p) => ({ key: p.key, mark: p.mark })) }, `${count(whole.length, 'album')} on ${whole.length === 1 ? 'its' : 'their'} way`, whole.length === 1 ? called(whole[0]) : count(whole.length, 'album')));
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
    if (unknown) return vfault ? 'Its tracks couldn’t be read yet.' : 'Its tracks are being looked up.';
    if (group.kind === 'home') return `They go into ${group.folder}.${next_}`;
    if (group.kind === 'kept') return `Players show it as one album by Various Artists, called “${name}”.`;
    const second = group.second ? ` ${count(group.second, 'second copy', 'second copies')} ${group.second === 1 ? 'stays' : 'stay'} where ${group.second === 1 ? 'it is' : 'they are'}.` : '';
    return `${missing ? `${count(missing, 'track')} ${missing === 1 ? 'stays' : 'stay'} missing.` : 'The album is complete.'}${second}${next_}`;
  });

  const left = $derived(toGo(loose));
  const beside = $derived.by(() => {
    /** @type {[number | undefined, string][]} */
    const parts_ = [[loose.went, done], [going_, 'starting…'], [loose.on, 'on their way'], [loose.already, 'in Library already'], [loose.twice, loose.twice === 1 ? 'second copy, stays' : 'second copies, stay'], [loose.aside, 'damaged, set aside'], [loose.left, 'left where they are'], [row.unread.length, 'can’t be read']];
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

{#snippet line(/** @type {import('../../lib/mixed.svelte.js').Came} */ c, /** @type {boolean} */ alone)}
  <div class="mx-line" title={c.to ? `${titled(c)} went to ${c.to}` : undefined}>
    <b>{titled(c)}</b>
    <span>{c.went < c.asked ? `${c.went.toLocaleString('en-GB')} of ${count(c.asked, 'file')}` : count(c.asked, 'file')}</span>
    {#if c.to && alike(c)}<small>In {c.to}</small>{/if}
    {#if c.why}<small class="mx-why">{c.why}</small>{/if}
    {#if alone && c.went && c.to && c.kind !== 'songs'}<button type="button" class="cq-btn cq-btn--ghost" aria-label="Undo {titled(c)}{alike(c) && c.to ? `, in ${c.to}` : ''}" disabled={undoing.list.includes(undoKey(c.job, undoBody(row.folder, into, c)))} onclick={() => takeBack(c.job, titled(c), undoBody(row.folder, into, c))}>Undo</button>{/if}
  </div>
{/snippet}

{#snippet progress()}
  {#if onWay.length}
    <div class="mx-of"><h2>{onWay.length === 1 ? 'On its way' : 'On their way'}</h2></div>
    {#each onWay as w (w.id)}
      <div class="mx-way-line">
        {#if w.paused}<b>{w.title}</b>{:else}<Asking what={w.title} compact />{/if}
        <small>{count(w.files, 'file')} · {w.says}</small>
        {#if w.paused && w.job}<button type="button" class="cq-btn cq-btn--ghost" disabled={pressed.ids.includes(w.job.id)} onclick={() => w.job && void jobAct(w.job, 'resume')}>Resume</button>{/if}
      </div>
    {/each}
  {/if}
  {#if faulty.length}
    <div class="mx-of"><h2>Not {done}</h2></div>
    <p class="mx-why-all">{faulty.length === 1 ? 'One of them wasn’t' : `${faulty.length} of them weren’t`} {done} whole</p>
    <div class="mx-came">{#each faulty as c (`${c.job}-${c.key}`)}{@render line(c, true)}{/each}</div>
  {/if}
  {#if good.length}
    <div class="mx-of"><h2>{done.charAt(0).toUpperCase() + done.slice(1)}</h2><button type="button" class="cq-btn cq-btn--quiet" aria-expanded={showCame} onclick={() => (cameOpen = !showCame)}>{showCame ? 'Hide' : `Show ${good.length}`}</button></div>
    {#if showCame}
      {#each jobs as j (j.job)}
        <div class="mx-came">
          {#each j.lines as c (c.key)}{@render line(c, j.back.length > 1)}{/each}
          {#if j.back.length}<button type="button" class="cq-btn cq-btn--ghost" disabled={undoing.list.includes(undoKey(j.job, undoBody(row.folder, into)))} onclick={() => takeBack(j.job, j.back.length > 1 ? `These ${count(j.back.length, 'album')}` : titled(j.back[0]), undoBody(row.folder, into), j.back.length > 1)}>{undoLabel(j.back.length)}</button>{/if}
        </div>
      {/each}
    {/if}
  {/if}
{/snippet}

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
        {#if loose.went}<div class="mx-hide"><Toggle checked={hide} label="Hide what is {done}" onChange={hiding} /><span>Hide {loose.went.toLocaleString('en-GB')} {done}</span></div>{/if}
        {#if listed}
          <ul>
            {#each listed.slice(0, cap) as f (f.file)}
              <li><code>{f.file}</code><span>{what(f)}{#if f.kind === 'left'}<button type="button" class="cq-btn cq-btn--ghost" disabled={anything} onclick={() => press(() => tell(pid, { files: [f.file], as: null }), FOLDER)}>List it again</button>{/if}</span></li>
            {/each}
          </ul>
          {#if listed.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 1000)}>Show {listed.length - cap > 1000 ? '1,000 more' : 'all'} of {listed.length.toLocaleString('en-GB')}</button>{/if}
        {:else}<p class="cq-hint" role="status">Reading the folder…</p>{/if}
        <div class="mx-acts">
          {#if !loose.went && !loose.on}
            {#if !kept}<button type="button" class="cq-btn cq-btn--quiet" disabled={anything} onclick={() => press(() => tell(pid, { together: true }, `${name} stays together`, { together: false }), FOLDER)}>Keep the folder together</button>{/if}
            <button type="button" class="cq-btn cq-btn--quiet" disabled={anything} onclick={oneAlbum}>It is one album</button>
          {/if}
          {#if keys.length || loose.left}<button type="button" class="cq-btn cq-btn--quiet" disabled={anything} onclick={() => press(() => tell(pid, { again: true }, 'What you chose here is forgotten', { back: true }), FOLDER)}>Start this folder again</button>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={edit}>Edit</button>
        </div>
        <p class="cq-hint">Start this folder again forgets what you chose in it. What was {done} stays {done}.</p>
      </section>
    {/if}
  {/if}

  {#if !keys.length}
    <div class="cq-empty">
      <h2 class="cq-h2">{going_ ? 'The last of it is starting' : loose.on ? 'The last of it is on its way' : `Nothing is left to do in ${name}`}</h2>
      <p class="cq-sub">{going_ ? 'It is on its way in a moment. Progress in Jobs.' : loose.on ? 'It stays here until that is done. Progress in Jobs.' : came.length ? `${beside ? `${beside}. ` : ''}What was ${done} can still be put back below.` : 'The folder is gone from Identify.'}</p>
      {#if onWay.length || came.length}<div class="mx-last">{@render progress()}</div>{/if}
      <button type="button" class="cq-btn cq-btn--primary" onclick={close}>Back to Identify</button>
    </div>
  {:else}
    <div class="mx-two">
      {#if !narrow || !open}
        <nav aria-label="What is in the folder">
          {#if whole.length}
            <div class="mx-of"><h2>Complete albums</h2><button type="button" class="cq-btn cq-btn--quiet" disabled={settling || waiting.includes(FOLDER) || whole.some((p) => waiting.includes(p.key))} onclick={takeWhole}>{whole.length > 1 ? `${act} all ${whole.length.toLocaleString('en-GB')}` : `${act} it`}</button></div>
            {#each whole as p (p.key)}{@render item(p.key, called(p), `${p.has} of ${p.of}`, small(p), true, p.fault)}{/each}
          {/if}
          {#if rest.length || loose.loose}<div class="mx-of"><h2>{whole.length ? 'The rest' : 'To look at'}</h2></div>{/if}
          {#each rest as p (p.key)}{@render item(p.key, called(p), ['own', 'home', 'kept'].includes(p.kind) ? count(p.has, p.kind === 'home' ? 'track' : 'song') : `${p.has} of ${p.of}`, small(p), false, p.fault)}{/each}
          {#if loose.loose}{@render item(SONGS, 'Single songs', count(loose.loose.files, 'song'), loose.loose.look ? `${loose.loose.look.toLocaleString('en-GB')} to look at` : 'On no album in this folder', false, loose.loose.fault)}{/if}
          {@render progress()}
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
            {#key open}<MixedAlbum {pid} {library} folder={row.folder} {name} {group} {busy} {titleOf} {change} {single} {collection} {act} along={!!goes} {press} {vfault} retry={() => versions(open)} changed={() => read(open)} />{/key}
          {:else}<Asking what={open === SONGS || kept ? 'Reading the songs…' : 'Opening it…'} slow="" />{/if}
          <footer>
            <p>{#if busy}<Asking what="Looking it up…" />{:else}{says}{/if}</p>
            <button type="button" class="cq-btn cq-btn--quiet" disabled={busy || settling || !inIt} onclick={leave}>Leave {inIt === 1 ? 'it' : `all ${inIt.toLocaleString('en-GB')}`} here</button>
            <button type="button" class="cq-btn cq-btn--primary" disabled={busy || settling || !!fault || !goesNow || unknown} onclick={take}><span class="mx-label">{act} {count(goesNow, byOne ? 'song' : 'file')}{#if group?.title && !byOne}{' '}<span class="mx-as">{group.kind === 'home' ? 'into' : 'as'} {group.title}</span>{/if}</span></button>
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
  .mx-way-line { display: grid; gap: 2px; padding: 8px 14px; border-radius: var(--r-lg); border: 1px dashed var(--line-strong); }
  .mx-way-line small { margin: 0; }
  .mx-came { display: flex; flex-direction: column; gap: 8px; padding: 10px 14px; border-radius: var(--r-lg); border: 1px solid var(--line); }
  .mx-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 12px; }
  .mx-line b { overflow-wrap: anywhere; }
  .mx-line small, .mx-line .cq-btn { grid-column: 1 / -1; margin: 0; justify-self: start; }
  .mx .mx-came .mx-why { color: var(--accent-warn); }
  .mx-came .cq-btn { align-self: flex-start; }
  .mx-why-all { margin: 0; padding-left: 4px; font-size: 15px; color: var(--accent-warn); }
  .mx-last { display: grid; gap: 8px; text-align: left; width: min(100%, 420px); }
  .mx-hide { display: flex; align-items: center; gap: 12px; min-height: 44px; }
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
  /* One label in one piece, so the only gap before "as" is the space in the text. */
  .mx-as { display: inline-block; vertical-align: bottom; max-width: 340px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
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
