<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Main.dc.html, layout A only (layout="split", embedded):
     the review queue beside the album. Layouts B and C are not built. -->
<script>
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import Artwork from '../lib/ds/Artwork.svelte';
  import { go as goPage } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import AlbumDetail from './review/AlbumDetail.svelte';
  import { ALBUMS, judge, bestIndex, same } from './review/mock.js';

  /** @type {{ startView?: 'detail' | 'list' }} */
  let { startView = 'detail' } = $props();

  let sel = $state('kellee');
  /** @type {Record<string, number>} */
  let pick = $state({});
  // svelte-ignore state_referenced_locally
  let view = $state(startView);
  let modal = $state(false);
  /** @type {string[]} */
  let done = $state([]);
  // The busy banner and the empty queue were switched by the mock-up strip only; the empty queue is also reached when every album is done.
  let banner = $state(false);

  const list = $derived(ALBUMS.filter((a) => !done.includes(a.id)));
  const empty = $derived(list.length === 0);
  const album = $derived(list.find((a) => a.id === sel) || list[0] || ALBUMS[0]);
  const best = $derived(bestIndex(album));
  const ci = $derived(pick[album.id] ?? best);
  const cand = $derived(album.cands[ci]);

  /** @param {string} id */
  function open(id) {
    sel = id;
    view = 'detail';
  }

  /** @param {string} message */
  function finish(message) {
    const i = list.findIndex((a) => a.id === sel);
    const rest = list.filter((a) => a.id !== sel);
    const nextAlbum = rest[Math.min(i, rest.length - 1)];
    done = [...done, sel];
    if (nextAlbum) sel = nextAlbum.id;
    say(message);
  }

  const cur = $derived.by(() => {
    const cards = album.cands.map((c, i) => {
      const j = judge(album, c);
      return {
        title: c.title,
        artist: c.artist,
        meta: c.date + ' · ' + c.country + ' · ' + c.tracks + ' tracks',
        dist: c.dist.toFixed(3),
        fp: c.rows.length ? j.fpOn + ' of ' + album.nfiles + ' files' : '0 of ' + album.nfiles + ' files',
        order: !c.rows.length ? 'not compared' : j.moved === 0 ? 'same as the files' : j.moved + ' files renumbered',
        orderCls: c.rows.length && j.moved > 0 ? 'cq-warn' : '',
        diffs: c.diffs.join(', '),
        best: i === best,
        cls: i === ci ? 'is-sel' : '',
        pick: () => {
          pick = { ...pick, [album.id]: i };
        }
      };
    });
    const rows = cand
      ? cand.rows.map((r, i) => {
          const files = 'files' in album ? album.files : undefined;
          const file = files ? files[i] : String(r.n).padStart(2, '0') + ' · ' + r.tag;
          const tagSays = r.tag && r.tag !== 'tmp' && !same(r.tag, r.title) ? 'tag says ' + r.tag : r.tag === 'tmp' ? 'tag says tmp' : r.tag ? '' : 'no tag';
          return {
            pos: String(r.pos),
            file,
            title: r.title,
            tagSays,
            tagCls: tagSays && tagSays !== 'no tag' ? 'cq-warn' : 'cq-quiet',
            moved: r.n != null && r.pos !== r.n ? 'was ' + r.n : '',
            len: r.len,
            rel: r.rel,
            fp: r.fp === 'match' ? 'matches' : 'no match',
            fpCls: r.fp === 'match' ? 'cq-ok' : 'cq-quiet'
          };
        })
      : [];
    return {
      title: album.title,
      artist: album.artist,
      meta: album.nfiles + ' files · ' + album.fmt,
      why: album.why,
      whyCls: album.warn ? 'cq-chip--warn' : '',
      note: album.note,
      busy: !!('busy' in album && album.busy),
      hasCands: album.cands.length > 0,
      candCount: album.cands.length,
      cards,
      hasRows: rows.length > 0,
      noRows: !!cand && rows.length === 0,
      rows
    };
  });

  const busyAlbum = $derived('busy' in album && !!album.busy);
  const actions = $derived(
    busyAlbum
      ? [
          { label: 'Retry now', cls: 'cq-btn--primary', go: () => say('Retrying ' + album.title + ' now') },
          { label: 'Skip', cls: 'cq-btn--ghost', go: () => finish('Skipped · asked again after the next scan') }
        ]
      : [
          { label: 'Use this release', cls: 'cq-btn--primary', go: () => finish('Sent to the preview · ' + album.title + ', ' + (cand ? cand.date.slice(0, 4) : '')) },
          { label: 'Paste a MusicBrainz link', cls: 'cq-btn--quiet', go: () => (modal = true) },
          { label: 'Skip', cls: 'cq-btn--ghost', go: () => finish('Skipped · asked again after the next scan') }
        ]
  );

  const queue = $derived(
    list.map((a) => ({
      id: a.id,
      title: a.title,
      artist: a.artist,
      why: a.why,
      whyCls: a.warn ? 'cq-chip--warn' : '',
      cls: a.id === album.id ? 'is-sel' : ''
    }))
  );

  function lookUp() {
    modal = false;
    say('Looked up · shown as a candidate when the release is found');
  }
</script>

{#if banner}
  <div class="cq-banner" role="status">
    <span class="cq-dot" aria-hidden="true"></span>
    <span><strong>MusicBrainz is busy.</strong> It refused 2271 requests in the last hour. Matching slows down until it recovers; albums it couldn't answer are retried in the next pass.</span>
  </div>
{/if}

<main class="cq-main">
  {#if empty}
    <div class="cq-empty">
      <h1 class="cq-h1">Nothing waiting for review</h1>
      <p class="cq-sub">Every album from the last scan was matched or is in the preview.</p>
      <p class="cq-mono cq-quiet" style="margin: 0;" data-unwired="ph-matching">Last scan · 14 December · 76 albums</p>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => goPage('preview')}>Open the preview</button>
    </div>
  {:else}
    <div class="cq-split {view === 'list' ? 'v-list' : 'v-detail'}">
      <section class="cq-queue" aria-label="Waiting for review" data-unwired="ph-matching">
        <SectionLabel count={list.length}>Waiting for review</SectionLabel>
        {#each queue as item (item.id)}
          <button type="button" class="cq-qrow {item.cls}" onclick={() => open(item.id)}>
            <Artwork src={null} note={null} size="48px" radius="var(--r-sm)" lift={false} />
            <span style="display: flex; flex-direction: column; gap: 4px; min-width: 0;">
              <span class="cq-qrow__title">{item.title}</span>
              <span class="cq-qrow__meta">{item.artist}</span>
              <span class="cq-chip {item.whyCls}" style="align-self: flex-start;">{item.why}</span>
            </span>
          </button>
        {/each}
      </section>
      <section class="cq-detailwrap cq-stack">
        <button type="button" class="cq-btn cq-btn--ghost cq-back" style="align-self: flex-start;" onclick={() => (view = 'list')}
          >‹ All waiting · {list.length}</button
        >
        <AlbumDetail view={cur} />
        <div class="cq-actions" data-unwired="ph-matching">
          {#each actions as act (act.label)}
            <button type="button" class="cq-btn {act.cls}" onclick={act.go}>{act.label}</button>
          {/each}
        </div>
      </section>
    </div>
  {/if}
</main>

{#if modal}
  <button type="button" class="cq-scrim" aria-label="Cancel" onclick={() => (modal = false)}></button>
  <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="pl-title" data-unwired="ph-matching">
    <h2 class="cq-h2" id="pl-title">Match to a MusicBrainz release</h2>
    <p class="cq-sub" style="margin: 0;">Paste the address of a release page. It is looked up and shown as a candidate, with the same checks as the others.</p>
    <label class="cq-label" for="pl-input">Release address</label>
    <input id="pl-input" class="cq-input" type="url" placeholder="https://musicbrainz.org/release/…" />
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (modal = false)}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" onclick={lookUp}>Look up</button>
    </div>
  </div>
{/if}
