<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The folder explorer (design/screens/Explorer.dc.html, canvas version 83; decision 0040):
     a library's folder, where its copies go, where files that can't be read go (0105), or an
     image for an album's cover, chosen by
     opening folders inside the ones mounted into the container. The service says what may
     be chosen and why not (src/gexis_curator/folders.py). -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { givesBack } from '../../lib/onTop.js';
  import ListWait from './ListWait.svelte';

  /**
   * @typedef {{ name: string, path: string, folders?: number, music?: number, images?: number, why: string,
   *   library: string, open: string, writable?: boolean, into?: string }} Row
   * @typedef {{ name: string, path: string, width: number, height: number, bytes: number }} Picture
   * @typedef {{ folders: number, music: number, images: number, writable: boolean, into: string, why: string, library: string }} Here
   * @typedef {{ path: string | null, crumbs: { name: string, path: string }[], folders: Row[], images: Picture[], more: number, here: Here | null }} Shown
   */
  /** @type {{ purpose: 'library' | 'copies' | 'cover' | 'quarantine', start?: string, exclude?: string,
   *   pick: (chosen: { path: string, writable?: boolean, into?: string, name?: string, width?: number, height?: number }) => void,
   *   cancel: () => void }} */
  let { purpose, start = '', exclude = '', pick, cancel } = $props();

  let shown = $state(/** @type {Shown | null} */ (null));
  let busy = $state(false);
  let lost = $state(false);
  // Not even the mounted folders could be read.
  let failed = $state(false);
  let image = $state(/** @type {Picture | null} */ (null));

  /** @param {string} path */
  async function open(path) {
    busy = true;
    const query = new URLSearchParams({ path, purpose, ...(exclude ? { exclude } : {}) });
    const { status, data } = await api(`/api/browse?${query}`);
    busy = false;
    failed = !isOk(status) && !path;
    if (isOk(status)) {
      shown = /** @type {Shown} */ (data);
      lost = false;
      image = null;
    } else if (path) {
      // A folder that has gone, or one outside the mounts: back to the mounted folders.
      lost = true;
      await open('');
      lost = true;
    }
  }
  onMount(() => open(start));

  /** @param {number} n @param {string} one @param {string} many */
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  /** @param {{ folders?: number, music?: number, images?: number }} c */
  function counts(c) {
    if (c.folders === undefined) return '';
    const bits = [];
    if (c.folders) bits.push(plural(c.folders, 'folder', 'folders'));
    if (c.music) bits.push(plural(c.music, 'music file', 'music files'));
    if (c.images && purpose === 'cover') bits.push(plural(c.images, 'image', 'images'));
    return bits.length ? bits.join(' · ') : 'Empty';
  }
  /** Why a row can't be chosen, in words. @param {{ why: string, library: string }} r */
  function refusal(r) {
    return /** @type {Record<string, string>} */ ({
      taken: `Already the ${r.library} library`,
      inside: `Inside the ${r.library} library`,
      holds: `Holds the ${r.library} library`,
      readonly: purpose === 'quarantine' ? 'Read-only: nothing can be written here' : 'Read-only: copies can’t be written here',
      own: 'This library’s own folder',
      gone: 'Can’t be opened',
    })[r.why] ?? '';
  }
  const atRoot = $derived(!shown?.path);
  const rows = $derived(
    (shown?.folders ?? []).map((r) => {
      const blocked = r.open === 'no' && !!r.why;
      let note = atRoot ? (r.writable ? 'Write access' : 'Read-only') : counts(r);
      if (atRoot && r.into) note += ` · the ${r.into} library`;
      if (r.why) note = r.why === 'holds' ? [counts(r), refusal(r)].filter(Boolean).join(' · ') : refusal(r);
      return { ...r, note, blocked };
    }),
  );
  const here = $derived(shown?.here ?? null);
  const hereLine = $derived.by(() => {
    if (atRoot || !here) {
      return purpose === 'cover'
        ? 'Images can come from any mounted folder; the original stays where it is.'
        : 'Only folders mounted into the container are listed. To use another, add it in the container template.';
    }
    const what = counts(here);
    return purpose === 'cover' ? `Here: ${what}. Music files aren’t listed.` : `This folder: ${what}${here.writable ? '' : ' · read-only'}.`;
  });
  const warn = $derived.by(() => {
    if (lost) return 'That folder can’t be opened any more, so the explorer is back at the mounted folders.';
    if (purpose === 'cover') return image && image.width !== image.height ? 'It isn’t square: players show it cropped or with bars.' : '';
    if (atRoot || !here) return '';
    if (here.why === 'taken') return `Already the ${here.library} library.`;
    if (here.why === 'inside' && purpose === 'quarantine') return `Inside the ${here.library} library, where players find what is in it.`;
    if (here.why === 'inside') return `Inside the ${here.library} library: a folder inside a library can’t be one.`;
    if (here.why === 'holds') return `It holds the ${here.library} library: a library can’t hold another.`;
    if (here.why === 'readonly') return purpose === 'quarantine' ? 'Read-only: nothing can be written here.' : 'Read-only: copies can’t be written here.';
    if (here.why === 'own') return 'This library’s own folder.';
    if (purpose === 'library' && !here.writable) return 'Read-only: a library here can only build a clean copy into another folder.';
    if (purpose === 'copies' && here.into) return `Into the ${here.into} library: written the way it is.`;
    return '';
  });
  const canUse = $derived(purpose === 'cover' ? !!image : !atRoot && !!here && !here.why);

  function use() {
    if (!canUse || !shown?.path) return;
    if (purpose === 'cover' && image) pick({ path: image.path, name: image.name, width: image.width, height: image.height });
    else pick({ path: shown.path, writable: here?.writable, into: here?.into });
  }
  /** @param {number} bytes */
  const size = (bytes) => (bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`);
</script>

<div class="ex" use:givesBack>
  <div class="ex-top">
    {#if !atRoot}
      <button type="button" class="cq-btn cq-btn--ghost ex-up" aria-label="Up one folder" onclick={() => open(shown?.crumbs.at(-2)?.path ?? '')}>‹ Up</button>
    {/if}
    <nav class="ex-crumbs" aria-label="Where you are">
      <button type="button" class="ex-crumb is-root {atRoot ? 'is-here' : ''}" onclick={() => open('')}>Mounted folders</button>
      {#each shown?.crumbs ?? [] as c, i (c.path)}
        {#if i > 0}<span class="ex-sep" aria-hidden="true">/</span>{/if}
        <button type="button" class="ex-crumb {i === (shown?.crumbs.length ?? 0) - 1 ? 'is-here' : ''}" onclick={() => open(c.path)}>{c.name}</button>
      {/each}
    </nav>
  </div>

  <div class="ex-list" aria-busy={busy ? 'true' : 'false'} style="opacity: {busy ? 0.6 : 1};">
    {#if failed || !shown}<div class="ex-empty"><ListWait line what="folders" path="/api/browse" {failed} again={() => open('')} /></div>{/if}
    {#each rows as r (r.path)}
      {#if r.blocked}
        <div class="ex-row is-off" aria-disabled="true"><span class="ex-ico" aria-hidden="true"></span><span class="ex-main"><span class="ex-name">{r.name}</span><span class="cq-hint">{r.note}</span></span><span></span></div>
      {:else}
        <button type="button" class="ex-row" onclick={() => open(r.path)}><span class="ex-ico" aria-hidden="true"></span><span class="ex-main"><span class="ex-name">{r.name}</span>{#if r.note}<span class="cq-hint">{r.note}</span>{/if}</span><span class="ex-chev" aria-hidden="true"></span></button>
      {/if}
    {/each}
    {#if shown?.more}<p class="cq-hint ex-empty">{plural(shown.more, 'more folder', 'more folders')} not listed.</p>{/if}
    {#if purpose === 'cover' && shown?.images.length}
      <div class="ex-imgs" role="radiogroup" aria-label="Images">
        {#each shown.images as im (im.path)}
          <button type="button" role="radio" aria-checked={image?.path === im.path ? 'true' : 'false'} class="ex-img {image?.path === im.path ? 'is-on' : ''}" onclick={() => (image = im)}
            ><img class="ex-thumb" src={`/api/browse/image?${new URLSearchParams({ path: im.path })}`} alt="" loading="lazy" /><span class="ex-name" style="font-size: 13px;">{im.name}</span><span class="cq-hint" style="font-size: 13px;">{im.width} × {im.height} · {size(im.bytes)}</span></button
          >
        {/each}
      </div>
    {/if}
    {#if shown && !atRoot && !rows.length && !(purpose === 'cover' && shown.images.length)}
      <p class="cq-hint ex-empty">{purpose === 'cover' ? 'No folders or images here. Go up, or upload an image from this device instead.' : 'No folders inside.'}</p>
    {/if}
    {#if shown && atRoot && !rows.length}
      <p class="cq-hint ex-empty">No folder the curator can use is mounted yet. Mounts under system paths such as /opt and /var are left out: mount your music at another path, such as /music, then open this page again.</p>
    {/if}
  </div>

  <p class="cq-hint" style="margin: 0;">{hereLine}</p>
  {#if warn}<p class="ex-warn">{warn}</p>{/if}

  <div class="ex-foot">
    <span class="ex-chosen">
      {#if purpose === 'cover'}
        {#if image}Chosen: <b>{image.name}, {image.width} × {image.height}</b>{:else}Choose an image{/if}
      {:else if atRoot}Open a folder, then use it
      {:else}Use <b>{shown?.path}</b>{/if}
    </span>
    <div class="cq-row" style="gap: 10px;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={cancel}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={!canUse} onclick={use}>{purpose === 'cover' ? 'Use this image' : 'Use this folder'}</button>
    </div>
  </div>
</div>
