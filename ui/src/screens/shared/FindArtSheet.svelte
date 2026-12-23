<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Find a cover… / Find a picture… (decision 0063; FindArt.dc.html, option A, canvas version
     161): every service asked at once, what they offer in one grid, largest first, each with
     its size, service and kind; chips narrow it to one service; a service still answering says
     so, and one without its key, switched off or refusing says why. The choice is written at
     once, as the button says (decision 0064; canvas version 165): the album's Changes can undo a cover, and an artist's page put back its files. In
     Edit, the cover chosen goes back to Edit instead, saved with its other changes. Given an
     artist's biographies, it is the artist's Change (decision 0080; canvas version 216): the
     pictures, then the biographies found, one ticked each, saved together. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { current, pokeJobs } from '../../lib/library.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed, why } from '../../lib/toast.svelte.js';
  import { pickBio } from '../../lib/artists.svelte.js';

  /**
   * @typedef {{ id: string, url: string, width: number, height: number, bytes: number, png?: boolean,
   *   source: string, kind: string, note: string, credit: Record<string, string> | null }} Candidate
   * @typedef {{ id: string, name: string, state: string, note: string }} Source
   * @typedef {{ upload?: string, path?: string, name: string, width: number, height: number, url: string }} Picked
   */

  /** @type {{ kind: 'cover' | 'artist', name: string, sub?: string, folder?: string, mbid?: string, files?: number,
   *   now?: string | null, pick?: (cover: Picked) => void, pickNote?: string, heading?: string, close: () => void, done?: () => void,
   *   bios?: import('../../lib/artists.svelte.js').Bio[] | null, bioNow?: string }} */
  let { kind, name, sub = '', folder = '', mbid = '', files = 0, now = null, pick, pickNote = '', heading = '', close, done, bios = null, bioNow = '' } = $props();
  // The artist's Change: its biographies too, saved with the picture (decision 0080).
  const choosing = $derived(kind === 'artist' && bios !== null);
  let bio = $state('');
  $effect.pre(() => {
    if (!bio) bio = bioNow;
  });

  const library = current()?.id;
  let topic = $state(/** @type {'picture' | 'background'} */ ('picture'));
  /** @type {Source[]} */
  let sources = $state([]);
  /** Each service's state: asking, done, or why it gave nothing. @type {Record<string, { state: 'asking' | 'done' | 'failed', why?: string }>} */
  let asked = $state({});
  /** @type {Candidate[]} */
  let found = $state([]);
  let only = $state('all');
  let chosen = $state(/** @type {string | null} */ (null));
  let busy = $state(false);
  let round = 0;
  /** @type {HTMLInputElement | undefined} */
  let picker = $state();

  const cover = $derived(kind === 'cover');
  const what = $derived(cover ? 'cover' : topic);
  const base = $derived(cover ? `/api/libraries/${library}/album/art` : `/api/libraries/${library}/artists/art`);
  /** @param {Record<string, string>} extra */
  const query = (extra) => new URLSearchParams(cover ? { folder, ...extra } : { mbid, topic, ...extra });

  async function load() {
    const mine = ++round;
    sources = [];
    asked = {};
    found = [];
    only = 'all';
    chosen = null;
    const listed = await api(`${base}/sources?${query({})}`);
    if (mine !== round) return;
    if (!isOk(listed.status)) {
      failed(listed, cover ? 'The covers couldn’t be looked for' : 'The pictures couldn’t be looked for');
      return;
    }
    sources = listed.data.sources ?? [];
    for (const s of sources) {
      if (s.state !== 'ready') continue;
      asked[s.id] = { state: 'asking' };
      api(`${base}?${query({ source: s.id })}`).then((result) => {
        if (mine !== round) return;
        if (isOk(result.status)) {
          found = [...found, ...(result.data.candidates ?? [])];
          asked[s.id] = { state: 'done' };
        } else {
          asked[s.id] = { state: 'failed', why: why(result).text };
        }
      });
    }
  }
  onMount(load);

  const label = (/** @type {string} */ id) => sources.find((s) => s.id === id)?.name ?? id;
  // Largest first, narrowed to one service by a chip.
  const shown = $derived(found.filter((c) => only === 'all' || c.source === only).sort((a, b) => b.width * b.height - a.width * a.height));
  const chips = $derived([
    { id: 'all', name: 'All', n: found.length },
    ...sources.filter((s) => found.some((c) => c.source === s.id)).map((s) => ({ id: s.id, name: s.name, n: found.filter((c) => c.source === s.id).length })),
  ]);
  const asking = $derived(sources.filter((s) => asked[s.id]?.state === 'asking'));
  // A service that can't be asked, or gave nothing it could use, says why.
  const said = $derived([
    ...sources.filter((s) => s.state !== 'ready').map((s) => `${s.name}: ${s.note}`),
    ...sources.filter((s) => asked[s.id]?.state === 'failed').map((s) => `${s.name}: ${asked[s.id]?.why ?? ''}`),
    ...sources.filter((s) => asked[s.id]?.state === 'done' && !found.some((c) => c.source === s.id)).map((s) => `${s.name}: nothing for ${cover ? 'this album' : 'this artist'}.`),
  ]);
  const KINDS = /** @type {Record<string, string>} */ ({ front: 'Front', back: 'Back', booklet: 'Booklet', medium: 'Disc', tray: 'Tray', picture: '', background: '' });
  /** @param {Candidate} c */
  function meta(c) {
    const kindName = cover ? (KINDS[c.kind] ?? c.kind.charAt(0).toUpperCase() + c.kind.slice(1)) : '';
    return [label(c.source), kindName, c.note, c.credit?.licence ?? ''].filter(Boolean).join(' · ');
  }
  /** @param {Candidate} c */
  function warn(c) {
    if (Math.min(c.width, c.height) < 500) return 'smaller than 500 px';
    if (cover && Math.abs(c.width - c.height) / Math.max(c.width, c.height) > 0.05) return 'not square';
    return '';
  }
  const selected = $derived(found.find((c) => c.id === chosen) ?? null);
  const title = $derived(heading ? heading : cover ? `Find a cover for ${name}` : topic === 'picture' ? `Find a picture of ${name}` : `Find a background for ${name}`);
  // From Edit the cover goes back to Edit; elsewhere what is chosen is written at once (0064).
  const useLabel = $derived(choosing ? 'Save' : cover ? (pick ? 'Use this cover' : 'Write this cover') : topic === 'picture' ? 'Write this picture' : 'Write this background');
  const footNote = $derived(
    cover
      ? pick
        ? pickNote || 'It goes into Edit with your other changes; nothing is written until you save.'
        : `Written now into the album’s ${files ? `${files} ${files === 1 ? 'file' : 'files'}` : 'files'} and its cover file. The album’s Changes can undo it.`
      : pickNote || `Written now into ${name}’s folder as ${topic === 'picture' ? 'folder.jpg and artist.jpg' : 'fanart.jpg'}. Put back, on the artist’s page, removes it.`,
  );

  /** A job started to write what was chosen: said, and Jobs shows it at once. */
  async function writing(/** @type {any} */ job) {
    say(`${job ? startedOf(job, name) : `Started: write the ${what} of ${name}`}${cover ? ' · its Changes can undo it' : ''}`);
    await pokeJobs();
    done?.();
    close();
  }

  async function use() {
    if (choosing) return save();
    if (!selected || busy) return;
    busy = true;
    if (cover && pick) {
      // From Edit: back to Edit, saved with its other changes.
      const result = await api(`${base}/choose`, { folder, id: selected.id });
      busy = false;
      if (!isOk(result.status)) {
        failed(result, 'The cover wasn’t chosen');
        return;
      }
      const got = result.data;
      pick({ ...got.cover, name: got.name, width: got.width, height: got.height, url: selected.url });
      close();
      return;
    }
    const result = cover ? await api(`${base}/write`, { folder, id: selected.id }) : await api(`${base}/choose`, { mbid, topic, id: selected.id });
    busy = false;
    if (!isOk(result.status)) {
      failed(result, `The ${what} wasn’t written`);
      return;
    }
    await writing(result.data.job);
  }

  /** The artist's Change: the picture ticked, and the biography, each only when changed. */
  async function save() {
    if (busy) return;
    busy = true;
    if (bio && bio !== bioNow) {
      const result = await pickBio(mbid, bio);
      if (!isOk(result.status)) {
        busy = false;
        failed(result, 'The biography wasn’t changed');
        return;
      }
    }
    if (selected) {
      const result = await api(`${base}/choose`, { mbid, topic: 'picture', id: selected.id });
      if (!isOk(result.status)) {
        busy = false;
        failed(result, 'The picture wasn’t changed');
        return;
      }
    }
    busy = false;
    say(`${name}: ${[selected ? 'picture' : '', bio !== bioNow ? 'biography' : ''].filter(Boolean).join(' and ') || 'nothing'} changed`);
    await pokeJobs();
    done?.();
    close();
  }

  async function upload() {
    const file = picker?.files?.[0];
    if (!file || busy) return;
    busy = true;
    const target = cover ? '/api/uploads' : `${base}/upload?${query({})}`;
    let response;
    try {
      response = await fetch(target, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': file.type }, body: file });
    } catch {
      response = null;
    }
    const data = response ? await response.json().catch(() => ({})) : {};
    const result = { status: response?.status ?? 0, data };
    if (picker) picker.value = '';
    if (!isOk(result.status)) {
      busy = false;
      failed(result, `The ${what} wasn’t uploaded`);
      return;
    }
    if (cover && pick) {
      busy = false;
      pick({ upload: data.upload, name: file.name, width: data.width, height: data.height, url: `/api/uploads/${data.upload}` });
      close();
      return;
    }
    let job = result.data.job;
    if (cover) {
      // Uploaded, then written at once into the album, as one chosen is.
      const wrote = await api(`${base}/write`, { folder, upload: data.upload });
      busy = false;
      if (!isOk(wrote.status)) {
        failed(wrote, 'The cover wasn’t written');
        return;
      }
      job = wrote.data.job;
    }
    busy = false;
    await writing(job);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<!-- Above Edit's own dialog, when it opens from there. -->
<button type="button" class="cq-scrim" style="z-index: 31;" aria-label="Close" onclick={close}></button>
<div class="fa-sheet" role="dialog" aria-modal="true" aria-labelledby="fa-title" tabindex="-1">
  <div class="fa-head">
    {#if now}<img class="fa-now {cover ? '' : 'is-round'}" src={now} alt="Now" />{:else}<span class="fa-now {cover ? '' : 'is-round'}" aria-hidden="true"></span>{/if}
    <div style="min-width: 0;">
      <h2 id="fa-title">{title}</h2>
      <p class="cq-hint">{sub || 'Every service asked at once'}</p>
    </div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
  </div>

  {#if choosing}
    <div class="ta-sechead"><h3>Picture</h3><span>{found.length ? `${found.length} found, largest first` : asking.length ? 'asking…' : 'none found'}</span></div>
  {:else if !cover}
    <div class="cq-seg" role="tablist" aria-label="Kind" style="align-self: flex-start;">
      {#each [['picture', 'Picture'], ['background', 'Background']] as [id, text] (id)}
        <button
          type="button"
          role="tab"
          class={topic === id ? 'is-on' : ''}
          aria-selected={topic === id ? 'true' : 'false'}
          onclick={() => {
            if (topic === id) return;
            topic = /** @type {'picture' | 'background'} */ (id);
            load();
          }}>{text}</button
        >
      {/each}
    </div>
  {/if}

  <div class="fa-tools">
    {#if found.length}
      <div class="fa-chips" role="group" aria-label="Services">
        {#each chips as c (c.id)}
          <button type="button" class="fa-chip {only === c.id ? 'is-on' : ''}" aria-pressed={only === c.id ? 'true' : 'false'} onclick={() => (only = c.id)}>{c.name} <b>{c.n}</b></button>
        {/each}
      </div>
    {/if}
    {#each asking as s (s.id)}<span class="fa-ask"><span class="fa-spin" aria-hidden="true"></span>Asking {s.name}…</span>{/each}
  </div>
  {#if said.length}
    <ul class="fa-said">
      {#each said as line, i (i)}<li>{line}</li>{/each}
    </ul>
  {/if}

  {#if shown.length}
    <div class="fa-grid {!cover && topic === 'background' ? 'is-wide' : ''}">
      {#each shown as c (c.id)}
        {@const w = warn(c)}
        <button type="button" class="fa-card {chosen === c.id ? 'is-on' : ''} {!cover && topic === 'background' ? 'is-wide' : ''}" aria-pressed={chosen === c.id ? 'true' : 'false'} onclick={() => (chosen = c.id)}>
          <img src={c.url} alt="" loading="lazy" />
          <span class="fa-card__size">{c.width} × {c.height}</span>
          <span class="fa-card__meta">{meta(c)}</span>
          {#if w}<span class="fa-warn">{w}</span>{/if}
        </button>
      {/each}
    </div>
  {:else if !asking.length && sources.length}
    <p class="cq-hint" style="margin: 0;">No service has {cover ? 'a cover for this album' : topic === 'picture' ? 'a picture of this artist' : 'a background for this artist'}. Upload one instead.</p>
  {/if}

  {#if choosing && bios}
    <section class="ta-sec" aria-label="Biographies found">
      <div class="ta-sechead"><h3>Biography</h3><span>{bios.length} found</span></div>
      {#if bios.length}
        <div class="cq-stack" role="radiogroup" aria-label="Biographies" style="gap: 8px;">
          {#each bios as b (b.source)}
            <button type="button" role="radio" aria-checked={bio === b.source ? 'true' : 'false'} class="cq-choice ta-bio {bio === b.source ? 'is-on' : ''}" onclick={() => (bio = b.source)}>
              <span class="cq-radio"></span>
              <span class="ta-text"><strong>{b.source} <small>{b.licence}</small></strong><span class="ta-lines">{b.text}</span></span>
              {#if b.source === bioNow}<span class="ta-badge">Now</span>{/if}
            </button>
          {/each}
        </div>
      {:else}
        <p class="cq-hint" style="margin: 0;">No biography was found yet: Find them, on Home, looks for one.</p>
      {/if}
    </section>
  {/if}

  <div class="fa-foot">
    <p class="cq-hint">{footNote}</p>
    <div class="cq-row" style="gap: 8px;">
      <input bind:this={picker} type="file" accept={cover ? 'image/jpeg,image/png' : 'image/jpeg'} hidden onchange={upload} />
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => picker?.click()}>Upload one</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={(choosing ? !selected && bio === bioNow : !selected) || busy} onclick={use}>{useLabel}</button>
    </div>
  </div>
</div>

<style>
  .fa-sheet { position: fixed; z-index: 32; top: 24px; left: 50%; transform: translateX(-50%); width: min(980px, calc(100% - 32px)); max-height: calc(100dvh - 48px); overflow-y: auto; overscroll-behavior: contain; box-sizing: border-box; padding: 22px 24px 0; border-radius: var(--r-card); background: var(--bg-panel); box-shadow: var(--lift-modal), var(--ring-strong); display: flex; flex-direction: column; gap: 16px; }
  .fa-head { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 4px 16px; align-items: center; }
  .fa-now { width: 64px; height: 64px; border-radius: 10px; object-fit: cover; display: block; background: var(--fill); }
  .fa-now.is-round { border-radius: 50%; }
  .fa-head h2 { margin: 0; font-size: 22px; overflow-wrap: anywhere; }
  .fa-head .cq-hint { margin: 2px 0 0; }
  .fa-tools { display: flex; flex-wrap: wrap; gap: 10px 12px; align-items: center; }
  .fa-tools:empty { display: none; }
  .fa-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .fa-chip { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; padding: 0 12px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: transparent; color: var(--ink-muted); font: inherit; font-size: 14px; cursor: pointer; }
  .fa-chip.is-on { background: var(--fill-raised); color: var(--ink); box-shadow: var(--ring-ink); }
  .fa-chip b { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .fa-ask { display: inline-flex; align-items: center; gap: 8px; font-size: 14px; color: var(--ink-quiet); }
  .fa-spin { width: 12px; height: 12px; border-radius: 50%; border: 2px solid var(--line-strong); border-top-color: var(--accent-lms); animation: fa-turn 0.9s linear infinite; }
  @keyframes fa-turn { to { transform: rotate(360deg); } }
  .fa-said { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 2px; font-size: 14px; color: var(--ink-quiet); }
  .fa-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .fa-grid.is-wide { grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); }
  .fa-card { display: flex; flex-direction: column; gap: 6px; padding: 8px; border-radius: 14px; border: 1px solid var(--line); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; min-width: 0; }
  .fa-card.is-on { border-color: var(--accent-lms); box-shadow: 0 0 0 2px var(--accent-lms); }
  .fa-card img { width: 100%; aspect-ratio: 1; object-fit: cover; border-radius: 8px; display: block; background: var(--fill); }
  .fa-card.is-wide img { aspect-ratio: 16 / 9; }
  .fa-card__size { font: 600 13px var(--font-mono); color: var(--ink); }
  .fa-card__meta { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .fa-warn { font: 600 12px var(--font-mono); color: var(--accent-warn); }
  .fa-foot { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 16px; padding: 12px 0 18px; border-top: 1px solid var(--line); background: var(--bg-panel); }
  .fa-foot .cq-hint { margin: 0; flex: 1 1 280px; min-width: 0; }
  @media (max-width: 760px) {
    .fa-sheet { top: 0; left: 0; transform: none; width: 100%; max-height: 100dvh; height: 100dvh; border-radius: 0; padding: 18px 16px 0; box-shadow: none; }
    .fa-head { grid-template-columns: auto minmax(0, 1fr); }
    .fa-head > .cq-btn { grid-column: 1 / -1; justify-self: start; }
    .fa-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .fa-grid.is-wide { grid-template-columns: minmax(0, 1fr); }
  }
</style>
