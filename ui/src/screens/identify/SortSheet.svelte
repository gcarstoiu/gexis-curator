<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Sort out a folder of loose tracks (decision 0097), as drawn on the canvas page "Loose
     tracks" (Loose.dc.html): the albums nearly whole among them, what becomes of the single
     tracks and where each goes, and those not recognised. Nothing is written before its
     button, which says what is. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { WAYS } from '../../lib/loose.svelte.js';

  /**
   * @typedef {{ release: string, title: string, artist: string, year: number | null, tracks: number, files: string[], whole: boolean }} Group
   * @typedef {{ folder: string, release: string, title: string | null, artist: string | null, year: number | null, tracks: { file: string, track: number, disc: number }[] }} Home
   * @typedef {{ file: string, to: string | null, title: string | null, artist: string | null, year: number | null }} Go
   * @typedef {{ folder: string, name: string, way: string, ask: boolean, groups: Group[], homes: Home[], unknown: string[], ways: Record<string, { moves: Go[], copies: string[] }>, lands: 'move' | 'copy' | null }} Plan
   */
  /** @type {{ proposal: number, folder: string, oneAlbum: () => void, done: () => void, close: () => void }} */
  let { proposal, folder, oneAlbum, done, close } = $props();
  const STEP = 100;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let plan = $state(/** @type {Plan | null} */ (null));
  let way = $state('together');
  let name = $state('');
  /** The nearly whole albums left among the single tracks. @type {string[]} */
  let among = $state([]);
  /** The albums in Library that don't get the tracks they miss, by folder. @type {string[]} */
  let without = $state([]);
  let cap = $state(8);
  let busy = $state(false);
  let fault = $state('');

  onMount(async () => {
    dialog?.focus();
    const result = await api(`/api/proposals/${proposal}/sort`);
    if (!isOk(result.status)) {
      fault = sentence(result, 'What the folder holds couldn’t be read. Close this and try again.');
      return;
    }
    const found = /** @type {Plan} */ (result.data);
    plan = found;
    way = found.way;
    name = found.name;
  });

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  /** @param {number} x @param {string} one */
  const many = (x, one) => `${n(x)} ${x === 1 ? one : one + 's'}`;
  const leaf = $derived(folder.split('/').pop() || folder);
  const homes = $derived(plan ? plan.homes.filter((h) => !without.includes(h.folder)) : []);
  const homeFiles = $derived(new Set(homes.flatMap((h) => h.tracks.map((t) => t.file))));
  // The albums the folder holds tracks of, less those that go to an album in Library: what is
  // left of one can be too little to be an album of its own (arranging.still_whole).
  const groups = $derived(
    (plan?.groups ?? [])
      .map((g) => ({ ...g, files: g.files.filter((f) => !homeFiles.has(f)) }))
      .filter((g) => g.files.length)
      .map((g) => ({ ...g, whole: g.whole && g.files.length >= 3 && g.files.length * 2 >= g.tracks })),
  );
  const whole = $derived(groups.filter((g) => g.whole));
  const apart = $derived(whole.filter((g) => !among.includes(g.release)));
  const apartFiles = $derived(new Set(apart.flatMap((g) => g.files)));
  const singles = $derived(groups.filter((g) => !apart.includes(g)));
  const singleTracks = $derived(singles.reduce((sum, g) => sum + g.files.length, 0));
  const known = $derived(homeFiles.size + apartFiles.size + singleTracks);
  const elsewhere = $derived((/** @type {string} */ f) => apartFiles.has(f) || homeFiles.has(f));
  const here = $derived(plan?.ways[way] ?? { moves: [], copies: [] });
  const moves = $derived(here.moves.filter((m) => !elsewhere(m.file)));
  const copies = $derived(here.copies.filter((f) => !elsewhere(f)));
  const going = $derived(plan?.lands === 'copy' ? 'copied' : 'moved');
  /** What a track kept together is called. @param {Go} m */
  const called = (m) => [m.title, m.artist, m.year].filter(Boolean).join(' · ');
  const movedOnes = $derived(way === 'together' && !plan?.lands ? apartFiles.size + homeFiles.size : known - copies.length);
  const button = $derived(
    busy
      ? 'Starting…'
      : plan?.lands === 'copy'
        ? `Copy ${many(known - copies.length, 'file')} with new tags`
        : `Write tags to ${many(known - copies.length, 'file')}${movedOnes ? (movedOnes === known - copies.length ? ` and move ${movedOnes === 1 ? 'it' : 'them'}` : `, move ${n(movedOnes)}`) : ''}`,
  );

  /** @param {string} release */
  function flip(release) {
    among = among.includes(release) ? among.filter((r) => r !== release) : [...among, release];
  }
  /** @param {string} at */
  function flipHome(at) {
    without = without.includes(at) ? without.filter((f) => f !== at) : [...without, at];
  }
  /** Which tracks an album in Library misses. @param {Home} h */
  function lacks(h) {
    const discs = h.tracks.some((t) => t.disc > 1);
    const each = h.tracks.map((t) => (discs ? `${t.disc}-${t.track}` : String(t.track)));
    return `${each.length === 1 ? 'track' : 'tracks'} ${each.length === 1 ? each[0] : `${each.slice(0, -1).join(', ')} and ${each[each.length - 1]}`}, which it lacks`;
  }
  async function write() {
    if (busy || !plan) return;
    if (way === 'together' && singleTracks && !name.trim()) {
      fault = 'Write a name for the collection.';
      return;
    }
    busy = true;
    fault = '';
    const body = { ...(plan.ask ? { way } : {}), ...(way === 'together' && name.trim() ? { name } : {}), whole: apart.map((g) => g.release), homes: homes.map((h) => h.folder) };
    const result = await api(`/api/proposals/${proposal}/sort`, body);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'Nothing was written. Try again.');
      return;
    }
    // Worded before the sheet closes: once closed, it no longer has its folder.
    const said = startedOf(result.data.job, leaf);
    done();
    close();
    say(`${said} · progress in Jobs`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && !busy && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="so-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 18px;">
    <div>
      <h2 id="so-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">Loose tracks in {leaf}</h2>
      {#if plan}<p class="cq-sub" style="margin: 4px 0 0;">{many(known + plan.unknown.length, 'file')}, each looked at on its own, by its sound and its tags. {n(known)} of them {known === 1 ? 'was' : 'were'} recognised, from {many(plan.groups.length, 'album')}.</p>{/if}
    </div>
    {#if plan}
      <div class="so-sum">
        {#if apart.length}<div><b>{n(apartFiles.size)}</b><span>{apartFiles.size === 1 ? 'belongs' : 'belong'} to {many(apart.length, 'album')} nearly whole</span></div>{/if}
        {#if homes.length}<div><b>{n(homeFiles.size)}</b><span>missing from {many(homes.length, 'album')} in Library</span></div>{/if}
        <div><b>{n(singleTracks)}</b><span>single {singleTracks === 1 ? 'track' : 'tracks'} of {many(singles.length, 'album')}</span></div>
        <div><b>{n(plan.unknown.length)}</b><span>not recognised</span></div>
      </div>
      {#if whole.length}
        <section class="so-sec">
          <h3>Nearly whole albums</h3>
          <p>Each one ticked becomes an album of its own, in its own folder. Unticked, its tracks go with the single ones.</p>
          <div class="so-list">
            {#each whole as g (g.release)}
              {@const on = !among.includes(g.release)}
              <button type="button" class="so-row" role="checkbox" aria-checked={on ? 'true' : 'false'} onclick={() => flip(g.release)}>
                <span class="so-box {on ? 'is-on' : ''}" aria-hidden="true">{on ? '✓' : ''}</span>
                <span class="so-what">{g.title} · {g.artist}<small>{g.year ? `${g.year} · ` : ''}{g.files.length >= g.tracks ? `all ${n(g.tracks)} tracks are here` : `${n(g.files.length)} of its ${many(g.tracks, 'track')} are here`}</small></span>
                <span class="so-n">{many(g.files.length, 'file')}</span>
              </button>
            {/each}
          </div>
        </section>
      {/if}
      {#if plan.homes.length}
        <section class="so-sec">
          <h3>Missing from albums in Library</h3>
          <p>Each goes into that album’s folder, with its tags. Unticked, it goes with the others.</p>
          <div class="so-list">
            {#each plan.homes as h (h.folder)}
              {@const on = !without.includes(h.folder)}
              <button type="button" class="so-row" role="checkbox" aria-checked={on ? 'true' : 'false'} onclick={() => flipHome(h.folder)}>
                <span class="so-box {on ? 'is-on' : ''}" aria-hidden="true">{on ? '✓' : ''}</span>
                <span class="so-what">{h.title} · {h.artist}<small>{h.year ? `${h.year} · ` : ''}{lacks(h)}</small></span>
                <span class="so-n">{many(h.tracks.length, 'file')}</span>
              </button>
            {/each}
          </div>
        </section>
      {/if}
      {#if singleTracks}
        <section class="so-sec">
          <h3>{singleTracks === 1 ? 'The single track' : `The ${n(singleTracks)} single tracks`}</h3>
          {#if plan.ask}
            <div class="cq-stack" role="radiogroup" aria-label="What becomes of the single tracks" style="gap: 10px;">
              {#each WAYS as [id, title, note] (id)}
                {@const on = id === way}
                <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => (way = id)}
                  ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}{id === plan.way ? ' The library’s setting.' : ''}</span></span></button
                >
              {/each}
            </div>
          {:else}
            <p><strong>{WAYS.find(([id]) => id === way)?.[1]}</strong>, as this library’s setting says. {WAYS.find(([id]) => id === way)?.[2]} Settings → Libraries can change it, or have it asked for each folder.</p>
          {/if}
          {#if way === 'together'}
            <div class="cq-field"><label class="cq-label" for="so-name">The collection’s name</label><input id="so-name" class="cq-input" maxlength="200" disabled={busy} bind:value={name} /></div>
          {/if}
          <div class="so-list">
            <div class="so-go is-head"><span>File now</span><span>{way === 'together' ? 'Its title, artist and year' : 'Where it goes'}</span></div>
            {#each moves.slice(0, cap) as m (m.file)}
              <div class="so-go"><span class="cq-path">{m.file}</span><span class={way === 'together' ? '' : 'cq-path'}>{way === 'together' ? called(m) : (m.to ?? 'stays where it is')}</span></div>
            {/each}
          </div>
          {#if moves.length > cap}
            <p>The first {n(cap)} of {n(moves.length)}. <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (cap += STEP)}>Show {n(Math.min(STEP, moves.length - cap))} more</button></p>
          {/if}
          {#if copies.length}<p>{copies.length === 1 ? '1 file is' : `${n(copies.length)} files are`} the same track as another: {copies.length === 1 ? 'it stays' : 'they stay'} in {leaf}, with {copies.length === 1 ? 'its' : 'their'} tags as they are.</p>{/if}
          {#if way !== 'together'}<p>A track whose name is taken where it would go stays too.</p>{/if}
        </section>
      {/if}
      {#if plan.unknown.length}
        <section class="so-sec">
          <h3>Not recognised</h3>
          <p>{plan.unknown.length === 1 ? '1 file keeps its tags and stays' : `${n(plan.unknown.length)} files keep their tags and stay`} in {leaf}. Edit can name {plan.unknown.length === 1 ? 'it' : 'them'} by hand.</p>
          <details class="so-more"><summary>Show {plan.unknown.length === 1 ? 'it' : 'them'}</summary>{#each plan.unknown.slice(0, 500) as f (f)}<span class="cq-path">{f}</span>{/each}</details>
        </section>
      {/if}
      <p class="cq-hint" style="margin: 0;">{plan.lands ? `What is written is ${going} into the library. ` : ''}Undo puts all of it back: it is in the Changes of each album this makes, in Library.</p>
    {:else if !fault}
      <p class="cq-hint" role="status" style="margin: 0;">Working out what the folder holds…</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="so-foot">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !plan || !known} onclick={write}>{plan ? button : 'Write tags'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => (close(), oneAlbum())}>It is one album</button>
    </div>
  </div>
</div>

<style>
  .so-sum {
    display: flex;
    gap: 10px;
  }
  .so-sum div {
    flex: 1 1 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(8, 12, 16, 0.3);
  }
  .so-sum b {
    font: 700 22px var(--font-mono);
  }
  .so-sum span {
    font-size: 14px;
    color: var(--ink-quiet);
  }
  .so-sec {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .so-sec h3 {
    margin: 0;
    font-size: 16px;
  }
  .so-sec p {
    margin: 0;
    font-size: 14px;
    line-height: var(--lh-body);
    color: var(--ink-quiet);
  }
  .so-sec p strong {
    color: var(--ink);
  }
  .so-list {
    display: flex;
    flex-direction: column;
    border: 1px solid var(--line-strong);
    border-radius: 12px;
    overflow: hidden;
  }
  .so-row {
    display: grid;
    grid-template-columns: 26px minmax(0, 1fr) auto;
    gap: 10px;
    align-items: center;
    min-height: 52px;
    padding: 8px 14px;
    border: 0;
    border-bottom: 1px solid var(--line);
    background: none;
    color: var(--ink);
    font: inherit;
    font-size: 15px;
    text-align: left;
    cursor: pointer;
  }
  .so-row:last-child,
  .so-go:last-child {
    border-bottom: 0;
  }
  .so-row:hover {
    background: var(--fill-card);
  }
  .so-row:focus-visible {
    outline: 2px solid var(--accent-lms);
    outline-offset: -2px;
  }
  .so-what {
    display: flex;
    flex-direction: column;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .so-what small {
    font-size: 13px;
    color: var(--ink-quiet);
  }
  .so-n {
    font: 13px var(--font-mono);
    color: var(--ink-muted);
  }
  .so-box {
    width: 22px;
    height: 22px;
    border-radius: 6px;
    border: 2px solid var(--line-strong);
    display: grid;
    place-items: center;
    font-size: 14px;
  }
  .so-box.is-on {
    background: var(--accent-lms);
    border-color: var(--accent-lms);
    color: #0b1a16;
  }
  .so-go {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr);
    gap: 14px;
    padding: 9px 14px;
    border-bottom: 1px solid var(--line);
    font-size: 14px;
    overflow-wrap: anywhere;
  }
  .so-go.is-head {
    font: 700 12px var(--font-mono);
    color: var(--ink-quiet);
    background: rgba(8, 12, 16, 0.3);
  }
  .so-more summary {
    cursor: pointer;
    font-size: 14px;
    color: var(--ink-muted);
    min-height: 32px;
  }
  .so-more span {
    display: block;
    padding: 3px 0;
    overflow-wrap: anywhere;
  }
  .so-foot {
    position: sticky;
    bottom: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    padding: 12px 0 2px;
    background: var(--bg-panel);
  }
  @media (max-width: 760px) {
    .so-sum {
      flex-direction: column;
    }
    .so-sum div {
      flex-direction: row;
      align-items: baseline;
      gap: 10px;
    }
    .so-go {
      grid-template-columns: minmax(0, 1fr);
      gap: 2px;
    }
    .so-go.is-head {
      display: none;
    }
  }
</style>
