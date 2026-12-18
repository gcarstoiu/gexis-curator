<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Artists in the preview (ArtistInfo.dc.html, canvas version 101; decision 0044): what was
     found for each, with its credits and the files it gets in its own folder, written only
     when applied. Its picture, background and biography wait apart, each applied or removed on
     its own (decision 0064; Artists64.dc.html, canvas version 165). -->
<script>
  import { untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { current } from '../../lib/library.svelte.js';
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';
  import ConfirmSheet from '../shared/ConfirmSheet.svelte';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { artists, loadArtists, writeArtists, dismiss, pictureUrl, plannedFiles, waitingOf, TOPIC_FILES } from '../../lib/artists.svelte.js';

  /** @typedef {import('../../lib/artists.svelte.js').Artist} Artist */
  /** @typedef {import('../../lib/artists.svelte.js').Topic} Topic */

  // Once the library is known: a page opened directly mounts before it.
  $effect(() => {
    if (current()?.id) untrack(loadArtists);
  });
  const waiting = $derived(artists.list.filter((a) => a.state === 'found' && a.folder && waitingOf(a).length));
  let sel = $state(/** @type {number | null} */ (null));
  const cur = $derived(waiting.find((a) => a.id === sel) ?? waiting[0] ?? null);
  const items = $derived(waiting.reduce((n, a) => n + waitingOf(a).length, 0));
  const files = $derived(waiting.reduce((n, a) => n + plannedFiles(a).length, 0));
  /** What Apply asks about: every item, or one of the artist shown. @type {{ all: true } | { topic: Topic } | null} */
  let asking = $state(null);

  const WORDS = /** @type {Record<Topic, [string, string]>} */ ({ picture: ['Picture', 'picture'], background: ['Background', 'background'], bio: ['Biography', 'biography'] });
  /** What of an artist still waits, in a few words. @param {Artist} a */
  const what = (a) => waitingOf(a).map((t) => WORDS[t][1]).join(', ').replace(/^./, (c) => c.toUpperCase());
  /** Where a topic came from: its source, size and credit. @param {Artist} a @param {Topic} t */
  function meta(a, t) {
    const d = a.detail ?? {};
    if (t === 'bio') return [d.bio?.source ? `From ${d.bio.source}` : '', d.bio?.licence ?? ''].filter(Boolean).join(' · ');
    const f = t === 'picture' ? d.picture : d.background;
    const size = f?.width && f?.height ? `${f.width} × ${f.height}` : '';
    return [f?.source ? `From ${f.source}` : '', size, f?.licence ?? '', f?.author ? `by ${f.author}` : ''].filter(Boolean).join(' · ');
  }

  async function writeAll() {
    const result = await writeArtists();
    if (isOk(result.status)) say(`Writing ${items} ${items === 1 ? 'item' : 'items'} · Put back removes them`);
    else failed(result, 'Nothing was written');
  }
  /** @param {Topic} t */
  async function writeOne(t) {
    if (!cur?.id) return;
    const name = cur.name;
    const result = await writeArtists([cur.id], [t]);
    if (isOk(result.status)) say(`Writing ${name}’s ${WORDS[t][1]} · Put back removes it`);
    else failed(result, `${name}’s ${WORDS[t][1]} wasn’t written`);
  }
  /** @param {Topic} t */
  async function removeOne(t) {
    if (!cur?.id) return;
    const name = cur.name;
    const result = await dismiss(cur.id, [t]);
    if (!isOk(result.status)) {
      failed(result, `${name}’s ${WORDS[t][1]} wasn’t removed from the preview`);
      return;
    }
    say(`${name}’s ${WORDS[t][1]} removed from the preview · not looked up again until you ask`);
  }
</script>

{#if waiting.length}
  <section class="cq-stack" style="gap: 12px;" aria-label="Artists in the preview" id="artists">
    <div class="cq-row" style="justify-content: space-between;">
      <SectionLabel count={waiting.length}>Artists</SectionLabel>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (asking = { all: true })}>Apply {items} {items === 1 ? 'item' : 'items'}</button>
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
        <div class="cq-card" style="gap: 12px;">
          <h2 class="cq-h2" style="margin: 0;">{cur.name}</h2>
          <p class="cq-hint" style="margin: 0;">Written into {cur.folder}/ when applied. A file already there is kept, unless the curator wrote it and it is unchanged.</p>
          {#each waitingOf(cur) as t (t)}
            {@const url = t === 'bio' ? null : pictureUrl(cur, t)}
            <div class="ap-part {t === 'bio' ? 'is-text' : ''}">
              {#if t !== 'bio'}
                {#if url}<img class="ap-thumb {t === 'background' ? 'is-wide' : ''}" src={url} alt={`${WORDS[t][0]} of ${cur.name}`} />{:else}<span class="ap-thumb is-none">none</span>{/if}
              {/if}
              <div class="ap-body">
                <strong>{WORDS[t][0]}</strong>
                <span class="ap-meta">{meta(cur, t)}</span>
                {#if t === 'bio' && cur.detail?.bio}<p class="ai-bio" style="margin: 0;">{cur.detail.bio.text.length > 700 ? cur.detail.bio.text.slice(0, 700) + '…' : cur.detail.bio.text}</p>{/if}
                <span class="ap-files">{TOPIC_FILES[t].join(', ')}</span>
                <div class="cq-row ap-acts">
                  <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = { topic: t })}>Apply {WORDS[t][1]}</button>
                  <button type="button" class="cq-btn cq-btn--ghost" onclick={() => removeOne(t)}>Remove</button>
                </div>
              </div>
            </div>
          {/each}
          {#if cur.has.length}<p class="cq-hint" style="margin: 0;">Already in its folder: {cur.has.join(', ')}.</p>{/if}
          {#if cur.detail?.write_error}<p class="cq-hint cq-warn" style="margin: 0;">Not written last time: {cur.detail.write_error}</p>{/if}
          <p class="cq-hint" style="margin: 0;">folder.jpg is what Jellyfin and Plex look for, artist.jpg what Lyrion and Gexis Player look for; artist.nfo holds the biography and its credits. Put back, on the artist’s page, removes them.</p>
        </div>
      {/if}
    </div>
  </section>
{/if}

{#if asking}
  {@const one = 'topic' in asking ? asking.topic : null}
  <ConfirmSheet
    title={one ? `Write ${cur?.name ?? 'this artist'}’s ${WORDS[one][1]}?` : `Write ${items} ${items === 1 ? 'item' : 'items'}?`}
    lines={[
      one
        ? `${plannedFiles(cur ?? /** @type {any} */ ({ detail: {}, has: [] }), [one]).join(', ') || TOPIC_FILES[one].join(', ')} into ${cur?.folder}/.`
        : `${files} ${files === 1 ? 'file goes' : 'files go'} into the artists’ own folders: pictures, backgrounds and biographies, as the preview shows them.`,
      'A file already there is kept, unless the curator wrote it and it is unchanged. Put back, on the artist’s page, removes what was written.',
    ]}
    confirm={one ? `Write the ${WORDS[one][1]}` : 'Write them'}
    go={one ? () => writeOne(one) : writeAll}
    close={() => (asking = null)}
  />
{/if}

<style>
  .ap-part { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 14px; padding: 14px; border-radius: 14px; background: var(--fill); }
  .ap-part.is-text { grid-template-columns: minmax(0, 1fr); }
  .ap-thumb { width: 120px; height: 120px; border-radius: 12px; object-fit: cover; display: grid; place-items: center; background: var(--fill-card); color: var(--ink-quiet); font-size: 13px; }
  .ap-thumb.is-wide { height: 68px; }
  .ap-body { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .ap-body strong { font-size: 16px; }
  .ap-meta { font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .ap-files { font: 600 13px var(--font-mono); color: var(--ink-muted); }
  .ap-acts { gap: 8px; margin-top: 4px; }
  .ap-acts .cq-btn { min-height: 36px; padding: 0 12px; font-size: 14px; }
  @media (max-width: 760px) {
    .ap-part { grid-template-columns: 88px minmax(0, 1fr); }
    .ap-thumb { width: 88px; height: 88px; }
    .ap-thumb.is-wide { height: 50px; }
  }
</style>
