<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Edit an album by hand (design/screens/K-ByHand.dc.html and Library.dc.html, canvas
     versions 77 to 83; decision 0040): its fields, its tracks and its cover. Nothing is
     written here: the changes are worked out from the files by the library's worker and
     wait in the preview, like a match's, and can be put back once applied. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { current } from '../../lib/library.svelte.js';
  import { loadProposals } from '../../lib/matching.svelte.js';
  import { loadAlbums, loadAlbum, coverUrl, sendEdit } from '../../lib/albums.svelte.js';
  import { TEMPLATE, NAMING, pathFor } from '../../lib/names.js';
  import Explorer from './Explorer.svelte';

  /** @type {{ folder: string, close: () => void, browse?: boolean }} */
  let { folder, close, browse = false } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const ALBUM = /** @type {const} */ (['album', 'albumartist', 'year', 'genre']);
  const TRACK = /** @type {const} */ (['disc', 'track', 'title', 'artist']);
  const library = $derived(current());

  let detail = $state(/** @type {import('../../lib/albums.svelte.js').Detail | null} */ (null));
  let proposed = $state(/** @type {Record<string, Record<string, any>>} */ ({}));
  let loaded = $state(false);
  // What the fields start at: the files' tags, or what waits in the preview for them.
  let start = $state(/** @type {{ album: Record<string, string>, mixed: Record<string, boolean>, tracks: Record<string, Record<string, string>> }} */ ({ album: {}, mixed: {}, tracks: {} }));
  let album = $state(/** @type {Record<string, string>} */ ({}));
  let tracks = $state(/** @type {Record<string, Record<string, string>>} */ ({}));
  /** @type {{ path?: string, upload?: string, name: string, width: number, height: number, url: string } | null} */
  let cover = $state(null);
  // svelte-ignore state_referenced_locally
  let browsing = $state(browse);
  let busy = $state(false);
  let fault = $state('');
  /** @type {HTMLInputElement | undefined} */
  let picker = $state();

  /** @param {any} v */
  const text = (v) => (v === null || v === undefined || v === 0 ? '' : String(v));

  onMount(async () => {
    dialog?.focus();
    const data = await loadAlbum(folder);
    if (!data) {
      fault = 'The album can’t be opened. It may have moved since the page was loaded.';
      loaded = true;
      return;
    }
    detail = /** @type {import('../../lib/albums.svelte.js').Detail} */ (data);
    // An album waiting in the preview is edited as it will be once applied.
    if (data.proposal && ['sure', 'picked', 'edited'].includes(data.proposal.state)) {
      const { status, data: full } = await api(`/api/proposals/${data.proposal.id}`);
      if (status === 200 && full.proposal.chosen) {
        /** @type {Record<string, Record<string, any>>} */
        const out = {};
        for (const c of full.proposal.chosen.changes) out[c.file] = Object.fromEntries(c.tags.map((/** @type {any} */ t) => [t.field, t.to]));
        proposed = out;
      }
    }
    /** @type {Record<string, Record<string, string>>} */
    const per = {};
    // A file that can't be read can't be edited: the album waits until it is set aside.
    for (const f of data.files.filter((/** @type {any} */ x) => !x.error && !x.ignored)) {
      const tags = { ...f.tags, ...(proposed[f.name] ?? {}) };
      per[f.name] = Object.fromEntries(TRACK.map((k) => [k, text(tags[k])]));
      per[f.name]._album = text(tags.album);
      per[f.name]._albumartist = text(tags.albumartist);
      per[f.name]._year = text(tags.year);
      per[f.name]._genre = text(tags.genre);
    }
    /** @type {Record<string, string>} */
    const shared = {};
    /** @type {Record<string, boolean>} */
    const mixed = {};
    for (const k of ALBUM) {
      const values = [...new Set(Object.values(per).map((t) => t['_' + k]))];
      mixed[k] = values.length > 1;
      shared[k] = values.length === 1 ? values[0] : '';
    }
    start = { album: shared, mixed, tracks: per };
    album = { ...shared };
    tracks = Object.fromEntries(Object.entries(per).map(([name, t]) => [name, Object.fromEntries(TRACK.map((k) => [k, t[k]]))]));
    loaded = true;
  });

  const names = $derived(Object.keys(tracks));
  /** The album fields changed: a mixed one only once something is typed. */
  const albumChanges = $derived(
    Object.fromEntries(ALBUM.filter((k) => (start.mixed[k] ? album[k] !== '' : album[k] !== start.album[k])).map((k) => [k, album[k]])),
  );
  const trackChanges = $derived(
    Object.fromEntries(
      names
        .map((name) => [name, Object.fromEntries(TRACK.filter((k) => tracks[name][k] !== start.tracks[name]?.[k]).map((k) => [k, tracks[name][k]]))])
        .filter(([, t]) => Object.keys(t).length),
    ),
  );
  const changed = $derived(Object.keys(albumChanges).length + Object.values(trackChanges).reduce((n, t) => n + Object.keys(t).length, 0) + (cover ? 1 : 0));
  /** @param {string} name @param {string} key */
  const isChanged = (name, key) => tracks[name]?.[key] !== start.tracks[name]?.[key];
  /** @param {string} key */
  const albumChanged = (key) => key in albumChanges;

  // Where the first file would go: names change only when the edit touches what they are made from.
  const renames = $derived([...Object.keys(albumChanges), ...Object.values(trackChanges).flatMap((t) => Object.keys(t))].some((k) => NAMING.includes(k)));
  const firstPath = $derived.by(() => {
    const name = names[0];
    if (!name || !detail) return '';
    /** @type {Record<string, string>} */
    const fields = {
      ...Object.fromEntries(ALBUM.map((k) => [k, album[k] || (start.mixed[k] ? start.tracks[name]['_' + k] : '')])),
      ...tracks[name],
    };
    // As the service names it: without an album artist, the album's most common track artist.
    if (!fields.albumartist) {
      const seen = new Map();
      for (const t of Object.values(tracks)) if (t.artist) seen.set(t.artist, (seen.get(t.artist) ?? 0) + 1);
      fields.albumartist = [...seen.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))[0]?.[0] ?? '';
    }
    return pathFor(library?.template ?? TEMPLATE, fields, name.slice(name.lastIndexOf('.')).toLowerCase());
  });
  const matched = $derived(!!detail?.matched);
  // Files left as they are don't count: the worker skips them.
  const unreadable = $derived((detail?.files ?? []).filter((f) => f.error && !f.ignored).map((f) => f.name));
  const hasCover = $derived(!!detail && (!!detail.cover_file || detail.embedded > 0));
  const nowCover = $derived(detail && hasCover ? coverUrl(detail) : null);

  /** @param {string} file */
  const nice = (file) => file.replace(/^\d+[\s._-]*/, '').replace(/\.\w+$/, '').replace(/[_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  function numberThem() {
    names.forEach((name, i) => (tracks[name].track = String(i + 1)));
  }
  function titleThem() {
    for (const name of names) if (!tracks[name].title) tracks[name].title = nice(name);
  }
  function artistOnAll() {
    const artist = album.albumartist || start.album.albumartist;
    if (!artist) return;
    for (const name of names) tracks[name].artist = artist;
  }

  /** @param {{ path: string, name?: string, width?: number, height?: number }} chosen */
  function pickCover(chosen) {
    cover = {
      path: chosen.path,
      name: chosen.name ?? chosen.path.slice(chosen.path.lastIndexOf('/') + 1),
      width: chosen.width ?? 0,
      height: chosen.height ?? 0,
      url: `/api/browse/image?${new URLSearchParams({ path: chosen.path })}`,
    };
    browsing = false;
  }
  async function upload() {
    const file = picker?.files?.[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      fault = 'Choose a JPEG or PNG image.';
      return;
    }
    fault = '';
    const response = await fetch('/api/uploads', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': file.type }, body: file });
    if (response.status !== 201) {
      fault = response.status === 413 ? 'That image is larger than 32 MB.' : 'That image can’t be used. Choose a JPEG or PNG.';
      return;
    }
    const sent = await response.json();
    cover = { upload: sent.upload, name: file.name, width: sent.width, height: sent.height, url: `/api/uploads/${sent.upload}` };
  }
  const coverLine = $derived.by(() => {
    if (cover) {
      const where = cover.path && detail ? cover.path.replace(`${detail.path}/`, '') : cover.name;
      const saved = (cover.path ?? cover.upload ?? '').toLowerCase().endsWith('.png') ? 'cover.png' : 'cover.jpg';
      return `${where}, ${cover.width} × ${cover.height}. It is embedded in every file and saved as ${saved} in the album’s folder; the original stays where it is.`;
    }
    if (hasCover) return detail?.cover_file ? `${detail.cover_file} in the album’s folder.` : 'Embedded in its files.';
    return 'No image in its folder is named the way players look for a cover. Choose one from the folders, or upload one.';
  });

  async function add() {
    if (busy || !changed || !detail || unreadable.length) return;
    busy = true;
    fault = '';
    const body = {
      folders: [folder],
      album: albumChanges,
      tracks: trackChanges,
      cover: cover ? (cover.upload ? { upload: cover.upload } : { path: cover.path }) : null,
    };
    const result = await sendEdit(body);
    busy = false;
    if (!result.ok) {
      fault = result.reason;
      return;
    }
    await Promise.all([loadAlbums(), loadProposals()]);
    say(`${detail.title} is in the preview with ${changed === 1 ? '1 change' : changed + ' changes'} · nothing is written until the preview is applied`);
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close the editor" onclick={close}></button>
<div class="cq-sheet" role="dialog" aria-modal="true" aria-labelledby="ed-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: nowrap;">
      <div class="cq-stack" style="gap: 4px; min-width: 0;">
        <h2 id="ed-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">Edit {detail?.title ?? ''}</h2>
        <p class="cq-sub" style="margin: 0;">Nothing is written here: the changes go to the preview, like a match’s, and can be put back after they’re applied.</p>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>

    {#if !loaded}
      <p class="cq-hint">Opening the album…</p>
    {:else if detail}
      {#if unreadable.length}
        <p class="cq-fielderr" role="alert" style="margin: 0;">
          {unreadable.join(', ')}
          can’t be read, so the album can’t be edited until {unreadable.length === 1 ? 'it is' : 'they are'} set aside or replaced: the health report’s “Files that can’t be read” says how.
        </p>
      {/if}
      {#if matched}
        <p class="cq-hint" style="margin: 0;">Its tags come from a MusicBrainz release. What you change here stays changed: matching it again later doesn’t put the release’s values back.</p>
      {/if}
      <div class="ed-fields">
        {#each [['album', 'Album', 'ed-wide'], ['albumartist', 'Album artist', 'ed-wide'], ['year', 'Year', ''], ['genre', 'Genre', '']] as [key, label, cls] (key)}
          <label class="cq-field {cls}"
            ><span class="cq-hint">{label}</span><input
              class="cq-input {albumChanged(key) ? 'k-changed' : ''}"
              bind:value={album[key]}
              placeholder={start.mixed[key] ? 'Mixed' : ''}
              inputmode={key === 'year' ? 'numeric' : undefined}
              spellcheck="false"
            /></label
          >
        {/each}
      </div>

      <div class="cq-row" style="justify-content: space-between; flex-wrap: wrap; gap: 8px;">
        <span class="cq-label">Tracks · {names.length} files</span>
        <div class="cq-row" style="gap: 8px; flex-wrap: wrap;">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={numberThem}>Number in file order</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={titleThem}>Titles from file names</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={artistOnAll}>Album artist on every track</button>
        </div>
      </div>
      <div class="cq-stack" style="gap: 10px;">
        <div class="ed-trk is-head"><span class="ed-disc">Disc</span><span class="ed-num">No.</span><span class="ed-title">Title</span><span class="ed-art">Artist</span></div>
        {#each names as name (name)}
          <div class="ed-trk">
            <input class="ed-n ed-disc {isChanged(name, 'disc') ? 'k-changed' : ''}" bind:value={tracks[name].disc} inputmode="numeric" aria-label="Disc of {name}" />
            <input class="ed-n ed-num {isChanged(name, 'track') ? 'k-changed' : ''}" bind:value={tracks[name].track} inputmode="numeric" aria-label="Track number of {name}" />
            <input class="ed-title {isChanged(name, 'title') ? 'k-changed' : ''}" bind:value={tracks[name].title} aria-label="Title of {name}" spellcheck="false" />
            <input class="ed-art {isChanged(name, 'artist') ? 'k-changed' : ''}" bind:value={tracks[name].artist} aria-label="Artist of {name}" spellcheck="false" />
            <span class="ed-file">{name}</span>
          </div>
        {/each}
      </div>

      <span class="cq-label">Cover</span>
      <div class="cq-row" style="gap: 14px; align-items: flex-start; flex-wrap: wrap;">
        {#if cover}
          <img class="ed-thumb k-new" src={cover.url} alt="Chosen cover" />
        {:else if nowCover}
          <img class="ed-thumb" src={nowCover} alt="Cover now" />
        {:else}
          <div class="ed-pick">No cover</div>
        {/if}
        <div class="cq-stack" style="gap: 10px; flex: 1 1 260px; min-width: 0;">
          <p class="cq-hint" style="margin: 0;">{coverLine}</p>
          <div class="cq-row" style="gap: 8px; flex-wrap: wrap;">
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = true)}>{hasCover || cover ? 'Choose another from the folders' : 'Choose from the library’s folders'}</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => picker?.click()}>Upload from this device</button>
            <input bind:this={picker} type="file" accept="image/jpeg,image/png" hidden onchange={upload} />
          </div>
        </div>
      </div>
      {#if browsing}
        <Explorer purpose="cover" start={detail.path} pick={pickCover} cancel={() => (browsing = false)} />
      {/if}

      <p class="cq-sub" style="margin: 0;">
        {#if renames}Names: gives <span class="cq-path">{firstPath}</span>, by the library’s folder and file names.{:else}Names stay as they are; they follow the library’s folder and file names once the album or a track’s title, number or artist changes.{/if}
      </p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}

    <div class="ed-foot">
      <span class="cq-hint">{busy ? 'Working out the changes from the files…' : changed === 0 ? 'No changes yet' : `${changed === 1 ? '1 change' : changed + ' changes'}, marked in teal`}</span>
      <div class="cq-row" style="gap: 10px;">
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !changed || !detail || unreadable.length > 0} onclick={add}>Add to the preview</button>
      </div>
    </div>
  </div>
</div>
