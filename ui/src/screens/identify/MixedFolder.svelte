<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A folder of loose tracks in Identify (decision 0129), as drawn in the clickable mock-up of
     29 December 2026: the folder's name over a row for each album among its songs, with the
     folder's own file names beside the release's tracks, and one for its single songs. What is
     copied or left out is listed no longer; Undo brings it back. "Show the folder" lists every
     file as it lies there, and what it was taken for. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { failed, sentence } from '../../lib/toast.svelte.js';
  import { region } from '../../lib/matching.svelte.js';
  import { again, rowsUnder, tell, writeRows } from '../../lib/mixed.svelte.js';

  /** @typedef {import('../../lib/folders.svelte.js').FolderRow} FolderRow */
  /** @typedef {import('../../lib/mixed.svelte.js').Pile} Pile */
  /** @typedef {import('../../lib/mixed.svelte.js').Way} Way */
  /** @typedef {{ file: string, title: string | null, artist: string | null, album: string | null, found?: boolean, asis?: boolean, stray?: boolean, score?: number | null, to?: { albums?: string | null, artist?: string | null } }} Song */
  /** @typedef {{ release: string, has: number, of: number, date: string, country: string, media: string, says: string }} Card */
  /** @typedef {{ disc: number, track: number, title: string, artist: string, file: string | null, twice: string[] }} Track */
  /** @typedef {{ key: string, kind: string, title: string, artist: string, year: number | null, release?: string, cards: Card[], tracks: Track[], songs: Song[] }} Album */
  /** @typedef {{ way: Way, name: string, songs: Song[], look: Song[] }} Singles */
  /** A song MusicBrainz has by the names typed.
   * @typedef {{ recording: string, title: string, artist: string, says: string, length: number | null, album: string, year: number | null }} Hit */
  /** goes: how its songs go into the library from the folder they are in, if that is another one's.
   *  @type {{ row: FolderRow, chip: string, name: string, goes: 'copy' | 'move' | null, changed: string, identify: () => void, oneAlbum: () => void, edit: () => void }} */
  let { row, chip, name, goes, changed, identify, oneAlbum, edit } = $props();

  const LOOSE = 'loose';
  const STEP = 200;
  const pid = $derived(/** @type {number} */ (row.proposal));
  const at = $derived(`/api/proposals/${pid}/sort`);
  const under = $derived(rowsUnder(row.loose, chip));
  const act = $derived(goes === 'move' ? 'Move' : goes === 'copy' ? 'Copy' : 'Use');
  const done = $derived(goes === 'move' ? 'moved' : goes === 'copy' ? 'copied' : 'written');
  const here = $derived(row.folder || name);

  /** @param {number} n @param {string} one */
  const count = (n, one) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : one + 's'}`;
  /** @param {string[]} names @param {number} all */
  const listed = (names, all) => `${names.map((n) => n.split('/').pop()).join(', ')}${all > names.length ? ` and ${(all - names.length).toLocaleString('en-GB')} more` : ''}`;
  const says = $derived.by(() => {
    const l = row.loose ?? {};
    /** @type {[number | undefined, string][]} */
    const parts = [[l.went, done], [l.on, 'on their way'], [l.already, 'in Library already'], [l.twice, l.twice === 1 ? 'second copy, stays' : 'second copies, stay'], [l.aside, 'damaged, set aside'], [l.left, 'left out'], [row.unread.length, 'can’t be read']];
    return [here, count(row.files, 'file'), ...parts.filter(([n]) => n).map(([n, what]) => `${n?.toLocaleString('en-GB')} ${what}`)].join(' · ');
  });

  /** The row open, what it holds, and why that couldn't be read. */
  let open = $state('');
  let whole = $state(false);
  let album = $state.raw(/** @type {Album | null} */ (null));
  let singles = $state.raw(/** @type {Singles | null} */ (null));
  let files = $state.raw(/** @type {{ file: string, kind: string, title: string }[] | null} */ (null));
  let fault = $state('');
  /** What was pressed and isn't done yet: a row by its key, so that others can be pressed meanwhile. @type {string[]} */
  let pressed = $state([]);
  const busy = $derived(pressed.includes(''));
  /** Whether an album asked about is taken for single songs. */
  let apart = $state(false);
  let way = $state(/** @type {Way} */ ('albums'));
  /** Songs not to go with the others. @type {string[]} */
  let off = $state([]);
  let cap = $state(STEP);
  /** The file a song is looked for, by what, and what came. @type {{ file: string, title: string, artist: string, busy: boolean, songs: Hit[] | null, fault: string } | null} */
  let finding = $state(null);
  let asked = 0;

  /** @param {string} which @param {string} [release] */
  async function read(which, release) {
    const mine = (asked += 1);
    const result = await api(`${at}?row=${encodeURIComponent(which)}${release ? `&release=${encodeURIComponent(release)}` : ''}`);
    if (mine !== asked || (which !== open && which !== 'files')) return;
    if (!isOk(result.status)) {
      fault = sentence(result, 'What it holds couldn’t be read. Close it and try again.');
      return;
    }
    fault = '';
    if (which === LOOSE) {
      if (!singles) way = result.data.way;
      singles = /** @type {Singles} */ (result.data);
    } else album = /** @type {Album} */ (result.data);
  }
  async function readFiles() {
    const result = await api(`${at}?row=files`);
    if (isOk(result.status)) files = result.data.files;
    else failed(result, 'The folder couldn’t be read');
  }
  /** @param {string} which */
  function toggle(which) {
    open = open === which ? '' : which;
    [album, singles, fault, apart, off, cap, finding] = [null, null, '', false, [], STEP, null];
    if (open) void read(open);
  }
  // What is open is read again once the folder is another: some of it went, or a song was named.
  const mark = $derived(JSON.stringify(row.loose));
  let seen = untrack(() => mark);
  $effect(() => {
    if (mark === seen) return;
    seen = mark;
    untrack(() => {
      if (whole) void readFiles();
      if (!open) return;
      const there = open === LOOSE ? row.loose?.loose : row.loose?.piles?.some((p) => p.key === open);
      if (there) void read(open, album?.release);
      else open = '';
    });
  });

  /** @param {() => Promise<unknown>} what @param {string} [key] */
  async function press(what, key = '') {
    if (pressed.includes(key)) return;
    pressed = [...pressed, key];
    try {
      await what();
    } finally {
      pressed = pressed.filter((k) => k !== key);
    }
  }
  /** What a row is called. @param {Pile} p */
  const called = (p) => (p.kind === 'kept' ? name : (p.title ?? ''));
  /** @param {Pile} p @param {string} [release] */
  const take = (p, release) =>
    press(() => writeRows(pid, { rows: [{ key: p.key, ...(release ? { release } : {}) }] }, `${called(p)}: ${count(p.kind === 'home' || p.kind === 'kept' ? p.files : p.has, 'track')} on ${p.has === 1 ? 'its' : 'their'} way`), p.key);
  /** @param {string[]} songs @param {Way} [how] */
  const takeSongs = (songs, how) => press(() => writeRows(pid, { songs, ...(how ? { way: how } : {}) }, `${count(songs.length, 'loose track')} on ${songs.length === 1 ? 'its' : 'their'} way`));
  /** The recognised ones, from the closed row: read first, as the row only counts them. */
  const takeReady = () =>
    press(async () => {
      const result = await api(`${at}?row=${LOOSE}`);
      if (!isOk(result.status)) return failed(result, 'Nothing was written');
      const songs = result.data.songs.map((/** @type {Song} */ s) => s.file);
      await writeRows(pid, { songs }, `${count(songs.length, 'loose track')} on ${songs.length === 1 ? 'its' : 'their'} way`);
    }, LOOSE);
  /** @param {string} key @param {string} title @param {number} n */
  const breakUp = (key, title, n) => press(() => tell(pid, { album: key }, `${count(n, 'track')} of ${title} ${n === 1 ? 'is a loose track' : 'are loose tracks'} now`, { album: key, loose: false }));
  /** @param {string[]} of @param {'right' | 'asis' | 'left' | null} as @param {string} [what] */
  const sayOf = (of, as, what) => press(() => tell(pid, { files: of, as }, what, what ? { files: of, as: null } : undefined));
  const together = (/** @type {boolean} */ on) => press(() => tell(pid, { together: on }, on ? `${name} stays together` : '', on ? { together: false } : undefined));

  /** @param {Card} c */
  const cardSays = (c) => [c.says ? c.says.charAt(0).toUpperCase() + c.says.slice(1) : '', region(c.country), c.date === '9999' ? '' : c.date.slice(0, 4), c.media].filter(Boolean).join(' · ') || 'Release of an unknown date';
  /** @param {Song | Track} s */
  const song = (s) => [s.title, s.artist].filter(Boolean).join(' · ');
  const discs = $derived(album?.tracks.some((t) => t.disc > 1) ?? false);
  const by = $derived(album?.artist ?? '');
  /** Where a single song goes. @param {Song} s */
  function to(s) {
    if (s.asis) return 'as it is, with the tags it has';
    if (way === 'together') return goes ? `into the collection “${singles?.name ?? name}”` : 'stays here, as part of one collection';
    const path = s.to?.[way];
    return path ? `into ${path.split('/').slice(0, -1).join(' / ')}` : 'where it is, with new tags';
  }
  const going = $derived((singles?.songs ?? []).filter((s) => !off.includes(s.file)).map((s) => s.file));

  /** A song to look for, by what the file's name says. @param {string} file */
  function look(file) {
    if (finding?.file === file) return void (finding = null);
    const words = (file.split('/').pop() ?? file).replace(/\.[^.]+$/, '').replace(/^\d{1,3}[\s._-]+/, '').replace(/_/g, ' ');
    const cut = words.indexOf(' - ');
    finding = { file, title: (cut < 0 ? words : words.slice(cut + 3)).trim(), artist: cut < 0 ? '' : words.slice(0, cut).trim(), busy: false, songs: null, fault: '' };
  }
  async function search() {
    if (!finding || finding.busy) return;
    const mine = finding;
    finding = { ...mine, busy: true, songs: null, fault: '' };
    const result = await api(`${at}/songs`, { file: mine.file, title: mine.title, artist: mine.artist });
    if (finding?.file !== mine.file) return;
    finding = isOk(result.status) ? { ...finding, busy: false, songs: result.data.songs } : { ...finding, busy: false, fault: sentence(result, 'MusicBrainz couldn’t be asked. Try again.') };
  }
  /** Which song a file is; null takes that back. @param {string} file @param {string | null} recording */
  const nameSong = (file, recording) =>
    press(async () => {
      const result = await api(`${at}/song`, { file, recording });
      if (!isOk(result.status)) {
        const why = sentence(result, 'That song couldn’t be read. Try again.');
        if (finding?.file === file) finding = { ...finding, fault: why };
        else failed(result, 'That wasn’t kept');
        return;
      }
      finding = null;
      await again();
    });

  const KINDS = /** @type {Record<string, [string, string]>} */ ({
    album: ['', 'sure'], home: ['', 'sure'], kept: ['kept together', 'sure'], ask: ['', 'pick'], loose: ['loose track', LOOSE], look: ['to look at', LOOSE],
    twice: ['a second copy', ''], already: ['in Library already', ''], left: ['left out', ''], aside: ['damaged, set aside', ''], on: ['on its way', ''], unread: ['can’t be read', ''], new: ['not looked at yet', ''],
  });
  /** @param {{ kind: string, title: string }} f */
  const what = (f) => (f.kind === 'went' ? done : f.kind === 'twice' && f.title ? `${f.title}, a second copy` : f.title || (KINDS[f.kind]?.[0] ?? ''));
  const ICON = {
    sure: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.6 2.6L16.2 9"/>',
    pick: '<path d="M9.2 9.2a2.9 2.9 0 1 1 4 2.7c-.8.4-1.2.9-1.2 1.9"/><path d="M12 17.2v.1"/>',
    loose: '<circle cx="7" cy="8" r="3.2"/><circle cx="17" cy="7" r="3.2"/><circle cx="8.5" cy="17" r="3.2"/><circle cx="17.5" cy="16.5" r="3.2"/>',
  };
</script>

{#snippet head(/** @type {'sure' | 'pick' | 'loose'} */ icon, /** @type {string} */ files, /** @type {string} */ names)}
  <span class="mx-ico" aria-hidden="true"><svg viewBox="0 0 24 24">{@html ICON[icon]}</svg></span>
  <div class="mx-files"><strong>{files}</strong><small>{names}</small></div>
{/snippet}

<div class="mx" id="mixed-{pid}">
  <div class="mx-fold">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" /></svg>
    <div><strong>{name}</strong><small>{says}</small>{#if row.error}<small class="mx-fault">Not {done}: {row.error}</small>{/if}{#if changed}<small class="mx-fault">{changed}</small>{/if}{#if row.loose?.taken}<small>{row.loose.taken === 1 ? 'One stayed, as a file of its name is there already' : `${row.loose.taken} stayed, as files of their names are there already`}</small>{/if}</div>
    <div class="mx-acts">
      {#if changed}<button type="button" class="cq-btn cq-btn--quiet" onclick={identify}>Identify again</button>{/if}
      <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={whole} onclick={() => ((whole = !whole), (files = null), whole && void readFiles())}>{whole ? 'Hide the folder' : 'Show the folder'}</button>
    </div>
  </div>
  {#if whole}
    <div class="mx-whole">
      {#if files}
        <ul class="mx-tree">
          {#each files.slice(0, cap) as f (f.file)}
            <li><code>{f.file}</code><span class="is-{KINDS[f.kind]?.[1] || 'none'}">{what(f)}{#if f.kind === 'left'}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => sayOf([f.file], null)}>List it again</button>{/if}</span></li>
          {/each}
        </ul>
        {#if files.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap = files?.length ?? cap)}>Show all {files.length.toLocaleString('en-GB')}</button>{/if}
      {:else}<p class="cq-hint" role="status">Reading the folder…</p>{/if}
      <div class="mx-acts">
        {#if !row.loose?.went && !row.loose?.on && row.loose?.piles?.[0]?.kind !== 'kept'}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => together(true)}>Keep the folder together</button>{/if}
        {#if !row.loose?.went && !row.loose?.on}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={oneAlbum}>It is one album</button>{/if}
        {#each row.loose?.broken ?? [] as b (b.key)}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => press(() => tell(pid, { album: b.key, loose: false }))}>{b.title} is an album</button>{/each}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={edit}>Edit</button>
      </div>
      {#if !row.loose?.went}<p class="cq-hint">Kept together, it is one collection called “{name}”, such as a mix you made. Players show it as one album by Various Artists.</p>{/if}
    </div>
  {/if}

  {#each under.piles as p (p.key)}
    {@const on = open === p.key}
    {@const ask = p.kind === 'ask'}
    <div class="id-row mx-row {on ? 'is-open' : ''} is-{ask ? 'pick' : 'sure'}" id="mixed-{pid}-{p.key}">
      <div class="mx-main">
        {@render head(ask ? 'pick' : 'sure', count(p.files, 'file'), listed(p.names, p.files))}
        <div>
          <span class="mx-st">{ask ? 'Pick a release' : p.kind === 'kept' ? 'Kept together' : p.kind === 'home' ? 'Missing from an album in Library' : `Match found · ${p.has} of ${count(p.of, 'track')}`}</span>
          <span class="mx-is"
            ><b>{called(p)}</b>{#if p.kind === 'kept'}, one collection{:else if ask}, {p.type ? `${p.type === 'Compilation' ? 'a compilation' : p.type.toLowerCase()}, ${p.has} of ${count(p.of, 'track')}` : `${p.has} of its ${count(p.of, 'track')}`}, or loose tracks?{:else}{[p.artist, p.year].filter(Boolean).map((x) => ` · ${x}`).join('')}{/if}</span
          >
          {#if p.twice > 0}<small>{p.twice === 1 ? 'One second copy stays' : `${p.twice.toLocaleString('en-GB')} second copies stay`}</small>{/if}
          {#if p.fault}<small class="mx-fault">Not {done}: {p.fault}</small>{/if}
        </div>
        <div class="mx-acts">
          {#if p.kind === 'kept'}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => together(false)}>Undo</button>{:else}<button type="button" class="cq-btn cq-btn--quiet" aria-expanded={on} aria-label="{on ? 'Close' : ask ? 'Choose' : 'Look'}: {called(p)}" onclick={() => toggle(p.key)}>{on ? 'Close' : ask ? 'Choose' : 'Look'}</button>{/if}
          {#if !ask && !on}<button type="button" class="cq-btn cq-btn--primary" disabled={pressed.includes(p.key)} aria-label="{act}: {called(p)}" onclick={() => take(p)}>{act}</button>{/if}
        </div>
      </div>
      {#if on}
        <div class="mx-body">
          {#if fault}<p class="cq-fielderr" role="alert">{fault}</p>
          {:else if !album}<p class="cq-hint" role="status">Reading its tracks…</p>
          {:else}
            {@const a = album}
            {#if p.kind !== 'home'}<strong class="mx-sub">{ask ? `What are these ${count(p.files, 'file')}?` : a.cards.length > 1 ? 'Releases it could be' : 'The release it is'}</strong>{/if}
            <div class="mx-pick {p.kind === 'home' ? 'is-plain' : ''}">
              {#if p.kind !== 'home'}
                <div class="mx-cards" role="radiogroup" aria-label="Releases it could be">
                  {#each a.cards.slice(0, cap === STEP ? 5 : a.cards.length) as c (c.release)}
                    {@const mine = !apart && c.release === a.release}
                    <button type="button" class="mx-card {mine ? 'is-on' : ''}" role="radio" aria-checked={mine} onclick={() => ((apart = false), c.release !== a.release && void read(p.key, c.release))}><b>{c.has} of {c.of}</b><strong>{a.title}</strong><span>{cardSays(c)}</span></button>
                  {/each}
                  {#if a.cards.length > 5 && cap === STEP}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 1)}>Show all {a.cards.length} releases</button>{/if}
                  {#if ask}<button type="button" class="mx-card {apart ? 'is-on' : ''}" role="radio" aria-checked={apart} onclick={() => (apart = true)}><b>{a.songs.length}</b><strong>Loose tracks</strong><span>{p.type ? 'Each from its artist’s own album' : `Not enough of ${a.title} for an album`}</span></button>{/if}
                </div>
              {/if}
              <div class="mx-tab">
                <div><i>{apart ? '' : '#'}</i><span>Track</span><span>Your file in {here}</span></div>
                {#if apart}
                  {#each a.songs as s (s.file)}<div><i></i><div>{song(s)}{#if s.album}<small>from {s.album}</small>{/if}</div><code>{s.file}</code></div>{/each}
                {:else}
                  {#each a.tracks as t (t.track ? `${t.disc}-${t.track}` : t.file)}
                    <div class={t.file ? '' : 'is-miss'}><i>{!t.track ? '' : discs ? `${t.disc}-${t.track}` : t.track}</i><div>{!t.track ? 'Fits no track, and stays' : t.artist && t.artist !== by ? song(t) : t.title}</div><div><code>{t.file ?? 'no file'}</code>{#each t.twice as f (f)}<small>{f} is a second copy, and stays</small>{/each}</div></div>
                  {/each}
                {/if}
              </div>
            </div>
            <div class="mx-acts">
              {#if apart}<button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={() => breakUp(p.key, a.title, a.songs.length)}>Put them with the loose tracks</button>
              {:else}
                <button type="button" class="cq-btn cq-btn--primary" disabled={pressed.includes(p.key)} onclick={() => take(p, a.release)}>{p.kind === 'home' ? `${act} into ${a.title}` : `${act} as ${a.title}`}</button>
                {#if !ask && p.kind !== 'home'}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => breakUp(p.key, a.title, a.songs.length)}>They are loose tracks</button>{/if}
                <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => press(() => tell(pid, { row: p.key, as: 'left' }, `${called(p)}: ${count(p.files, 'file')} left out`))}>Leave out</button>
              {/if}
            </div>
          {/if}
        </div>
      {/if}
    </div>
  {/each}

  {#if under.loose}
    {@const l = under.loose}
    {@const on = open === LOOSE}
    <div class="id-row mx-row {on ? 'is-open' : ''} is-loose" id="mixed-{pid}-loose">
      <div class="mx-main">
        {@render head(LOOSE, count(l.files, 'loose track'), listed(l.names, l.files))}
        <div>
          <span class="mx-st">Loose tracks</span>
          <span class="mx-is">{[l.ready ? `${l.ready.toLocaleString('en-GB')} recognised` : '', l.look ? `${l.look.toLocaleString('en-GB')} to look at` : ''].filter(Boolean).join(' · ')}</span>
          {#if l.fault}<small class="mx-fault">Not {done}: {l.fault}</small>{/if}
        </div>
        <div class="mx-acts">
          <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={on} aria-label="{on ? 'Close' : 'Look'}: loose tracks of {name}" onclick={() => toggle(LOOSE)}>{on ? 'Close' : 'Look'}</button>
          {#if l.ready && !on}<button type="button" class="cq-btn cq-btn--primary" disabled={pressed.includes(LOOSE)} aria-label="{act} {l.ready.toLocaleString('en-GB')}: loose tracks of {name}" onclick={takeReady}>{act} {l.ready.toLocaleString('en-GB')}</button>{/if}
        </div>
      </div>
      {#if on}
        <div class="mx-body">
          {#if fault}<p class="cq-fielderr" role="alert">{fault}</p>
          {:else if !singles}<p class="cq-hint" role="status">Reading the songs…</p>
          {:else}
            {#if singles.songs.length}
              <label class="mx-way"
                ><span>{goes ? `${act} them` : 'They go'}</span>
                <select class="cq-input" bind:value={way}><option value="albums">into their own albums</option><option value="artist">into one folder for each artist</option><option value="together">into one collection</option></select></label
              >
              <div class="mx-songs">
                {#each singles.songs.slice(0, cap) as s (s.file)}
                  {@const yes = !off.includes(s.file)}
                  <div class="mx-song">
                    <button type="button" class="mx-ck" role="checkbox" aria-checked={yes} aria-label={s.file} onclick={() => (off = yes ? [...off, s.file] : off.filter((f) => f !== s.file))}><i class={yes ? 'is-on' : ''} aria-hidden="true">{yes ? '✓' : ''}</i></button>
                    <code>{s.file}</code>
                    <div>{s.asis ? 'Not recognised' : song(s)}<small>{to(s)}</small></div>
                    <div class="mx-acts">{#if s.asis}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => sayOf([s.file], null)}>Undo</button>{:else if s.found}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => nameSong(s.file, null)}>It isn’t that</button>{/if}</div>
                  </div>
                {/each}
              </div>
              {#if singles.songs.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += STEP)}>Show {Math.min(STEP, singles.songs.length - cap)} more of {singles.songs.length.toLocaleString('en-GB')}</button>{/if}
              <div class="mx-acts"><button type="button" class="cq-btn cq-btn--primary" disabled={busy || !going.length} onclick={() => takeSongs(going, way)}>{going.length ? `${act} ${count(going.length, 'track')}` : act}</button><button type="button" class="cq-btn cq-btn--ghost" disabled={busy || !going.length} onclick={() => sayOf(going, 'left', `${count(going.length, 'track')} left out`)}>Leave {going.length === 1 ? 'it' : 'them'} out</button></div>
            {/if}
            {#if singles.look.length}
              {@const all = singles.look.map((s) => s.file)}
              <strong class="mx-sub">{all.length === 1 ? 'Not sure about this one' : `Not sure about these ${all.length.toLocaleString('en-GB')}`}</strong>
              <div class="mx-songs">
                {#each singles.look.slice(0, cap) as s (s.file)}
                  <div class="mx-song">
                    <span class="mx-q" aria-hidden="true">?</span>
                    <code>{s.file}</code>
                    <div>{s.stray ? song(s) : s.title ? `Is it ${song(s)}?` : 'Not recognised'}<small>{s.stray ? `It fits no track of ${s.album ?? 'its album'}` : s.title ? `Its sound fits by ${s.score}%` : 'Neither its sound nor its name is known'}</small></div>
                    <div class="mx-acts">
                      {#if s.title && !s.stray}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => sayOf([s.file], 'right')}>Yes</button>{/if}
                      <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={finding?.file === s.file} disabled={busy} onclick={() => look(s.file)}>Find…</button>
                      {#if goes}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => sayOf([s.file], 'asis')}>{act} as it is</button>{/if}
                      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => sayOf([s.file], 'left', `${s.file} is left out`)}>Leave out</button>
                    </div>
                    {#if finding?.file === s.file}
                      <form class="mx-find" onsubmit={(event) => (event.preventDefault(), search())}>
                        <input class="cq-input" aria-label="Title" placeholder="Title" maxlength="300" bind:value={finding.title} />
                        <input class="cq-input" aria-label="Artist" placeholder="Artist" maxlength="300" bind:value={finding.artist} />
                        <button type="submit" class="cq-btn cq-btn--primary" disabled={finding.busy || busy || !finding.title.trim()}>{finding.busy ? 'Looking…' : 'Find'}</button>
                        {#each finding.songs ?? [] as hit (hit.recording)}
                          <div class="mx-hit"><div>{hit.title} · {hit.artist}<small>{[`from ${hit.album}${hit.year ? ` (${hit.year})` : ''}`, hit.length ? `${Math.floor(hit.length / 60)}:${String(hit.length % 60).padStart(2, '0')}` : '', hit.says].filter(Boolean).join(' · ')}</small></div><button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => nameSong(s.file, hit.recording)}>That’s it</button></div>
                        {/each}
                        {#if finding.songs && !finding.songs.length}<p class="cq-hint" role="status">MusicBrainz has no song by that name. {finding.artist.trim() ? 'Check how both are spelled.' : 'Type the artist too.'}</p>{/if}
                        {#if finding.fault}<p class="cq-fielderr" role="alert">{finding.fault}</p>{/if}
                      </form>
                    {/if}
                  </div>
                {/each}
              </div>
              {#if all.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += STEP)}>Show {Math.min(STEP, all.length - cap)} more of {all.length.toLocaleString('en-GB')}</button>{/if}
              <div class="mx-acts">
                <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => sayOf(all, 'left', `${count(all.length, 'track')} left out`)}>{all.length === 1 ? 'Leave it out' : `Leave these ${all.length.toLocaleString('en-GB')} out`}</button>
                {#if goes && all.length > 1}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => sayOf(all, 'asis')}>{act} them all as they are</button>{/if}
                <span class="cq-hint">Left out, they stay in the folder, and nothing more is asked about them.</span>
              </div>
            {/if}
          {/if}
        </div>
      {/if}
    </div>
  {/if}
</div>

<style>
  .mx { border-bottom: 1px solid var(--line); }
  .mx small { display: block; font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .mx code { font: 14px var(--font-mono); color: var(--ink-body); overflow-wrap: anywhere; }
  .mx-fold { display: grid; grid-template-columns: 22px minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 10px 16px; background: var(--fill-raised); }
  .mx-fold > svg { width: 22px; height: 22px; fill: none; stroke: var(--ink-quiet); stroke-width: 1.8; stroke-linejoin: round; }
  .mx-fold strong { font-size: 17px; overflow-wrap: anywhere; }
  .mx-fold small { font: 13px/1.5 var(--font-mono); }
  .mx .mx-fault { font: 14px/1.5 var(--font-ui); color: var(--accent-warn); }
  .mx-acts { display: flex; flex-wrap: wrap; gap: 8px 10px; align-items: center; }
  .mx-acts .cq-btn { min-height: 42px; padding: 0 14px; font-size: 15px; }
  .mx-whole { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; padding: 10px 16px 14px 50px; border-top: 1px solid var(--line); }
  .mx-whole .cq-hint { margin: 0; }
  .mx-tree { columns: 2; column-gap: 28px; width: 100%; margin: 0; padding: 0; list-style: none; }
  .mx-tree li { break-inside: avoid; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--line-faint); font-size: 14px; }
  .mx-tree span { max-width: 240px; text-align: right; font-weight: 700; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .mx-tree .is-sure { color: #7ed6bc; }
  .mx-tree .is-pick { color: #e0a758; }
  .mx-tree .is-loose { color: #a9d4e8; }
  .mx-row { --st: #7ed6bc; border-top: 1px solid var(--line); }
  .mx-row.is-pick { --st: #e0a758; }
  .mx-row.is-loose { --st: #a9d4e8; }
  .mx-row.is-open { background: color-mix(in srgb, var(--st) 6%, transparent); }
  .mx-main { display: grid; grid-template-columns: 34px minmax(0, 1fr) minmax(0, 1.1fr) auto; gap: 6px 14px; align-items: center; padding: 12px 16px; }
  .mx-main > .mx-acts { flex-wrap: nowrap; justify-content: flex-end; min-width: 170px; }
  .mx-ico { width: 34px; height: 34px; border-radius: 50%; background: color-mix(in srgb, var(--st) 16%, transparent); display: grid; place-items: center; }
  .mx-ico svg { width: 19px; height: 19px; fill: none; stroke: var(--st); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .mx-files strong { font-size: 16px; }
  .mx-files small { font: 13px/1.45 var(--font-mono); display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .mx-st { display: block; font-weight: 700; font-size: 14px; color: var(--st); }
  .mx-is { font-size: 15px; color: var(--ink-body); overflow-wrap: anywhere; }
  .mx-is b { font-size: 17px; color: var(--ink); }
  .mx-body { display: flex; flex-direction: column; align-items: stretch; gap: 14px; padding: 4px 16px 18px 64px; }
  .mx-body p { margin: 0; }
  .mx-body > .cq-btn { align-self: flex-start; }
  .mx-sub { font-size: 15px; }
  .mx-pick { display: grid; grid-template-columns: minmax(210px, 270px) minmax(0, 1fr); gap: 16px; align-items: start; }
  .mx-pick.is-plain { grid-template-columns: minmax(0, 1fr); }
  .mx-cards { display: flex; flex-direction: column; gap: 10px; }
  .mx-card { display: flex; flex-direction: column; gap: 4px; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--bg-panel); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .mx-card b { font: 700 19px var(--font-mono); color: var(--ink-body); }
  .mx-card strong { font-size: 16px; overflow-wrap: anywhere; }
  .mx-card span { font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .mx-card.is-on { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); }
  .mx-card.is-on b { color: var(--accent-lms); }
  .mx-tab, .mx-songs { border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); padding: 4px 14px; }
  .mx-tab > div { display: grid; grid-template-columns: 34px minmax(0, 1fr) minmax(0, 1.05fr); gap: 4px 12px; align-items: center; padding: 8px 0; border-top: 1px solid var(--line-faint); font-size: 15px; }
  .mx-tab > div:first-child { border-top: 0; font-size: 13px; font-weight: 700; color: var(--ink-quiet); }
  .mx-tab i { font: 14px var(--font-mono); color: var(--ink-quiet); text-align: right; }
  .mx-tab .is-miss, .mx-tab .is-miss code { color: var(--ink-quiet); }
  .mx-way { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; font-size: 15px; }
  .mx-way select { width: auto; min-width: 250px; }
  .mx-song { display: grid; grid-template-columns: 36px minmax(0, 1fr) minmax(0, 1.05fr) minmax(0, auto); gap: 6px 12px; align-items: center; min-height: 46px; padding: 9px 0; border-top: 1px solid var(--line-faint); font-size: 15px; }
  .mx-song:first-child { border-top: 0; }
  .mx-song > .mx-acts { justify-content: flex-end; max-width: 380px; }
  .mx-ck { width: 44px; height: 44px; margin: -4px; padding: 0; border: 0; background: none; display: grid; place-items: center; cursor: pointer; }
  .mx-ck i { width: 24px; height: 24px; border-radius: 7px; border: 2px solid var(--ink-quiet); box-sizing: border-box; display: grid; place-items: center; font: 700 15px var(--font-ui); color: #10201b; }
  .mx-ck i.is-on { background: var(--accent-lms); border-color: var(--accent-lms); }
  .mx-q { justify-self: center; font: 700 18px var(--font-mono); color: #e0a758; }
  .mx-find { grid-column: 2 / -1; display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; padding: 10px 12px; border-radius: var(--r-lg); background: var(--fill-card); }
  .mx-find .cq-input { flex: 1 1 160px; min-width: 0; width: auto; }
  .mx-find p, .mx-hit { flex: 1 1 100%; margin: 0; }
  .mx-hit { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; }
  @media (max-width: 900px) {
    .mx-pick { grid-template-columns: minmax(0, 1fr); }
    .mx-tree { columns: 1; }
    .mx-song { grid-template-columns: 36px minmax(0, 1fr); }
    .mx-song > :nth-child(3), .mx-song > .mx-acts, .mx-find { grid-column: 2; }
    .mx-song > .mx-acts { justify-content: flex-start; max-width: none; }
  }
  @media (max-width: 640px) {
    .mx-fold { grid-template-columns: 22px minmax(0, 1fr); padding: 12px; }
    .mx-fold > .mx-acts { grid-column: 2; }
    .mx-whole { padding: 10px 12px 14px; }
    .mx-main { grid-template-columns: 34px minmax(0, 1fr); padding: 14px 12px; }
    .mx-main > :nth-child(3), .mx-main > :nth-child(4) { grid-column: 2; }
    .mx-main > .mx-acts { justify-content: flex-start; margin-top: 4px; }
    .mx-body { padding: 4px 12px 16px; }
    .mx-tab > div { grid-template-columns: 34px minmax(0, 1fr); }
    .mx-tab > div:first-child > :last-child { display: none; }
    .mx-tab > div > :nth-child(3) { grid-column: 2; }
    .mx-find { grid-column: 1 / -1; }
    .mx-body > .mx-acts .cq-btn { flex: 1 1 100%; }
    .mx-way select { width: 100%; }
  }
</style>
