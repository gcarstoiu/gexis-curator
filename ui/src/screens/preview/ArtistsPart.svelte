<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Artists in the preview (ArtistInfo.dc.html, canvas version 101; decision 0044): what was
     found for each, with its credits and the files it gets in its own folder, written only
     when applied, never over a file already there. -->
<script>
  import { untrack } from 'svelte';
  import { current } from '../../lib/library.svelte.js';
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';
  import ConfirmSheet from '../shared/ConfirmSheet.svelte';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { artists, loadArtists, writeArtists, dismiss, pictureUrl, plannedFiles, credits } from '../../lib/artists.svelte.js';

  // Once the library is known: a page opened directly mounts before it.
  $effect(() => {
    if (current()?.id) untrack(loadArtists);
  });
  const waiting = $derived(artists.list.filter((a) => a.state === 'found' && a.folder));
  let sel = $state(/** @type {number | null} */ (null));
  const cur = $derived(waiting.find((a) => a.id === sel) ?? waiting[0] ?? null);
  let asking = $state(/** @type {'' | 'all' | 'one'} */ (''));

  /** What was found, in a few words. @param {import('../../lib/artists.svelte.js').Artist} a */
  function what(a) {
    const d = a.detail ?? {};
    const parts = [d.picture ? 'picture' : '', d.background ? 'background' : '', d.bio ? 'biography' : ''].filter(Boolean);
    return parts.length ? parts.join(', ').replace(/^./, (c) => c.toUpperCase()) : 'Nothing found';
  }
  const files = $derived(waiting.reduce((n, a) => n + plannedFiles(a).length, 0));

  async function writeAll() {
    const result = await writeArtists();
    if (result.status === 202) say(`Writing ${waiting.length} ${waiting.length === 1 ? 'artist' : 'artists'} · nothing already there is replaced`);
    else failed(result, 'Nothing was written');
  }
  async function writeOne() {
    if (!cur?.id) return;
    const name = cur.name;
    const result = await writeArtists([cur.id]);
    if (result.status === 202) say(`Writing ${name} · nothing already there is replaced`);
    else failed(result, `${name} wasn’t written`);
  }
  async function removeOne() {
    if (!cur?.id) return;
    const name = cur.name;
    const result = await dismiss(cur.id);
    if (result.status !== 200) {
      failed(result, `${name} wasn’t removed from the preview`);
      return;
    }
    sel = null;
    say(`${name} removed from the preview · not looked up again until you ask`);
  }
</script>

{#if waiting.length}
  <section class="cq-stack" style="gap: 12px;" aria-label="Artists in the preview" id="artists">
    <div class="cq-row" style="justify-content: space-between;">
      <SectionLabel count={waiting.length}>Artists</SectionLabel>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (asking = 'all')}>Apply {waiting.length} {waiting.length === 1 ? 'artist' : 'artists'}</button>
    </div>
    <div class="ai-cols">
      <div class="cq-card ai-list">
        {#each waiting as a (a.id)}
          {@const url = pictureUrl(a)}
          <button type="button" class="ai-row {cur?.id === a.id ? 'is-on' : ''}" aria-pressed={cur?.id === a.id ? 'true' : 'false'} onclick={() => (sel = a.id)}>
            {#if url}<img class="ai-pic" src={url} alt="" />{:else}<span class="ai-pic is-none">none</span>{/if}
            <span class="cq-stack" style="gap: 2px; min-width: 0;"><strong>{a.name}</strong><span class="cq-hint">{what(a)}</span></span>
            <span class="cq-chip">{plannedFiles(a).length} {plannedFiles(a).length === 1 ? 'file' : 'files'}</span>
          </button>
        {/each}
      </div>
      {#if cur}
        {@const url = pictureUrl(cur)}
        <div class="cq-card" style="gap: 12px;">
          <div class="cq-row" style="justify-content: space-between;"><h2 class="cq-h2">{cur.name}</h2><span class="cq-chip">{plannedFiles(cur).length} files</span></div>
          <div class="ai-ba">
            <div><span class="gx-label">Now</span><div class="ai-big is-none">{cur.has.some((f) => ['folder.jpg', 'artist.jpg'].includes(f)) ? 'Has a picture' : 'No picture'}</div></div>
            <div><span class="gx-label">After</span>{#if url}<img class="ai-big" src={url} alt={'Picture of ' + cur.name} />{:else}<div class="ai-big is-none">No picture found</div>{/if}</div>
          </div>
          {#if cur.detail?.bio}<p class="ai-bio">{cur.detail.bio.text.length > 700 ? cur.detail.bio.text.slice(0, 700) + '…' : cur.detail.bio.text}</p>{/if}
          <p class="cq-hint" style="margin: 0;">{credits(cur)}</p>
          <span class="gx-label">Written into {cur.folder}/</span>
          <div class="ai-files">{#each plannedFiles(cur) as f (f)}<span>{f}</span>{/each}</div>
          {#if cur.has.length}<p class="cq-hint" style="margin: 0;">Already there, and kept as it is: {cur.has.join(', ')}.</p>{/if}
          {#if cur.detail?.write_error}<p class="cq-hint cq-warn" style="margin: 0;">Not written last time: {cur.detail.write_error}</p>{/if}
          <p class="cq-hint" style="margin: 0;">folder.jpg is what Jellyfin and Plex look for, artist.jpg what Lyrion and Gexis Player look for; artist.nfo holds the biography and its credits. Put back removes them.</p>
          <div class="cq-row">
            <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = 'one')}>Apply this artist</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={removeOne}>Remove from the preview</button>
          </div>
        </div>
      {/if}
    </div>
  </section>
{/if}

{#if asking}
  <ConfirmSheet
    title={asking === 'all' ? `Write ${waiting.length} ${waiting.length === 1 ? 'artist' : 'artists'}?` : `Write ${cur?.name ?? 'this artist'}?`}
    lines={[
      asking === 'all'
        ? `${files} ${files === 1 ? 'file goes' : 'files go'} into the artists’ own folders: pictures, backgrounds and biographies, as the preview shows them.`
        : `${plannedFiles(cur ?? /** @type {any} */ ({ detail: {}, has: [] })).join(', ')} into ${cur?.folder}/.`,
      'A file already there is never replaced. Put back, from the artist on the Library page’s By artist view, removes what was written.',
    ]}
    confirm="Write them"
    go={asking === 'all' ? writeAll : writeOne}
    close={() => (asking = '')}
  />
{/if}
