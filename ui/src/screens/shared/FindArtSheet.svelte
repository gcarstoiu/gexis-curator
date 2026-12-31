<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Find a cover… / Find a picture… (decision 0063; FindArt.dc.html, option A, canvas version
     161): every service asked at once, what they offer in one grid, largest first, each with
     its size, service and kind; chips narrow it to one service; a service still answering says
     so, and one without its key, switched off or refusing says why. The choice is written at
     once, as the button says (decision 0064; canvas version 165): the album's Changes can undo a cover, and an artist's page put back its files. In
     Edit, the cover chosen goes back to Edit instead, saved with its other changes. Given an
     artist's biographies, it is the artist's Change (decision 0080; canvas version 216): the
     pictures, then the biographies found, one ticked each, saved together. An artist can be
     looked for under another name (rc.30 findings, decision 0112; R30-picture.dc.html): one of
     those a compound name is made of, or any typed, as the MusicBrainz artist picked for it or
     by the name alone; and a picture's address pasted. What is found is this artist's. -->
<script>
  import { onMount } from 'svelte';
  import { OWN, api, isOk } from '../../lib/api.js';
  import { current, pokeJobs } from '../../lib/library.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed, why, sentence } from '../../lib/toast.svelte.js';
  import { pickBio } from '../../lib/artists.svelte.js';
  import { onTop } from '../../lib/onTop.js';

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
  /** Each service's state: asking, done, or why it gave nothing. @type {Record<string, { state: 'asking' | 'done' | 'failed', why?: string, none?: boolean, unread?: number, refused?: number }>} */
  let asked = $state({});
  /** @type {Candidate[]} */
  let found = $state([]);
  let only = $state('all');
  let chosen = $state(/** @type {string | null} */ (null));
  let busy = $state(false);
  let round = 0;
  /** @type {HTMLInputElement | undefined} */
  let picker = $state();

  // Whom to look for in the artist's place: a name, and which of MusicBrainz's artists has it.
  /** @typedef {{ mbid: string, name: string, about: string, same: boolean }} Named */
  let typed = $state('');
  let looked = $state('');
  let parts = $state(/** @type {string[]} */ ([]));
  let named = $state(/** @type {Named[]} */ ([]));
  let as = $state('');
  let naming = $state(false);
  let nameFault = $state('');
  // Biographies of the one looked for, offered beside the artist's own.
  let others = $state(/** @type {{ of: string, name: string, bios: import('../../lib/artists.svelte.js').Bio[] }} */ ({ of: '', name: '', bios: [] }));
  // Pictures the user brought by their address, kept as others are looked for.
  /** @type {Candidate[]} */
  let pasted = $state([]);
  let address = $state('');
  let addressFault = $state('');
  let fetching = $state(false);
  // The user's own pictures in the artist's folder, which stay unless they say otherwise; and
  // the names one is written under there.
  let theirs = $state(/** @type {string[]} */ ([]));
  let writes = $state(/** @type {string[]} */ ([]));
  // The one there players look for first: the curator's, where it stands beside the user's own.
  let first = $state(/** @type {import('../../lib/artists.svelte.js').First | null} */ (null));
  let inPlace = $state(false);
  const stays = $derived(theirs.length > 0 && !inPlace);
  /** @param {string[]} items */
  const andList = (items) => (items.length > 1 ? `${items.slice(0, -1).join(', ')} and ${items.at(-1)}` : (items[0] ?? ''));

  const cover = $derived(kind === 'cover');
  const what = $derived(cover ? 'cover' : topic);
  const base = $derived(cover ? `/api/libraries/${library}/album/art` : `/api/libraries/${library}/artists/art`);
  /** @param {Record<string, string>} extra */
  const query = (extra) => new URLSearchParams(cover ? { folder, ...extra } : { mbid, topic, ...(looked ? { name: looked, as } : {}), ...extra });

  async function load() {
    const mine = ++round;
    sources = [];
    asked = {};
    found = [...pasted];
    only = 'all';
    chosen = null;
    const listed = await api(`${base}/sources?${query({})}`);
    if (mine !== round) return;
    if (!isOk(listed.status)) {
      failed(listed, cover ? 'The covers couldn’t be looked for' : 'The pictures couldn’t be looked for');
      return;
    }
    sources = listed.data.sources ?? [];
    theirs = listed.data.own ?? [];
    writes = listed.data.writes ?? [];
    first = listed.data.first ?? null;
    for (const s of sources) {
      if (s.state !== 'ready') continue;
      asked[s.id] = { state: 'asking' };
      api(`${base}?${query({ source: s.id })}`).then((result) => {
        if (mine !== round) return;
        if (isOk(result.status)) {
          // One that two services offer is shown once, as the first of them gave it.
          const had = new Set(found.map((c) => c.id));
          found = [...found, .../** @type {Candidate[]} */ (result.data.candidates ?? []).filter((c) => !had.has(c.id))];
          asked[s.id] = { state: 'done', none: !result.data.candidates?.length, unread: result.data.unread ?? 0, refused: result.data.refused ?? 0 };
        } else {
          asked[s.id] = { state: 'failed', why: why(result).text };
        }
      });
    }
  }
  onMount(() => {
    load();
    if (kind !== 'artist') return;
    typed = name;
    api(`${base}/names?${new URLSearchParams({ mbid })}`).then((r) => {
      if (isOk(r.status)) parts = r.data.parts ?? [];
    });
  });

  /** Look for another name: which of MusicBrainz's artists have it, then every service. @param {string} text */
  async function lookFor(text) {
    const wanted = text.trim();
    typed = text;
    nameFault = '';
    named = [];
    as = '';
    others = { of: '', name: '', bios: [] };
    looked = wanted && wanted !== name ? wanted : '';
    if (!looked) return load();
    naming = true;
    const asked = looked;
    const result = await api(`${base}/names?${new URLSearchParams({ mbid, name: asked })}`);
    if (asked !== looked) return;
    naming = false;
    if (isOk(result.status)) named = result.data.artists ?? [];
    else nameFault = sentence(result, 'MusicBrainz couldn’t be asked.');
    // The one MusicBrainz ranks first of that very name; else the name alone.
    as = named[0]?.same ? named[0].mbid : '';
    load();
    if (choosing && as) loadBios();
  }
  /** @param {string} id */
  function pickNamed(id) {
    if (as === id) return;
    as = id;
    others = { of: '', name: '', bios: [] };
    load();
    if (choosing && as) loadBios();
  }
  async function loadBios() {
    const of = as;
    const result = await api(`${base}/bios?${new URLSearchParams({ mbid, as: of })}`);
    if (of === as && isOk(result.status)) others = { of, name: named.find((n) => n.mbid === of)?.name ?? looked, bios: result.data.bios ?? [] };
  }
  async function fetchAddress() {
    if (fetching || !address.trim()) return;
    fetching = true;
    addressFault = '';
    const result = await api('/api/find-art/address', { url: address.trim() });
    fetching = false;
    if (!isOk(result.status)) {
      addressFault = sentence(result, 'The picture couldn’t be fetched. Try again.');
      return;
    }
    const got = /** @type {Candidate} */ (result.data.candidate);
    pasted = [got, ...pasted.filter((c) => c.id !== got.id)];
    found = [got, ...found.filter((c) => c.id !== got.id)];
    only = 'all';
    chosen = got.id;
    address = '';
  }

  const label = (/** @type {string} */ id) => sources.find((s) => s.id === id)?.name ?? id;
  // The services' own first, largest first; then the web's as its search ranks them, where the
  // largest is seldom the one looked for. One pasted leads. Narrowed to one service by a chip.
  const isPasted = (/** @type {Candidate} */ c) => pasted.some((p) => p.id === c.id);
  const shown = $derived(
    found
      .filter((c) => only === 'all' || c.source === only)
      .map((c, i) => ({ c, i, web: c.source === 'web' }))
      .sort((a, b) => Number(isPasted(b.c)) - Number(isPasted(a.c)) || Number(a.web) - Number(b.web) || (a.web ? a.i - b.i : b.c.width * b.c.height - a.c.width * a.c.height))
      .map((x) => x.c),
  );
  const chips = $derived([
    { id: 'all', name: 'All', n: found.length },
    ...sources.filter((s) => found.some((c) => c.source === s.id)).map((s) => ({ id: s.id, name: s.name, n: found.filter((c) => c.source === s.id).length })),
  ]);
  const whom = $derived(looked || name);
  // The web without a search of the user's: said with a way to look oneself.
  const webOff = $derived(sources.some((s) => s.id === 'web' && s.state !== 'ready'));
  const lookSelf = $derived(`https://duckduckgo.com/?${new URLSearchParams({ q: `${cover ? [sub.split(' · ')[0], name].filter(Boolean).join(' ') + ' cover' : whom + ' musician'}`, iax: 'images', ia: 'images' })}`);
  const asking = $derived(sources.filter((s) => asked[s.id]?.state === 'asking'));
  // A service that can't be asked, or gave nothing it could use, says why.
  const said = $derived([
    ...sources.filter((s) => s.state !== 'ready' && s.id !== 'web').map((s) => `${s.name}: ${s.note}`),
    ...sources.filter((s) => asked[s.id]?.state === 'failed').map((s) => `${s.name}: ${asked[s.id]?.why ?? ''}`),
    // One the service lists and didn't give just now isn't the same as one it doesn't have.
    ...sources.filter((s) => asked[s.id]?.none && asked[s.id]?.unread).map((s) => `${s.name}: has ${asked[s.id]?.unread === 1 ? 'one' : 'some'}, but ${asked[s.id]?.unread === 1 ? 'it' : 'they'} couldn’t be read now. Try again later.`),
    ...sources.filter((s) => asked[s.id]?.none && !asked[s.id]?.unread && asked[s.id]?.refused).map((s) => `${s.name}: has ${asked[s.id]?.refused === 1 ? 'one' : 'some'}, but ${asked[s.id]?.refused === 1 ? 'it is' : 'they are'} too large or not a JPEG or PNG, so ${asked[s.id]?.refused === 1 ? 'it can’t' : 'they can’t'} be used.`),
    ...sources.filter((s) => asked[s.id]?.none && !asked[s.id]?.unread && !asked[s.id]?.refused).map((s) => `${s.name}: nothing for ${cover ? 'this album' : looked ? looked : 'this artist'}.`),
  ]);
  const KINDS = /** @type {Record<string, string>} */ ({ front: 'Front', back: 'Back', booklet: 'Booklet', medium: 'Disc', tray: 'Tray', picture: '', background: '' });
  /** @param {Candidate} c */
  function meta(c) {
    const kindName = cover ? (KINDS[c.kind] ?? c.kind.charAt(0).toUpperCase() + c.kind.slice(1)) : '';
    return [label(c.source), kindName, c.note, c.credit?.licence ?? ''].filter(Boolean).join(' · ');
  }
  /** @param {Candidate} c */
  function warn(c) {
    if (!c.width || !c.height) return '';
    if (Math.min(c.width, c.height) < 500) return 'smaller than 500 px';
    if (cover && Math.abs(c.width - c.height) / Math.max(c.width, c.height) > 0.05) return 'not square';
    return '';
  }
  // The artist's own biographies, then those of the one looked for in its place.
  const everyBio = $derived([
    ...(bios ?? []).map((b) => ({ key: b.source, b, of: '' })),
    ...others.bios.map((b) => ({ key: `${b.source}|${others.of}`, b, of: others.name })),
  ]);
  const selected = $derived(found.find((c) => c.id === chosen) ?? null);
  const title = $derived(heading ? heading : cover ? `Find a cover for ${name}` : topic === 'picture' ? `Find a picture of ${name}` : `Find a background for ${name}`);
  // From Edit the cover goes back to Edit; elsewhere what is chosen is written at once (0064).
  const useLabel = $derived(choosing || (!cover && theirs.length) ? 'Save' : cover ? (pick ? 'Use this cover' : 'Write this cover') : topic === 'picture' ? 'Write this picture' : 'Write this background');

  // The biography ticked, where it is another one: its source, and whose it is where another
  // was looked for.
  const newBio = $derived.by(() => {
    if (!choosing || !bio || bio === bioNow) return null;
    const [source, of] = bio.split('|');
    return { bio: source, ...(of ? { as: of } : {}) };
  });
  /** What a picture is chosen or uploaded with: in place of the user's own, and the biography. */
  const together = () => ({ ...(theirs.length && inPlace ? { replace: true } : {}), ...newBio });
  const KEPT = $derived(newBio ? `The picture is kept for ${name}, not written: the folder’s own pictures stay. The biography changed.` : `Kept for ${name}, not written: the folder’s own pictures stay.`);
  const footNote = $derived(
    cover
      ? pick
        ? pickNote || 'It goes into Edit with your other changes; nothing is written until you save.'
        : `Written now into the album’s ${files ? `${files} ${files === 1 ? 'file' : 'files'}` : 'files'} and its cover file. The album’s Changes can undo it.`
      : stays
        ? !choosing || selected
          ? `The ${topic === 'picture' ? 'picture' : 'background'} is kept in the curator for ${name}, and not written.`
          : newBio
            ? 'The picture stays as it is: only the biography changes.'
            : ''
        : (!theirs.length && pickNote) || `Written now into ${name}’s folder as ${andList(writes) || (topic === 'picture' ? 'folder.jpg and artist.jpg' : 'fanart.jpg')}. Put back, on the artist’s page, removes it.`,
  );

  /** A job started to write what was chosen: said, and Jobs shows it at once. A picture that
   * the user's own stay in place of is kept only. */
  async function writing(/** @type {any} */ job, /** @type {string[]} */ own = []) {
    say(own.length ? KEPT : `${job ? startedOf(job, name) : `Started: write the ${what} of ${name}`}${cover ? ' · its Changes can undo it' : ''}`);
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
    const result = cover ? await api(`${base}/write`, { folder, id: selected.id }) : await api(`${base}/choose`, { mbid, topic, id: selected.id, ...together() });
    busy = false;
    if (!isOk(result.status)) {
      failed(result, `The ${what} wasn’t written`);
      return;
    }
    await writing(result.data.job, result.data.own);
  }

  /** The artist's Change: the picture ticked, and the biography, each only when changed, both
   * in one request. */
  async function save() {
    if (busy) return;
    busy = true;
    if (newBio && !selected) {
      const result = await pickBio(mbid, newBio.bio, newBio.as);
      if (!isOk(result.status)) {
        busy = false;
        failed(result, 'The biography wasn’t changed');
        return;
      }
    }
    let own = [];
    if (selected) {
      const result = await api(`${base}/choose`, { mbid, topic: 'picture', id: selected.id, ...together() });
      if (!isOk(result.status)) {
        busy = false;
        failed(result, newBio ? 'Nothing was changed' : 'The picture wasn’t changed');
        return;
      }
      own = result.data.own ?? [];
    }
    busy = false;
    say(own.length ? KEPT : `${name}: ${[selected ? 'picture' : '', bio !== bioNow ? 'biography' : ''].filter(Boolean).join(' and ') || 'nothing'} changed`);
    await pokeJobs();
    done?.();
    close();
  }

  async function upload() {
    const file = picker?.files?.[0];
    if (!file || busy) return;
    busy = true;
    const target = cover ? '/api/uploads' : `${base}/upload?${query(/** @type {any} */ (together()))}`;
    let response;
    try {
      response = await fetch(target, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': file.type, ...OWN }, body: file });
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
    await writing(job, result.data.own);
  }
</script>

<!-- Above Edit's own dialog, when it opens from there. -->
<button type="button" class="cq-scrim" style="z-index: 31;" aria-label="Close" onclick={close}></button>
<div class="fa-sheet" role="dialog" aria-modal="true" aria-labelledby="fa-title" tabindex="-1" style="outline: none;" use:onTop={close}>
  <div class="fa-head">
    {#if now}<img class="fa-now {cover ? '' : 'is-round'}" src={now} alt="Now" />{:else}<span class="fa-now {cover ? '' : 'is-round'}" aria-hidden="true"></span>{/if}
    <div style="min-width: 0;">
      <h2 id="fa-title">{title}</h2>
      <p class="cq-hint">{sub || 'Every service asked at once'}</p>
    </div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
  </div>

  {#if !cover}
    <div class="cq-stack" style="gap: 8px;">
      <form class="fn-look" onsubmit={(event) => (event.preventDefault(), lookFor(typed))}>
        <label class="fn-lbl" for="fn-name">Look for</label>
        <input id="fn-name" class="cq-input" type="text" autocomplete="off" spellcheck="false" bind:value={typed} />
        <button type="submit" class="cq-btn cq-btn--quiet" disabled={naming}>Search</button>
      </form>
      {#if parts.length}
        <div class="fa-chips" role="group" aria-label="The names in it">
          {#each new Set([name, ...parts]) as p (p)}<button type="button" class="fa-chip {whom === p ? 'is-on' : ''}" aria-pressed={whom === p ? 'true' : 'false'} onclick={() => lookFor(p)}>{p}</button>{/each}
        </div>
      {/if}
      {#if naming}<p class="cq-hint" role="status" style="margin: 0;">Asking MusicBrainz who has that name…</p>{/if}
      {#if nameFault}<p class="cq-hint cq-warn" style="margin: 0;">{nameFault} Looked for by the name alone.</p>{/if}
      {#if looked && !naming && named.length}
        <p class="fn-lbl">{named[0].same ? (named.filter((n) => n.same).length === 1 ? 'MusicBrainz has one of that name.' : `MusicBrainz has ${named.length} of that name. Which one?`) : 'MusicBrainz has none of that very name. One of these?'}</p>
        <div class="fn-who" role="radiogroup" aria-label="Which artist">
          {#each named as n (n.mbid)}
            <button type="button" role="radio" aria-checked={as === n.mbid ? 'true' : 'false'} class="cq-choice {as === n.mbid ? 'is-on' : ''}" onclick={() => pickNamed(n.mbid)}><span class="cq-radio" aria-hidden="true"></span><span>{n.name}<small>{n.about || 'nothing more is known'}</small></span></button>
          {/each}
          <button type="button" role="radio" aria-checked={as === '' ? 'true' : 'false'} class="cq-choice {as === '' ? 'is-on' : ''}" onclick={() => pickNamed('')}><span class="cq-radio" aria-hidden="true"></span><span>{named.length === 1 ? 'Not this one' : 'None of them'}<small>look by the name alone</small></span></button>
        </div>
      {:else if looked && !naming && !nameFault}
        <p class="cq-hint" style="margin: 0;">MusicBrainz knows no one of that name: looked for by the name alone.</p>
      {/if}
    </div>
  {/if}
  {#if choosing}
    <div class="ta-sechead"><h3>Picture</h3><span>{found.length ? `${found.length} found` : asking.length ? 'asking…' : 'none found'}</span></div>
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
            theirs = [];
            inPlace = false;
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
  {#if said.length || webOff}
    <ul class="fa-said">
      {#each said as line, i (i)}<li>{line}</li>{/each}
      {#if webOff}<li>The web: no search is set for it, in Settings → Services and keys. <a href={lookSelf} target="_blank" rel="noopener noreferrer">Look on the web yourself ↗</a> and paste the picture’s address below.</li>{/if}
    </ul>
  {/if}

  {#if shown.length}
    <div class="fa-grid {!cover && topic === 'background' ? 'is-wide' : ''}">
      {#each shown as c (c.id)}
        {@const w = warn(c)}
        <button type="button" class="fa-card {chosen === c.id ? 'is-on' : ''} {!cover && topic === 'background' ? 'is-wide' : ''}" aria-pressed={chosen === c.id ? 'true' : 'false'} onclick={() => (chosen = c.id)}>
          <img src={c.url} alt="" loading="lazy" />
          <span class="fa-card__size">{c.width && c.height ? `${c.width} × ${c.height}` : 'size not said'}</span>
          <span class="fa-card__meta">{meta(c)}</span>
          {#if w}<span class="fa-warn">{w}</span>{/if}
        </button>
      {/each}
    </div>
  {:else if !asking.length && sources.length}
    {@const unread = sources.some((s) => asked[s.id]?.unread)}
    {@const refused = sources.some((s) => asked[s.id]?.refused)}
    <p class="cq-hint" style="margin: 0;">{unread ? 'None could be read just now' : refused ? `Some services have ${cover ? 'covers' : 'pictures'}, but none can be used` : `No service has ${cover ? 'a cover for this album' : topic === 'picture' ? 'a picture of this artist' : 'a background for this artist'}`}. Upload one, or paste one’s address.</p>
  {/if}

  <form class="cq-stack" style="gap: 6px;" onsubmit={(event) => (event.preventDefault(), fetchAddress())}>
    <label class="fn-lbl" for="fn-address">Or a picture’s address, copied from a page</label>
    <div class="fn-paste">
      <input id="fn-address" class="cq-input {addressFault ? 'is-bad' : ''}" type="url" placeholder="https://" autocomplete="off" aria-invalid={addressFault ? 'true' : 'false'} bind:value={address} />
      <button type="submit" class="cq-btn cq-btn--quiet" disabled={fetching || !address.trim()}>{fetching ? 'Fetching…' : 'Fetch it'}</button>
    </div>
    {#if addressFault}<p class="cq-fielderr" role="alert" style="margin: 0;">{addressFault}</p>{/if}
  </form>

  {#if choosing && bios}
    <section class="ta-sec" aria-label="Biographies found">
      <div class="ta-sechead"><h3>Biography</h3><span>{everyBio.length} found</span></div>
      {#if everyBio.length}
        <div class="cq-stack" role="radiogroup" aria-label="Biographies" style="gap: 8px;">
          {#each everyBio as { key, b, of } (key)}
            <button type="button" role="radio" aria-checked={bio === key ? 'true' : 'false'} class="cq-choice ta-bio {bio === key ? 'is-on' : ''}" onclick={() => (bio = key)}>
              <span class="cq-radio"></span>
              <span class="ta-text"><strong>{b.source}{of ? ` · of ${of}` : ''} <small>{b.licence}</small></strong><span class="ta-lines">{b.text}</span></span>
              {#if key === bioNow}<span class="ta-badge">Now</span>{/if}
            </button>
          {/each}
        </div>
      {:else}
        <p class="cq-hint" style="margin: 0;">No biography was found yet. Artist pictures, in Library, looks for one; or look for another name above.</p>
      {/if}
    </section>
  {/if}

  {#if !cover && theirs.length}
    <div class="fa-own">
      <p>{name}’s folder has {theirs.length === 1 ? 'a picture' : 'pictures'} of your own: {andList(theirs)}. {first && !first.own ? `Players look for ${first.name} first, which the curator wrote.` : `Players show ${theirs.length === 1 ? 'it' : 'those'}.`}</p>
      <button type="button" class="cq-checkrow cq-checkrow--plain {inPlace ? 'is-on' : ''}" role="checkbox" aria-checked={inPlace ? 'true' : 'false'} onclick={() => (inPlace = !inPlace)}
        ><span class="cq-check__box" aria-hidden="true"></span><span style="text-align: left;">Put this one in {theirs.length === 1 ? 'its' : 'their'} place. Put back brings yours back.</span></button
      >
    </div>
  {/if}

  <div class="fa-foot">
    <p class="cq-hint">{footNote}</p>
    <div class="cq-row" style="gap: 8px;">
      <input bind:this={picker} type="file" accept={cover ? 'image/jpeg,image/png' : 'image/jpeg,image/png,image/webp'} hidden onchange={upload} />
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
  .fa-said a { color: var(--accent-lms); font-weight: 600; }
  .fa-own { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); font-size: 15px; }
  .fa-own p { flex: 1 1 320px; margin: 0; overflow-wrap: anywhere; }
  .fn-lbl { margin: 0; font-size: 14px; color: var(--ink-quiet); }
  .fn-look { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 8px 12px; align-items: center; }
  .fn-paste { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
  .fn-look input, .fn-paste input { width: 100%; box-sizing: border-box; }
  .fn-who { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 8px; }
  .fn-who small { display: block; font-size: 13px; color: var(--ink-quiet); }
  .fn-who button { font-size: 15px; }
  .fa-foot { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 16px; padding: 12px 0 18px; border-top: 1px solid var(--line); background: var(--bg-panel); }
  .fa-foot .cq-hint { margin: 0; flex: 1 1 280px; min-width: 0; }
  @media (max-width: 760px) {
    .fa-sheet { top: 0; left: 0; transform: none; width: 100%; max-height: 100dvh; height: 100dvh; border-radius: 0; padding: 18px 16px 0; box-shadow: none; }
    .fn-look { grid-template-columns: minmax(0, 1fr) auto; }
    .fn-look label { grid-column: 1 / -1; }
    .fa-head { grid-template-columns: auto minmax(0, 1fr); }
    .fa-head > .cq-btn { grid-column: 1 / -1; justify-self: start; }
    .fa-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .fa-grid.is-wide { grid-template-columns: minmax(0, 1fr); }
  }
</style>
