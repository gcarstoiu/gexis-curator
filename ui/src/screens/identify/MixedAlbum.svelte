<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a group of a mixed folder's files is (decision 0130), in three steps, each suggested and
     each the user's to change: the album they are from, the version of it by its tracks, and
     which file is which track, with those that are missing and those left over. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { failed, sentence } from '../../lib/toast.svelte.js';
  import { count, releaseSays } from '../../lib/mixed.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import MixedSongs from './MixedSongs.svelte';
  import Asking from '../shared/Asking.svelte';

  /** @typedef {import('../../lib/mixed.svelte.js').Group} Group */
  /** @typedef {import('../../lib/mixed.svelte.js').Could} Could */
  /** An album a search found. @typedef {{ group: string, title: string, artist: string, year: number | null, second: string[], editions: number, tracks: number }} Hit */
  /** titleOf: what another group is called; change: something of this one; single: it is single
   *  songs; collection, act, along: as MixedSongs has them.
   *  @type {{ pid: number, library: number, folder: string, name: string, group: Group, busy: boolean, titleOf: (key: string) => string, change: (what: Record<string, any>) => Promise<void>, single: () => Promise<void>, collection: string, act: string, along: boolean, press: (what: () => Promise<unknown>) => Promise<void>, vfault: string, retry: () => void, changed: () => Promise<unknown> }} */
  let { pid, library, folder, name, group, busy, titleOf, change, single, collection, act, along, press, vfault, retry, changed } = $props();

  /** What a pressed card, version or hit says while the answer is awaited. */
  const LOOKING = 'Looking it up…';
  const own = $derived(group.kind === 'own');
  const home = $derived(group.kind === 'home');
  /** Whether albums are looked for by name; and what came. */
  let seeking = $state(false);
  let words = $state({ artist: '', album: '' });
  let searching = $state(false);
  /** What is being changed, as a card, a version or a release: that one shows a spinner till then. */
  let changing = $state('');
  /** Versions are still being asked for; where none is known, there is nothing of them to show. */
  const unknown = $derived(!group.versions?.length && !group.tracks?.length);
  let hits = $state.raw(/** @type {Hit[] | null} */ (null));
  let people = $state.raw(/** @type {{ id: string, name: string, about: string }[]} */ ([]));
  let fault = $state('');
  // Of an album that came out in many versions, the ones that fit best are listed; the rest, and
  // those that have only few of the files, once they are asked for.
  const FIRST = 4;
  let every = $state(false);
  /** The track whose file is being chosen, counted from 0, and the files it could be. */
  let line = $state(/** @type {number | null} */ (null));
  let could = $state.raw(/** @type {Could[] | null} */ (null));
  let cap = $state(5);
  // Of another version, or with another file on it, the tracks are others.
  $effect(() => {
    void group.mark;
    [line, could] = [null, null];
  });

  const shown = $derived(group.versions?.filter((v, i) => every || (!v.far && i < FIRST) || v.id === group.version) ?? []);
  const now = $derived(group.versions?.find((v) => v.id === group.version));
  const missing = $derived(own || home ? 0 : group.tracks.filter((t) => !t.file).length);
  const discs = $derived((group.tracks ?? []).some((t) => t.disc > 1));
  const various = $derived((group.tracks ?? []).some((t) => t.artist && t.artist !== group.artist));

  /** @param {string} what */
  const cap1 = (what) => what.charAt(0).toUpperCase() + what.slice(1);
  /** @param {{ artist?: string | null, type?: string | null, year?: number | null }} a */
  const about = (a) => [a.artist, [a.type?.toLowerCase(), a.year].filter(Boolean).join(', ')].filter(Boolean).join(' · ');
  /** A version is called by what most of its releases say; the one in view by the release that is written: its edition, medium and year.
   *  @param {{ id: string, says: string, media: string, date: string }} v */
  const called = (v) => [...(v.id === group.version ? [v.says ? cap1(v.says) : '', v.media] : [v.says ? cap1(v.says) : v.media]), v.date === '9999' ? '' : v.date.slice(0, 4)].filter(Boolean).join(', ');
  /** @param {string} file */
  const parts = (file) => [file.slice(0, file.lastIndexOf('/') + 1), file.slice(file.lastIndexOf('/') + 1)];

  function seek() {
    seeking = !seeking;
    if (seeking && !words.artist && !words.album) words = { artist: group.artist && group.artist !== 'Various Artists' ? group.artist : '', album: '' };
  }
  /** Whether the search that gave the hits had an album's name as well as an artist's. */
  let both = $state(false);
  /** @param {string} [by] */
  async function search(by) {
    if (searching || (!words.artist.trim() && !words.album.trim())) return;
    [searching, hits, people, fault] = [true, null, [], ''];
    both = !!words.artist.trim() && !!words.album.trim();
    const result = await api(`/api/libraries/${library}/find`, { folder, artist: words.artist, album: words.album, files: group.files, ...(by ? { by } : {}) });
    searching = false;
    if (!isOk(result.status)) fault = sentence(result, 'MusicBrainz couldn’t be asked. Try again.');
    else [hits, people] = [result.data.albums ?? [], result.data.others ?? []];
  }
  /** @param {string} album */
  async function take(album) {
    await pressed(`album:${album}`, () => change({ album }));
    seeking = false;
  }
  /** Something is changed: the card or version pressed shows a spinner until the answer is there.
   *  @param {string} id @param {() => Promise<unknown>} go */
  async function pressed(id, go) {
    changing = id;
    try {
      await go();
    } finally {
      changing = '';
    }
  }

  /** @param {number} at */
  async function open(at) {
    if (line === at) return void (line = null);
    [line, could, cap] = [at, null, 5];
    const result = await api(`/api/proposals/${pid}/sort?row=${encodeURIComponent(group.key)}&track=${at}`);
    if (line !== at) return;
    if (isOk(result.status)) could = result.data.files;
    else [line] = [null, failed(result, 'The files couldn’t be read')];
  }
  /** @param {string | null} file */
  async function put(file) {
    const at = line;
    line = null;
    await change({ track: at, file });
  }
  /** What a file that could be on a track is now. @param {Could} f @param {number} at */
  function stands(f, at) {
    if (f.on === at) return 'On this track';
    if (f.on !== null) return `On track ${group.tracks[f.on]?.track ?? ''}, ${group.tracks[at]?.file ? 'they swap' : 'moves here'}`;
    if (f.under !== group.key) return `Under ${titleOf(f.under)}`;
    return f.second ? 'A second copy' : 'On none of its tracks';
  }
</script>

{#snippet file(/** @type {string} */ path)}{@const [dir, leaf] = parts(path)}{#if dir}<span class="ma-dir">{dir}</span><wbr />{/if}{leaf}{/snippet}

<section>
  <h2 class="cq-h2">What {group.files === 1 ? 'is this file' : `are these ${count(group.files, 'file')}`} from?</h2>
  <div class="ma-cards" role="radiogroup" aria-label="What they are from">
    {#if home || group.home}<button type="button" class="ma-card {home ? 'is-on' : ''}" role="radio" aria-checked={home} disabled={busy} onclick={() => !home && take('home')}><b>{home ? group.title : group.home}</b><small>In your library already</small><em>{#if changing === 'album:home'}<Asking what={LOOKING} compact />{:else}These tracks are missing there{/if}</em></button>{/if}
    {#each group.cards as c (c.album)}
      <button type="button" class="ma-card {group.chosen === c.album ? 'is-on' : ''}" role="radio" aria-checked={group.chosen === c.album} disabled={busy} onclick={() => group.chosen !== c.album && take(c.album)}>
        <b>{c.title}</b><small>{about(c)}</small><em>{#if changing === `album:${c.album}`}<Asking what={LOOKING} compact />{:else}{c.has === group.files ? (group.files === 1 ? 'Has it' : `Has all ${count(group.files, 'file')}`) : `Has ${c.has.toLocaleString('en-GB')} of the ${count(group.files, 'file')}`}{/if}</em>
      </button>
    {/each}
    {#if group.own}<button type="button" class="ma-card {own ? 'is-on' : ''}" role="radio" aria-checked={own} disabled={busy} onclick={() => !own && take('own')}><b>Their own albums</b><small>Each song from its artist’s album</small><em>{#if changing === 'album:own'}<Asking what={LOOKING} compact />{:else}{count(group.own.songs, 'song')}, {count(group.own.albums, 'album')}{/if}</em></button>{/if}
    <button type="button" class="ma-card is-more" aria-expanded={seeking} disabled={busy} onclick={seek}><b>Something else…</b><small>Search for the album, or make them single songs</small></button>
  </div>
  {#if seeking}
    <form class="ma-find" onsubmit={(event) => (event.preventDefault(), search())}>
      <input class="cq-input" aria-label="Artist" placeholder="Artist" maxlength="300" bind:value={words.artist} />
      <input class="cq-input" aria-label="Album" placeholder="Album" maxlength="300" bind:value={words.album} />
      <button type="submit" class="cq-btn cq-btn--primary" disabled={searching || busy || (!words.artist.trim() && !words.album.trim())}>{searching ? 'Looking…' : 'Search'}</button>
      {#if searching}<p><Asking what="Looking on MusicBrainz…" /></p>{/if}
      {#if fault}<p class="cq-fielderr" role="alert">{fault}</p>{/if}
      {#each hits ?? [] as h (h.group)}
        <button type="button" class="ma-hit" disabled={busy} onclick={() => take(h.group)}><span><b>{h.title}</b> · {[h.artist, h.second[0]?.toLowerCase(), h.year].filter(Boolean).join(', ')}</span><small>{#if changing === `album:${h.group}`}<Asking what={LOOKING} compact />{:else}{count(h.tracks, 'track')}{h.editions > 1 ? `, ${h.editions} releases` : ''}{/if}</small></button>
      {/each}
      {#if hits && !hits.length}<p class="cq-hint" role="status">MusicBrainz has no album by that name.{both ? ' Try the artist alone.' : ' Try fewer words.'}</p>{/if}
      {#each people as a (a.id)}<button type="button" class="cq-btn cq-btn--ghost" disabled={searching} onclick={() => search(a.id)}>Look for {a.name}{a.about ? `, ${a.about}` : ''}, instead</button>{/each}
      <button type="button" class="cq-btn cq-btn--quiet ma-none" disabled={busy} onclick={() => pressed('single', single)}>{#if changing === 'single'}<Asking what={LOOKING} compact />{:else}None of them: make {group.files === 1 ? 'it a single song' : 'these single songs'}{/if}</button>
    </form>
  {/if}
</section>

{#if own}
  <section>
    <h2 class="cq-h2">The songs</h2>
    <MixedSongs {pid} songs={group.songs ?? []} look={[]} way="albums" {collection} {act} {along} {busy} {press} {changed} />
  </section>
{:else}
  {#if !home}
    <section>
      <h2 class="cq-h2">{group.versions.length > 1 ? 'Which version do you have?' : 'The version'}</h2>
      {#if unknown}
        <div class="ma-wait" aria-hidden="true"><i></i><i></i><i></i></div>
      {:else}
      <div class="ma-vers" role="radiogroup" aria-label="Versions">
        {#each shown as v (v.id)}
          {@const on = v.id === group.version}
          {@const has = v.on.filter(Boolean).length}
          <button type="button" role="radio" aria-checked={on} class="ma-ver {on ? 'is-on' : ''}" disabled={busy} onclick={() => !on && pressed(`version:${v.id}`, () => change({ release: v.releases[0].release }))}>
            <i aria-hidden="true"></i>
            <b>{count(v.on.length, 'track')}<small>{called(v)}</small>{#if v.only}<small>with {v.only}</small>{/if}</b>
            <span class="ma-cells" aria-hidden="true">{#each v.on as is, i (i)}<i class={is ? '' : 'is-no'}></i>{/each}</span>
            <span class="ma-says">{#if changing === `version:${v.id}`}<Asking what={LOOKING} compact />{:else}{has === v.on.length ? 'Complete' : `${(v.on.length - has).toLocaleString('en-GB')} missing`}{#if v.rest}<small>{count(v.rest, 'file')} left over</small>{/if}{/if}</span>
          </button>
          {#if on && v.releases.length > 1}
            <div class="ma-press">
              <label for="ma-press">Same tracks, released as</label>
              <select id="ma-press" class="cq-input" disabled={busy} value={group.release} onchange={(event) => pressed('release', () => change({ release: event.currentTarget.value }))}>
                {#each v.releases as r (r.release)}<option value={r.release}>{releaseSays(r)}</option>{/each}
              </select>
              {#if changing === 'release'}<Asking what={LOOKING} compact />{/if}
            </div>
          {/if}
        {/each}
      </div>
      {/if}
      {#if unknown && !vfault}<Asking what="Asking MusicBrainz for its versions…" />{/if}
      {#if vfault}
        <div class="ma-fault"><p class="cq-fielderr" role="alert">{vfault}</p><button type="button" class="cq-btn cq-btn--quiet" onclick={retry}>Try again</button></div>
      {:else if group.looking && !unknown}<Asking what="Looking for its other versions…" />{/if}
      {#if shown.length < group.versions.length}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (every = true)}>Show {count(group.versions.length - shown.length, 'more version', 'more versions')}</button>{/if}
    </section>
  {/if}
  <section>
    <h2 class="cq-h2">{unknown ? 'Your files' : 'Your files on it'}</h2>
    {#if unknown}
      <div class="ma-rest">
        {#each group.names ?? [] as f (f)}<code>{@render file(f)}</code>{/each}
      </div>
    {:else}
    <div class="ma-tab">
      <div class="ma-row is-head"><i>#</i><span>Track</span><span>File in {name}</span></div>
      {#each group.tracks as t, at (at)}
        <div class="ma-row {t.file ? '' : 'is-miss'}">
          <i>{discs ? `${t.disc}-${t.track}` : t.track}</i>
          <div>{t.title}{#if various && t.artist}<small>{t.artist}</small>{/if}</div>
          {#if home}<div class="ma-plain"><code>{@render file(t.file ?? '')}</code>{#each t.twice as f (f)}<small>Second copy, stays: {f}</small>{/each}</div>
          {:else}
            <button type="button" id="ma-line-{at}" class="ma-file {t.file ? '' : 'is-none'}" aria-expanded={line === at} disabled={busy} onclick={() => open(at)}>
              <span>
                {#if t.file}{@render file(t.file)}{:else}<b>Missing</b>{#if t.near}<small>The same song is under {titleOf(t.near.under)}</small>{/if}{/if}
                {#if t.file && t.named}<small>Known by its name</small>{/if}
                {#each t.twice as f (f)}<small>Second copy, stays: {f}</small>{/each}
              </span>
            </button>
          {/if}
          {#if line === at}
            <div class="ma-pop" role="group" aria-label="Files for {t.title}" use:onTop={() => (line = null)}>
              <p>Which file is {t.title}?</p>
              {#if !could}<span class="cq-hint" role="status">Reading the folder…</span>
              {:else}
                {#each could.slice(0, cap) as f (f.file)}<button type="button" class="ma-could {f.on === at ? 'is-on' : ''}" aria-pressed={f.on === at} onclick={() => (f.on === at ? (line = null) : put(f.file))}><code>{@render file(f.file)}</code><small>{stands(f, at)}</small></button>{/each}
                {#if t.file}<button type="button" class="ma-could is-word" onclick={() => put(null)}>None of them, it is missing</button>{/if}
                {#if could.length > cap}<button type="button" class="ma-could is-word" onclick={() => (cap += 200)}>Show {could.length - cap > 200 ? '200 more' : 'all'} of the {count(could.length, 'file')} in the folder</button>{/if}
              {/if}
            </div>
          {/if}
        </div>
      {/each}
    </div>
    {/if}
    {#if group.rest?.length}
      <div class="ma-rest">
        <b>{group.rest.length === 1 ? 'This file is on none of its tracks' : `These ${count(group.rest.length, 'file')} are on none of its tracks`}</b>
        {#each group.rest as f (f)}<code>{@render file(f)}</code>{/each}
        <small>{group.rest.length === 1 ? 'It stays' : 'They stay'} in the list, under Single songs.</small>
      </div>
    {/if}
    {#if now && missing === now.on.length}<p class="cq-hint">None of these files is known to be on it. Press a track to say which file it is.</p>{/if}
  </section>
{/if}

<style>
  section { display: flex; flex-direction: column; gap: 12px; align-items: stretch; }
  section > .cq-btn { align-self: flex-start; }
  h2 { margin: 0; }
  small { display: block; font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  code { font: 14px/1.4 var(--font-mono); color: var(--ink-body); overflow-wrap: anywhere; }
  .ma-dir { color: var(--ink-quiet); }
  .ma-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
  .ma-card { display: flex; flex-direction: column; gap: 3px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .ma-card b { font-size: 17px; line-height: 1.25; overflow-wrap: anywhere; }
  .ma-card em { margin-top: auto; padding-top: 6px; font-style: normal; font-size: 14px; color: var(--ink-body); }
  .ma-card.is-on { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); background: rgba(126, 214, 188, 0.08); }
  .ma-card.is-more { border-style: dashed; }
  .ma-card.is-more[aria-expanded='true'] { background: rgba(8, 12, 16, 0.3); }
  .ma-card:disabled { cursor: default; }
  .ma-find { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; padding: 14px; border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); }
  .ma-find .cq-input { flex: 1 1 180px; width: auto; min-width: 0; }
  .ma-find p { flex: 1 1 100%; margin: 0; }
  .ma-find .ma-none { margin-left: 0; }
  .ma-hit, .ma-could { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 14px; align-items: center; width: 100%; min-height: 44px; padding: 7px 10px; border: 0; border-radius: var(--r-md); background: transparent; color: var(--ink); font: inherit; font-size: 15px; text-align: left; cursor: pointer; }
  .ma-could.is-on { background: rgba(126, 214, 188, 0.1); }
  .ma-could.is-word { font-weight: 700; color: var(--accent-lms); }
  .ma-vers { border: 1px solid var(--line-strong); border-radius: var(--r-lg); overflow: hidden; }
  .ma-ver { display: grid; grid-template-columns: 22px 150px minmax(0, 1fr) auto; gap: 4px 14px; align-items: center; width: 100%; min-height: 58px; padding: 10px 16px; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .ma-vers > :not(:first-child):not(.ma-press) { border-top: 1px solid var(--line); }
  .ma-ver.is-on, .ma-press { background: rgba(126, 214, 188, 0.08); }
  .ma-ver > i { width: 20px; height: 20px; box-sizing: border-box; border-radius: 50%; border: 2px solid var(--ink-quiet); }
  .ma-ver.is-on > i { border: 6px solid var(--accent-lms); }
  .ma-ver b { font-size: 16px; }
  .ma-ver b small { font-weight: 400; }
  .ma-cells { display: flex; gap: clamp(1px, 0.3vw, 4px); min-width: 0; overflow: hidden; }
  .ma-cells i { flex: 0 1 12px; min-width: 1px; height: 18px; border-radius: 3px; background: var(--accent-lms); }
  .ma-cells i.is-no { background: transparent; box-shadow: inset 0 0 0 1.5px var(--ink-quiet); opacity: 0.45; }
  .ma-says { text-align: right; font-size: 15px; color: var(--ink-body); }
  .ma-says small { color: var(--accent-warn); }
  .ma-press { display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; padding: 0 16px 12px 52px; font-size: 15px; color: var(--ink-body); }
  .ma-press select { flex: 1 1 260px; width: auto; min-width: 0; max-width: 460px; font-family: var(--font-ui); }
  .ma-tab { border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); padding: 4px 16px; }
  .ma-row { display: grid; grid-template-columns: 38px minmax(0, 1fr) minmax(0, 1.25fr); gap: 4px 14px; align-items: center; padding: 7px 0; border-top: 1px solid var(--line-faint); font-size: 16px; }
  .ma-row.is-head { border-top: 0; font-size: 14px; font-weight: 700; color: var(--ink-quiet); }
  .ma-row > i { font: 400 15px var(--font-mono); color: var(--ink-quiet); text-align: right; }
  .ma-row.is-miss > div:not(.ma-pop) { color: var(--ink-quiet); }
  .ma-plain { padding: 8px 12px; overflow-wrap: anywhere; }
  .ma-file { display: grid; grid-template-columns: minmax(0, 1fr) 16px; gap: 10px; align-items: center; width: 100%; min-height: 44px; padding: 6px 12px; border: 1px solid var(--line); border-radius: var(--r-md); background: var(--fill); color: var(--ink-body); font: 14px/1.35 var(--font-mono); text-align: left; overflow-wrap: anywhere; cursor: pointer; }
  .ma-file::after { content: ''; width: 9px; height: 9px; border: solid var(--ink-quiet); border-width: 0 2px 2px 0; transform: translateY(-3px) rotate(45deg); }
  .ma-file[aria-expanded='true']::after { transform: translateY(2px) rotate(225deg); }
  .ma-file.is-none { border-style: dashed; border-color: var(--line-strong); background: transparent; font-family: inherit; font-size: 15px; }
  .ma-file.is-none b { color: var(--accent-warn); }
  .ma-pop { grid-column: 2 / -1; display: flex; flex-direction: column; margin: 2px 0 8px; padding: 8px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--bg-panel); }
  .ma-pop p { margin: 4px 10px 8px; font-size: 15px; font-weight: 700; }
  .ma-pop .cq-hint { padding: 4px 10px 8px; }
  .ma-rest { padding: 12px 16px; border: 1px dashed var(--line-strong); border-radius: var(--r-lg); }
  .ma-fault { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; }
  .ma-fault p { margin: 0; flex: 1 1 260px; }
  .ma-wait { display: flex; flex-direction: column; gap: 1px; border: 1px solid var(--line-strong); border-radius: var(--r-lg); overflow: hidden; }
  .ma-wait i { height: 58px; background: rgba(8, 12, 16, 0.3); }
  .ma-press :global(.as) { flex: none; }
  .ma-rest b { display: block; margin-bottom: 4px; }
  .ma-rest code { display: block; line-height: 1.6; }
  @media (hover: hover) {
    .ma-card:not(:disabled):not(.is-on):hover, .ma-ver:not(:disabled):not(.is-on):hover, .ma-hit:not(:disabled):hover, .ma-could:hover, .ma-file:not(:disabled):hover { background: var(--fill-raised); }
  }
  @media (max-width: 640px) {
    .ma-cards { grid-template-columns: minmax(0, 1fr); }
    .ma-ver { grid-template-columns: 22px minmax(0, 1fr) auto; padding: 10px 12px; }
    .ma-cells { grid-column: 2 / -1; grid-row: 2; }
    .ma-press { padding: 0 12px 12px 48px; }
    .ma-tab { padding: 4px 12px; }
    .ma-row { grid-template-columns: 34px minmax(0, 1fr); gap: 4px 12px; }
    .ma-row > :nth-child(3), .ma-pop { grid-column: 2; }
    .ma-row.is-head > :last-child { display: none; }
    .ma-could { grid-template-columns: minmax(0, 1fr); }
  }
</style>
