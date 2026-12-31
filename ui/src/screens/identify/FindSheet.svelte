<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Find the release of a folder by hand (decision 0102), as drawn on the canvas page "Matching
     by hand" (design/screens/Hand.dc.html): an artist and an album filled in from what the
     folder says, the albums by those names or everything the artist made, the edition that fits
     the files best with the others below it, files put on other tracks, and Use; then the next
     folder. What is typed is for the search alone. -->
<script>
  import { onMount, tick, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { region, score, needed } from '../../lib/matching.svelte.js';
  import { folders } from '../../lib/folders.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import Asking from '../shared/Asking.svelte';

  /**
   * @typedef {import('../../lib/folders.svelte.js').FolderRow} FolderRow
   * @typedef {{ artist?: string, album?: string }} Names
   * @typedef {'start' | 'results' | 'albums' | 'tracks' | 'pair' | 'done'} View
   * @typedef {{ group: string, title: string, artist: string, year: number | null, type: string | null, second: string[], editions: number, tracks: number, fits: boolean }} Album
   * @typedef {{ id: string, name: string, about: string }} Artist
   * @typedef {{ file: string, track: number, disc: number | null, title: string, length: number | null, file_title: string | null, file_length: number | null }} On
   * @typedef {{ track: number, disc: number | null, title: string, length: number | null }} Track
   * @typedef {{ release: string, title: string, artist: string, year: number | null, country: string | null, media: string | null, label: string | null, disambiguation: string | null, tracks: number, distance: number, files: On[], missing: Track[], extra_files: string[] }} Edition
   * @typedef {{ editions: Edition[], total: number, files: { file: string, length: number | null }[] }} Editions
   */
  /** @type {{ library: number, row: FolderRow, goes: 'copy' | 'move' | null, queue: (row: FolderRow) => { rows: FolderRow[], left: string }, done: () => unknown, close: () => void }} */
  let { library, row, goes, queue, done, close } = $props();

  // How many of an artist's albums, or an album's editions, show before the rest is asked for.
  const STEP = 20;
  // As long as the track: what a file and its track may differ by, in seconds.
  const SAME = 3;

  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  // The folder it is on: the one it was opened for, then the next.
  let now = $state.raw(untrack(() => row));
  let view = $state(/** @type {View} */ ('start'));
  let names = $state.raw(/** @type {{ tags: Names, folder: Names } | null} */ (null));
  let heardBy = $state('');
  let artist = $state('');
  let album = $state('');
  /** What is being waited for, and what went wrong. */
  let waiting = $state('');
  let fault = $state('');
  let found = $state.raw(/** @type {{ albums: Album[], more: number, unread?: number, artist?: Artist | null, others?: Artist[], was: string, same: string[] } | null} */ (null));
  /** The names the last search was by. */
  let typed = $state.raw({ artist: '', album: '' });
  let again = $state('');
  /** Whether the albums found are still being compared, one after another. */
  let weighing = $state(false);
  let cap = $state(STEP);
  /** Each album's editions against the files, once asked for. @type {Record<string, Editions>} */
  let sets = $state.raw({});
  let chosen = $state.raw(/** @type {Album | null} */ (null));
  let at = $state(0);
  let others = $state(false);
  let edCap = $state(STEP);
  /** Which file is on each track of the edition, by the track's key. @type {Record<string, string | null>} */
  let on = $state.raw({});
  /** The tracks whose file the user changed. @type {string[]} */
  let changed = $state.raw([]);
  /** Where the list was scrolled to while an album is open, and the tracks while a file is chosen. */
  let listed = 0;
  let scrolled = 0;
  let pairing = $state.raw(/** @type {(Track & { key: string }) | null} */ (null));
  let using = $state(false);
  let following = $state.raw(/** @type {{ folder: string, next: FolderRow | null, says: string, title: string } | null} */ (null));
  /** Whether the folders were read again since Use was pressed: what the row said before is of no use. */
  let read = $state(false);
  // Use looks the release up first, and writes its tags once it is found: what is said is what
  // happens, by the folder's own row.
  const stands = $derived.by(() => {
    if (!following) return { says: '', failed: false };
    const its = read ? folders.rows.find((r) => r.folder === following?.folder) : undefined;
    const looking = { says: 'Looking the release up…', failed: false };
    if (!read || its?.state === 'working') return looking;
    if (its?.stuck) return { says: `Its tags weren’t written: ${its.stuck.why.replace(/\.$/, '')}.`, failed: true };
    if (its?.pick_failed) return { says: `The release you picked wasn’t looked up: ${its.pick_failed}. Try again.`, failed: true };
    if (its?.state === 'review' && its.pair?.how === 'wait') return { says: 'Another folder is this release too. Choose first what happens to the two copies, on its row.', failed: false };
    if (its?.place === 'identify' && its.state !== 'applying') return looking;
    return { says: goes ? `${following.title} is being ${goes === 'copy' ? 'copied' : 'moved'} into your library.` : `The tags of ${following.title} are being written.`, failed: false };
  });

  // An answer to a question that isn't the last one asked is left aside.
  let asked = 0;
  let closed = false;
  const base = $derived(`/api/libraries/${library}/find`);
  const files = $derived(now.files - now.unread.length);

  /** @param {number} x @param {string} one @param {string} [many] */
  const count = (x, one, many) => `${x.toLocaleString('en-GB')} ${x === 1 ? one : (many ?? one + 's')}`;
  /** @param {string} path */
  const leaf = (path) => path.split('/').pop() ?? path;
  /** @param {Names | undefined} n */
  const said = (n) => [n?.artist, n?.album].filter(Boolean).join(' · ');
  /** @param {Track | On} t */
  const keyOf = (t) => `${t.disc ?? 1}-${t.track}`;
  /** @param {number | null} s */
  const long = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}` : '');
  /** @param {number} p */
  const tint = (p) => (p >= needed(folders.threshold) ? '#7ed6bc' : p >= 85 ? '#b9d98c' : '#e0a758');

  onMount(() => {
    dialog?.focus();
    start(now);
    return () => (closed = true);
  });

  /** What the folder says it is, to fill the search in from. @param {FolderRow} of */
  async function start(of) {
    const mine = ++asked;
    now = of;
    view = 'start';
    names = null;
    heardBy = fault = waiting = again = '';
    artist = album = '';
    found = chosen = pairing = following = null;
    sets = {};
    const path = `${base}?folder=${encodeURIComponent(of.folder)}`;
    const { status, data } = await api(path);
    if (mine !== asked) return;
    if (!isOk(status)) {
      fault = sentence({ status, data }, 'What the folder says couldn’t be read. Type its names below.');
      return;
    }
    names = { tags: data.tags, folder: data.folder };
    artist ||= data.said.artist || data.tags.artist || data.folder.artist || '';
    album ||= data.said.album || data.tags.album || data.folder.album || '';
    if (!data.sound) return;
    const sound = await api(`${path}&heard=1`);
    if (now === of && isOk(sound.status)) heardBy = sound.data.artist;
  }
  const from = $derived(
    names
      ? [
          { says: 'its tags', is: names.tags },
          { says: 'its folder', is: names.folder },
          { says: 'what was heard', is: { artist: heardBy } },
        ].filter((x) => said(x.is))
      : [],
  );
  /** @param {Names} n */
  function fill(n) {
    if (n.artist) artist = n.artist;
    if (n.album) album = n.album;
  }

  /** @param {string | null} [by] the artist meant, of several of one name */
  async function search(by = null) {
    if (!artist.trim() && !album.trim()) {
      fault = 'Type an artist, an album or both.';
      return;
    }
    const mine = ++asked;
    typed = { artist: artist.trim(), album: album.trim() };
    fault = again = '';
    waiting = typed.album ? 'Looking on MusicBrainz…' : 'Listing their albums on MusicBrainz…';
    found = chosen = null;
    sets = {};
    cap = STEP;
    view = typed.album ? 'results' : 'albums';
    const result = await api(base, { folder: now.folder, ...typed, files, ...(by ? { by } : {}) });
    if (mine !== asked) return;
    waiting = '';
    if (!isOk(result.status)) {
      fault = sentence(result, 'MusicBrainz wasn’t asked. Try again.');
      return;
    }
    found = /** @type {any} */ (result.data);
    if (typed.album) await weigh(mine, found?.albums ?? []);
  }

  /** How well each album fits, one after another: the list is there meanwhile. @param {number} mine @param {Album[]} albums */
  async function weigh(mine, albums) {
    weighing = true;
    for (const a of albums) {
      const why = await editionsOf(a);
      if (mine !== asked || closed) return;
      if (view !== 'results') break;
      if (why) {
        fault = why;
        break;
      }
    }
    weighing = false;
  }
  /** @type {Record<string, Promise<string>>} */
  let pending = {};
  /** An album's editions, asked for once; gives why there are none. @param {Album} a */
  function editionsOf(a) {
    if (sets[a.group]) return Promise.resolve('');
    const key = `${now.folder}|${a.group}|${said(typed)}`;
    return (pending[key] ??= (async () => {
      // An album chosen from an artist's list is the one meant, whatever the tags call it.
      const body = { folder: now.folder, group: a.group, artist: typed.artist || a.artist, album: typed.album || a.title };
      const mine = asked;
      const result = await api(`${base}/editions`, body);
      delete pending[key];
      if (!isOk(result.status)) return sentence(result, 'Its editions weren’t read. Try again.');
      if (mine === asked) sets = { ...sets, [a.group]: /** @type {any} */ (result.data) };
      return '';
    })());
  }

  /** @param {Album} a */
  async function open(a) {
    chosen = a;
    listed = dialog?.scrollTop ?? 0;
    show('tracks');
    others = false;
    edCap = STEP;
    fault = '';
    if (!sets[a.group]) {
      waiting = 'Setting its editions against your files…';
      const why = await editionsOf(a);
      if (chosen !== a) return;
      waiting = '';
      fault = why;
    }
    take(0);
  }
  const set = $derived(chosen ? sets[chosen.group] : undefined);
  const edition = $derived(set?.editions[at]);
  /** Another edition: its files on the tracks they fit best. @param {number} n */
  function take(n) {
    at = n;
    others = false;
    changed = [];
    const e = set?.editions[n];
    on = Object.fromEntries([...(e?.files ?? []).map((f) => [keyOf(f), f.file]), ...(e?.missing ?? []).map((t) => [keyOf(t), null])]);
  }
  const tracks = $derived(
    [...(edition?.files ?? []), ...(edition?.missing ?? [])]
      .map((t) => ({ track: t.track, disc: t.disc, title: t.title, length: t.length, key: keyOf(t) }))
      .sort((a, b) => (a.disc ?? 1) - (b.disc ?? 1) || a.track - b.track),
  );
  const discs = $derived(tracks.some((t) => (t.disc ?? 1) > 1));
  /** @param {Track} t */
  const numberOf = (t) => (discs ? `${t.disc ?? 1}-${t.track}` : String(t.track));
  /** The track each file is on. */
  const trackOf = $derived(Object.fromEntries(tracks.flatMap((t) => (on[t.key] ? [[on[t.key], t]] : []))));
  /** How many files there are to put on tracks: those that can be read, and weren't left as they are. */
  const whole = $derived(set?.files.length ?? files);
  const free = $derived((set?.files ?? []).filter((f) => !trackOf[f.file]));

  /** An edition in one line. @param {Edition} e */
  const about = (e) => [e.year ?? 'no year', e.media ?? '', region(e.country), e.disambiguation ?? ''].filter(Boolean).join(' · ');
  /** How its tracks and the files go together. @param {Edition} e */
  function fits(e) {
    const off = e.files.filter((f) => f.length && f.file_length && Math.abs(f.length - f.file_length) > SAME + 2).length;
    const parts = [
      e.missing.length ? `${count(e.missing.length, 'track')} with no file` : '',
      e.extra_files.length ? `${count(e.extra_files.length, 'file')} on no track` : '',
      off ? `${off} of another length` : '',
    ].filter(Boolean);
    return parts.length ? parts.join(' · ') : 'a track for every file';
  }

  /** A list of its own in the sheet: it starts at its top. @param {View} to */
  async function show(to, top = 0) {
    view = to;
    await tick();
    if (dialog) dialog.scrollTop = top;
  }
  /** @param {Track & { key: string }} t */
  function choose(t) {
    pairing = t;
    scrolled = dialog?.scrollTop ?? 0;
    show('pair');
  }
  /** Whether most of the files have no title to compare, which alone lowers a score. @param {Edition} e */
  const untitled = (e) => e.files.filter((f) => !f.file_title).length * 2 > e.files.length;

  /** @param {string | null} file */
  function pair(file) {
    if (!pairing) return;
    const key = pairing.key;
    const was = file ? trackOf[file]?.key : undefined;
    if (on[key] !== file) {
      on = { ...on, ...(was ? { [was]: null } : {}), [key]: file };
      changed = [...new Set([...changed, key, ...(was ? [was] : [])])];
    }
    show('tracks', scrolled);
  }

  const line = $derived(queue(now));
  async function use() {
    if (!edition || using || now.proposal == null) return;
    using = true;
    fault = '';
    // The files on the tracks as shown, whether or not one was changed.
    const pairs = Object.fromEntries((set?.files ?? []).map((f) => [f.file, trackOf[f.file] ? [trackOf[f.file].disc ?? 1, trackOf[f.file].track] : null]));
    const by = { artist: typed.artist || edition.artist, album: typed.album || edition.title };
    const result = await api(`/api/proposals/${now.proposal}/use`, { release: edition.release, said: by, pairs });
    using = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'Its tags weren’t written. Try again.');
      return;
    }
    const i = line.rows.findIndex((r) => r.folder === now.folder);
    const rest = line.rows.filter((r) => r.folder !== now.folder);
    read = false;
    following = {
      folder: now.folder,
      title: edition.title,
      // The one after it in the list, or the first once the list has ended.
      next: (i >= 0 ? line.rows[i + 1] : null) ?? rest[0] ?? null,
      says: rest.length ? `${count(rest.length, 'folder')} ${rest.length === 1 ? line.left.replace(/^are/, 'is').replace(/^have/, 'has') : line.left}.` : line.left ? 'That was the last of them.' : '',
    };
    show('done');
    await done();
    read = true;
  }

  async function identifySame() {
    if (!found || again) return;
    const n = found.same.length;
    const result = await api(`/api/libraries/${library}/match`, { folders: found.same, artist: typed.artist });
    if (!isOk(result.status)) {
      fault = sentence(result, 'They weren’t identified again. Try again.');
      return;
    }
    again = `${n === 1 ? 'It is' : 'They are'} being identified again as ${typed.artist}. Progress in Jobs.`;
    say(`${startedOf(result.data.job)} · progress in Jobs`);
    done();
  }
  function back() {
    chosen = null;
    waiting = fault = '';
    show(typed.album ? 'results' : 'albums', listed);
    if (typed.album && found) weigh(asked, found.albums);
  }
</script>

{#snippet albumRow(/** @type {Album} */ a, /** @type {boolean} */ byYear)}
  {@const best = sets[a.group]?.editions[0]}
  <button type="button" class="hm-row" onclick={() => open(a)}>
    {#if byYear}<b class="is-year">{a.year ?? '–'}</b>{:else if best}<b style="color: {tint(score(best.distance))};">{score(best.distance)}%</b>{:else}<b class="is-year" aria-label={weighing ? 'Being compared' : 'Not compared'}>{weighing ? '…' : '–'}</b>{/if}
    <span>{a.title}<small>{[byYear ? [a.type ?? 'Release', ...a.second.map((s) => s.toLowerCase())].join(', ') : a.artist, byYear ? '' : (a.year ?? ''), count(a.editions, 'edition')].filter(Boolean).join(' · ')}</small></span>
    <em class={a.fits ? '' : 'is-off'}>{count(a.tracks, 'track')}{a.fits ? ', as your files' : ''}</em>
  </button>
{/snippet}

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !using && close()}></button>
<div class="cq-modal cq-modal--tall hm" role="dialog" aria-modal="true" aria-labelledby="hm-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !using && (view === 'pair' ? show('tracks', scrolled) : close())}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="hm-top">
      <div>
        <h2 id="hm-title" class="cq-h2" style="margin: 0;">Find the release</h2>
        <p class="cq-sub" style="margin: 4px 0 0;"><span class="cq-path">{now.folder || leaf(now.folder)}</span> · {count(files, 'file')}</p>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={using} onclick={close}>Close</button>
    </div>

    {#if view !== 'done' && view !== 'pair'}
      <form class="hm-f" onsubmit={(event) => (event.preventDefault(), search())}>
        <div class="cq-field"><label class="cq-label" for="hm-artist">Artist</label><input id="hm-artist" class="cq-input" autocomplete="off" bind:value={artist} /></div>
        <div class="cq-field"><label class="cq-label" for="hm-album">Album</label><input id="hm-album" class="cq-input" autocomplete="off" placeholder="Leave empty to list all their albums" bind:value={album} /></div>
        <button type="submit" class="cq-btn cq-btn--primary">Search</button>
      </form>
    {/if}

    {#if view === 'start'}
      {#if from.length}
        <div class="hm-from">
          <span>Fill in from</span>
          {#each from as f (f.says)}<button type="button" onclick={() => fill(f.is)}>{f.says}: {said(f.is)}</button>{/each}
        </div>
      {/if}
      <p class="cq-hint" style="margin: 0;">Correct a name and search. What you type is for the search alone: the files get the release’s own names once you use it.</p>
    {/if}

    {#if (view === 'results' || view === 'albums') && found}
      {#if found.same.length}
        <div class="hm-more">
          {#if again}
            <p><strong>{again}</strong></p>
          {:else}
            <p><strong>{count(found.same.length, 'more folder')} {found.same.length === 1 ? 'names' : 'name'} the artist {found.was}.</strong> Identify {found.same.length === 1 ? 'it' : 'them'} again as {typed.artist}?</p>
            <button type="button" class="cq-btn cq-btn--quiet" onclick={identifySame}>Identify {found.same.length === 1 ? 'it' : `the ${found.same.length.toLocaleString('en-GB')}`}</button>
          {/if}
        </div>
      {/if}
      {#if view === 'albums' && found.artist}
        <p class="cq-hint" style="margin: 0;">
          {count(found.albums.length, 'album')} by {found.artist.name}{found.artist.about ? ` (${found.artist.about})` : ''}.{found.albums.some((a) => a.fits) ? ` Those with as many tracks as your ${count(files, 'file')} come first.` : ''}{found.unread ? ` They have more releases than are read here: type an album to find one that isn’t listed.` : ''}
        </p>
        {#if found.others?.length}
          <div class="hm-from">
            <span>Not them? Others of that name:</span>
            {#each found.others as o (o.id)}<button type="button" onclick={() => search(o.id)}>{o.about || o.name}</button>{/each}
          </div>
        {/if}
      {/if}
      {#if found.albums.length}
        <div class="hm-list">
          {#each found.albums.slice(0, cap) as a (a.group)}{@render albumRow(a, view === 'albums')}{/each}
        </div>
        {#if found.albums.length > cap}
          <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap = Infinity)}>Show all {found.albums.length.toLocaleString('en-GB')}</button></div>
        {:else if found.more}
          <p class="cq-hint" style="margin: 0;">{count(found.more, 'more album')} {found.more === 1 ? 'has' : 'have'} a name less like it{typed.artist ? '' : ': type the artist too to find one of them'}.</p>
        {/if}
      {:else}
        <p class="cq-hint" style="margin: 0;">{view === 'albums' ? 'MusicBrainz knows no artist of that name with a release of their own.' : typed.artist ? 'MusicBrainz has nothing by these names. Try the artist alone, to see all their albums, or fewer words of the album’s name.' : 'MusicBrainz has nothing by that name. Try fewer words of the album’s name, or add the artist.'}</p>
      {/if}
    {/if}

    {#if waiting}<Asking what={waiting} />{/if}

    {#if view === 'tracks' && chosen}
      {#if set && edition}
        <div class="hm-ed">
          <b style="color: {tint(score(edition.distance))};">{score(edition.distance)}%</b>
          <div><strong>{edition.title}</strong> · {edition.artist}<small>{about(edition)} · {count(edition.tracks, 'track')}{at === 0 && set.editions.length > 1 ? ' · the edition that fits your files best' : ''}</small>{#if untitled(edition) && score(edition.distance) < 100}<small>Most of the files have no title to compare, which lowers its score.</small>{/if}</div>
          {#if set.editions.length > 1}<button type="button" class="cq-btn cq-btn--ghost" aria-expanded={others ? 'true' : 'false'} onclick={() => (others = !others)}>{others ? 'Hide the others' : count(set.editions.length - 1, 'other edition')}</button>{/if}
        </div>
        {#if others}
          <div class="hm-list">
            {#each set.editions.slice(0, edCap) as e, i (e.release)}
              {#if i !== at}
                <button type="button" class="hm-row" onclick={() => take(i)}>
                  <b style="color: {tint(score(e.distance))};">{score(e.distance)}%</b>
                  <span>{about(e)}<small>{fits(e)}</small></span>
                  <em class={e.tracks === files ? '' : 'is-off'}>{count(e.tracks, 'track')}</em>
                </button>
              {/if}
            {/each}
          </div>
          {#if set.editions.length > edCap}
            <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (edCap = Infinity)}>Show all {set.editions.length}</button></div>
          {:else if set.total > set.editions.length}
            <p class="cq-hint" style="margin: 0;">{set.editions.length} of its {set.total} editions were compared.</p>
          {/if}
        {/if}
        <div class="hm-trks">
          {#each tracks as t (t.key)}
            <div class="hm-trk">
              <span>{numberOf(t)}</span><span>{t.title}</span>
              <button type="button" class="hm-file {on[t.key] ? '' : 'is-none'} {changed.includes(t.key) ? 'is-you' : ''}" aria-label="File of track {numberOf(t)}, {t.title}: {on[t.key] ?? 'no file'}. Change it" onclick={() => choose(t)}><span>{on[t.key] ?? 'No file'}</span></button>
            </div>
          {/each}
        </div>
        <p class="cq-hint" style="margin: 0;">
          Use writes this release’s tags to {free.length ? `${whole - free.length} of the ${count(whole, 'file')}` : whole === 1 ? 'the file' : `the ${whole} files`}{goes ? ` and ${goes === 'copy' ? 'copies' : 'moves'} ${whole - free.length === 1 ? 'it' : 'them'} into the library` : ''}.{free.length ? ` ${free.length > 3 ? `${free.length} files are` : `${free.map((f) => f.file).join(' and ')} ${free.length === 1 ? 'is' : 'are'}`} on no track and ${free.length === 1 ? 'stays where it is' : 'stay where they are'}.` : ''}
        </p>
      {:else if set}
        <p class="cq-hint" style="margin: 0;">None of its editions could be set against your files.</p>
      {/if}
      <div class="hm-foot">
        {#if edition}<button type="button" class="cq-btn cq-btn--primary" disabled={using || free.length === whole} onclick={use}>{using ? 'Starting…' : `Use ${edition.title}`}</button>{/if}
        <button type="button" class="cq-btn cq-btn--ghost" disabled={using} onclick={back}>‹ Back to the {typed.album ? 'results' : 'albums'}</button>
        {#if edition && line.rows.length > 1}<span class="cq-hint">then the next of {(line.rows.length - 1).toLocaleString('en-GB')}</span>{/if}
      </div>
    {/if}

    {#if view === 'pair' && pairing}
      <p style="margin: 0;"><strong>Which file is track {numberOf(pairing)}, {pairing.title}?</strong></p>
      <div class="hm-pick">
        {#each [...free, ...(set?.files ?? []).filter((f) => trackOf[f.file])] as f (f.file)}
          {@const its = trackOf[f.file]}
          <button type="button" class={on[pairing.key] === f.file ? 'is-on' : ''} onclick={() => pair(f.file)}>
            <span>{its ? numberOf(its) : '·'}</span>
            <span>{f.file}<small>{long(f.length) ? ` · ${long(f.length)}` : ''} · {!its ? 'on no track yet' : its.key === pairing.key ? 'on this track now' : `now ${its.title}`}</small></span>
            <small>{pairing.length && f.length && Math.abs(pairing.length - f.length) <= SAME ? 'as long as the track' : ''}</small>
          </button>
        {/each}
        <button type="button" class={on[pairing.key] ? '' : 'is-on'} onclick={() => pair(null)}><span>–</span><span>No file</span><small>{on[pairing.key] ? '' : 'as it is now'}</small></button>
      </div>
      <div class="cq-actions"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => show('tracks', scrolled)}>Cancel</button></div>
    {/if}

    {#if view === 'done' && following}
      {@const { next } = following}
      <div class="hm-done">
        {#if !read || (!stands.failed && stands.says === 'Looking the release up…')}<Asking what={stands.says} slow="" />
        {:else}<p role="status"><strong>{stands.says}</strong>{stands.failed ? '' : ` ${following.says}`}</p>{/if}
        {#if stands.failed}<button type="button" class="cq-btn cq-btn--primary" disabled={using} onclick={use}>Try again</button>{/if}
        {#if next}<button type="button" class="cq-btn {stands.failed ? 'cq-btn--ghost' : 'cq-btn--primary'}" onclick={() => start(next)}>Next: {leaf(next.folder)}</button>{:else}<button type="button" class="cq-btn {stands.failed ? 'cq-btn--ghost' : 'cq-btn--primary'}" onclick={close}>Close</button>{/if}
      </div>
    {/if}

    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
  </div>
</div>

<style>
  .hm { width: min(980px, calc(100% - 32px)); padding-bottom: 0; }
  .hm > .cq-stack { padding-bottom: 24px; }
  .hm > .cq-stack:has(.hm-foot) { padding-bottom: 0; }
  .hm-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; }
  .hm-top > div { min-width: 0; overflow-wrap: anywhere; }
  .hm-f { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; gap: 10px 14px; align-items: end; }
  .hm-f .cq-field { margin: 0; }
  .hm-from { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 14px; color: var(--ink-quiet); }
  .hm-from button { min-height: 36px; padding: 4px 12px; border-radius: var(--r-pill); border: 1px dashed var(--line-strong); background: transparent; color: var(--ink); font: inherit; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
  .hm-from button:hover { border-style: solid; }
  .hm-list { display: flex; flex-direction: column; border: 1px solid var(--line-strong); border-radius: var(--r-lg); overflow: hidden; }
  .hm-row { display: grid; grid-template-columns: 64px minmax(0, 1fr) auto; gap: 4px 14px; align-items: center; padding: 12px 16px; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .hm-row:last-child { border-bottom: 0; }
  .hm-row:hover { background: rgba(126, 214, 188, 0.06); }
  .hm-row > span { overflow-wrap: anywhere; }
  .hm-row b { font: 700 18px var(--font-mono); }
  .hm-row b.is-year { color: var(--ink-muted); font-size: 15px; }
  .hm-row small { display: block; font-size: 14px; color: var(--ink-quiet); }
  .hm-row em { font: 700 12px var(--font-mono); font-style: normal; color: #7ed6bc; border: 1px solid rgba(126, 214, 188, 0.5); border-radius: var(--r-pill); padding: 3px 10px; white-space: nowrap; }
  .hm-row em.is-off { color: var(--ink-quiet); border-color: var(--line-strong); }
  .hm-more { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 12px 16px; border-radius: 12px; border: 1px solid rgba(143, 196, 216, 0.5); background: rgba(143, 196, 216, 0.08); }
  .hm-more p { margin: 0; flex: 1 1 280px; font-size: 15px; overflow-wrap: anywhere; }
  .hm-ed { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid var(--accent-lms); background: var(--bg-panel); }
  .hm-ed b { font: 700 22px var(--font-mono); }
  .hm-ed div { flex: 1 1 260px; min-width: 0; overflow-wrap: anywhere; }
  .hm-ed small { display: block; font-size: 14px; color: var(--ink-quiet); }
  .hm-trks { padding: 4px 12px; border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); }
  .hm-trk { display: grid; grid-template-columns: 36px minmax(0, 1fr) minmax(0, 1fr); gap: 4px 12px; align-items: center; padding: 5px 4px; border-bottom: 1px solid var(--line-faint); font-size: 15px; }
  .hm-trk:last-child { border-bottom: 0; }
  .hm-trk > span { overflow-wrap: anywhere; }
  .hm-trk > span:first-child { font: 13px var(--font-mono); color: var(--ink-quiet); text-align: right; }
  .hm-file { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 40px; padding: 4px 12px; border-radius: 10px; border: 1px solid var(--line); background: var(--fill-card); color: var(--ink-body); font: 13px var(--font-mono); text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .hm-file span { min-width: 0; }
  .hm-file.is-none { color: var(--accent-warn); font-family: var(--font-ui); font-size: 14px; }
  .hm-file.is-you { border-color: var(--accent-lms); }
  .hm-file::after { content: '⌄'; color: var(--ink-quiet); }
  .hm-foot { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 12px 0 18px; background: var(--bg-panel); }
  .hm-foot .cq-btn--primary { overflow-wrap: anywhere; }
  .hm-foot .cq-hint { margin: 0 0 0 auto; }
  .hm-pick { display: flex; flex-direction: column; gap: 6px; }
  .hm-pick button { display: grid; grid-template-columns: 36px minmax(0, 1fr) auto; gap: 12px; align-items: center; min-height: 46px; padding: 6px 14px; border-radius: 10px; border: 1px solid var(--line); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .hm-pick button span { overflow-wrap: anywhere; }
  .hm-pick button.is-on { border-color: var(--accent-lms); }
  .hm-pick small { font-size: 13px; color: var(--ink-quiet); }
  .hm-done { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(126, 214, 188, 0.45); background: rgba(126, 214, 188, 0.07); }
  .hm-done p { margin: 0; flex: 1 1 260px; font-size: 15px; color: var(--ink-body); overflow-wrap: anywhere; }
  .hm-done strong { color: var(--ink); }
  @media (max-width: 760px) {
    .hm { width: 100%; }
    .hm-f { grid-template-columns: minmax(0, 1fr); }
    .hm-row { grid-template-columns: 52px minmax(0, 1fr); }
    .hm-row em { grid-column: 2; justify-self: start; }
    .hm-trk { grid-template-columns: 30px minmax(0, 1fr); }
    .hm-trk .hm-file { grid-column: 2; }
    .hm-foot .cq-btn--primary { flex: 1 1 100%; }
  }
</style>
