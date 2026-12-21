<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Main.dc.html, layout A only (layout="split", embedded):
     the review queue beside the album. Layouts B and C are not built. -->
<script>
  import MatchSheet from './shared/MatchSheet.svelte';
  import { current } from '../lib/library.svelte.js';
  import { onMount, untrack } from 'svelte';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import Artwork from '../lib/ds/Artwork.svelte';
  import { go as goPage } from '../lib/router.svelte.js';
  import { say, failed } from '../lib/toast.svelte.js';
  import { when } from '../lib/library.svelte.js';
  import { match, loadDetail, loadProposals, pickRelease, skipAlbum, differs, lastMatch, region, settings, loadSettings, score, needed } from '../lib/matching.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import AlbumDetail from './review/AlbumDetail.svelte';
  import { choosePair } from '../lib/folders.svelte.js';

  // What AcoustID said of each file (rc.13 findings: every file is fingerprinted; the ones
  // it has no confident answer for were shown as "not checked").
  const FINGERPRINT = /** @type {Record<string, string>} */ ({
    matches: 'matches',
    differs: 'differs',
    unknown: 'not known to AcoustID',
    unread: 'couldn’t be read',
    off: 'AcoustID not set up',
  });

  // Albums matching left for the user (Phase 5): their ranked candidates and why.
  // A phone or tablet shows one pane at a time, starting with the list (George, 16 December
  // 2026); a desktop shows both side by side either way.
  /** @type {{ startView?: 'detail' | 'list' }} */
  let { startView = 'list' } = $props();

  const WAITING = ['review', 'working', 'failed'];
  // An album opened from the Library page shows first, on a phone too.
  const focus = untrack(() => match.focus);
  match.focus = null;
  /** @type {number | null} */
  let sel = $state(focus);
  /** @type {Record<number, number>} */
  let pick = $state({});
  // svelte-ignore state_referenced_locally
  let view = $state(focus ? 'detail' : startView);
  let modal = $state(false);
  let link = $state('');

  // The metadata sources switched on, by name, MusicBrainz first (Phase 10): the texts and
  // the paste dialog name them; a candidate says which it comes from.
  let sources = $state(['MusicBrainz']);
  const MB = 'MusicBrainz';
  /** @param {string[]} names @param {string} last */
  const joined = (names, last) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} ${last} ${names[names.length - 1]}`);

  // Matching's settings are the shown library's profile's (decision 0070): asked once it is
  // known, and again when another library is shown.
  $effect(() => {
    const profile = current()?.profile?.id ?? null;
    if (profile !== null) untrack(() => loadSettings(profile));
  });
  // The app keeps the proposals current; opening the page asks once more.
  onMount(async () => {
    loadProposals();
    const { status, data } = await api('/api/plugins');
    if (!isOk(status)) return;
    const on = data.plugins.filter((/** @type {any} */ p) => p.enabled && p.kinds.includes('metadata_source')).map((/** @type {any} */ p) => p.name);
    sources = [...on.filter((/** @type {string} */ n) => n === MB), ...on.filter((/** @type {string} */ n) => n !== MB)];
  });

  const list = $derived(match.proposals.filter((p) => WAITING.includes(p.state)));
  const empty = $derived(match.loaded && list.length === 0);
  const album = $derived(list.find((a) => a.id === sel) ?? list[0] ?? null);
  const detail = $derived(album ? match.details[album.id] : null);
  // The detail again whenever the album's state changes (a pick finished, a retry).
  $effect(() => {
    const a = album;
    if (a) untrack(() => loadDetail(a.id));
  });
  const cands = $derived(/** @type {any[]} */ (detail?.proposal?.candidates ?? []));
  const ci = $derived(album ? Math.min(pick[album.id] ?? 0, Math.max(cands.length - 1, 0)) : 0);
  const cand = $derived(cands[ci] ?? null);

  /** @param {number | null} seconds */
  const clock = (seconds) => (seconds ? `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, '0')}` : '–');

  /** @param {import('../lib/matching.svelte.js').Summary} a */
  function why(a) {
    if (waits(a)) return { text: `Same new folder as ${leaf(a.pair?.with?.[0] ?? '')}`, warn: false };
    if (a.state === 'failed') return { text: /busy|HTTP (429|503)|couldn’t be reached/.test(a.error ?? '') ? 'A service was busy' : 'A source failed', warn: true };
    if (a.state === 'working') return { text: 'Looking up the release', warn: false };
    if (!a.top) return { text: 'No candidate found', warn: true };
    const elsewhere = a.top.source && a.top.source !== MB;
    // Why the album waits; editions as close as each other show on their cards (0069).
    if (!elsewhere && a.top.acoustid.files && a.top.acoustid.agree < a.top.acoustid.files) return { text: `Fingerprints disagree on ${a.top.acoustid.files - a.top.acoustid.agree} files`, warn: true };
    return { text: `Best fit ${score(a.top.distance)}%`, warn: false };
  }

  /** @param {import('../lib/matching.svelte.js').Summary} a */
  function note(a) {
    if (waits(a))
      return `${joined((a.pair?.with ?? []).map(leaf), 'and')} matched the same release, so both would be renamed into one folder, ${a.to?.[0] ?? 'its new one'}. Same new folder is set to Wait for you: choose what happens to the two.`;
    if (a.state === 'failed') return `${a.error ?? 'An outside service didn’t answer'}. The album is tried again in the next match.`;
    if (a.state === 'working') return 'The release you chose is being looked up. The album moves to the preview once it is found.';
    if (!a.top) return `${joined(sources, 'and')} found no release for these files. Paste a link to the right release, or skip the album.`;
    const elsewhere = a.top.source && a.top.source !== MB;
    const agree = !a.top.acoustid.files
      ? ''
      : elsewhere
        ? ` Fingerprints name MusicBrainz recordings, so they can’t confirm a release from ${a.top.source}.`
        : ` Fingerprints agree on ${a.top.acoustid.agree} of ${a.top.acoustid.files} files.`;
    const pickWhy = detail?.proposal?.detail?.pick_error;
    // Not found, or not looked up at all because a service failed: said apart.
    const pickError = !pickWhy ? '' : pickWhy === 'not found' ? ' The release you chose last time wasn’t found.' : ` The release you chose last time couldn’t be looked up: ${pickWhy} Pick it again.`;
    // Within a threshold raised since it was matched, and nothing against it: matched
    // again, it would be chosen without asking.
    const since =
      a.top.distance <= settings.threshold && (elsewhere ? !a.top.acoustid.files : a.top.acoustid.agree === a.top.acoustid.files)
        ? ' The score needed was lowered after this album was matched: matched again, it would be chosen without asking.'
        : '';
    return `The best fit scores ${score(a.top.distance)}%; sure enough is ${needed(settings.threshold)}% or more.${agree}${tied()}${since}${pickError}`;
  }

  // Within this of the best, a candidate is as close as it (0069).
  const TIE = 0.002;
  /** @param {any} c */
  const isTie = (c) => !!cands[0] && c !== cands[0] && Number(c.distance) - Number(cands[0].distance) < TIE;

  /** Editions as close as each other, and what the first two differ in (0069). */
  function tied() {
    const close = cands.filter(isTie);
    if (!close.length) return '';
    if (close.length > 1) return ` ${close.length + 1} editions are as close as each other. Pick the one you have.`;
    const [x, y] = [cands[0], close[0]];
    const apart = /** @type {[string, any, any][]} */ ([
      ['title', x.title, y.title],
      ['year', x.year, y.year],
      ['country', region(x.country), region(y.country)],
      ['label', x.label, y.label],
      ['format', x.media, y.media],
      ['number of tracks', x.tracks, y.tracks],
      ['edition', x.disambiguation, y.disambiguation],
    ])
      .filter(([, one, other]) => (one ?? '') !== (other ?? ''))
      .map(([what]) => what);
    const what = apart.length ? `; they differ in ${joined(apart, 'and')}` : '';
    return ` Two editions are as close as each other${what}. Pick the one you have.`;
  }

  const cur = $derived.by(() => {
    if (!album) return null;
    const files = /** @type {any[]} */ (detail?.files ?? []);
    const named = cands.some((c) => (c.source ?? MB) !== MB);
    const cards = cands.map((c, i) => {
      const elsewhere = (c.source ?? MB) !== MB;
      const moved = (c.files ?? []).filter((/** @type {any} */ f) => f.file_track && f.file_track !== f.track).length;
      return {
        title: c.title ?? '',
        artist: c.artist ?? '',
        meta: [c.year ?? 'no year', region(c.country) || '–', `${c.tracks} tracks`].join(' · '),
        dist: `${score(c.distance)}%`,
        hasFrom: named,
        from: c.source ?? MB,
        fp: elsewhere ? 'can’t be compared: they name MusicBrainz recordings' : c.acoustid.files ? `${c.acoustid.agree} of the ${c.acoustid.files} files AcoustID knows match` : (c.files ?? []).length && (c.files ?? []).every((/** @type {any} */ f) => f.fingerprint === 'off') ? 'AcoustID not set up' : 'AcoustID knows none of these files',
        order: moved === 0 ? 'same as the files' : `${moved} files renumbered`,
        orderCls: moved > 0 ? 'cq-warn' : '',
        diffs: differs(c.penalties ?? {}),
        best: i === 0,
        tie: isTie(c),
        sel: i === ci,
        cls: i === ci ? 'is-sel' : '',
        pick: () => {
          pick = { ...pick, [album.id]: i };
        },
      };
    });
    // Each disc is numbered from 1: on several discs the position says which (rc.9 findings).
    const discs = (cand?.files ?? []).some((/** @type {any} */ r) => (r.disc ?? 1) > 1);
    const rows = (cand?.files ?? []).map((/** @type {any} */ r) => {
      const tag = r.file_title ?? '';
      const same = tag.trim().toLowerCase() === String(r.title ?? '').trim().toLowerCase();
      const tagSays = !tag ? 'no tag' : same ? '' : `tag says ${tag}`;
      return {
        pos: discs && r.track ? `${r.disc ?? 1}-${r.track}` : String(r.track ?? '–'),
        file: r.file,
        title: r.title ?? '',
        tagSays,
        tagCls: tagSays && tagSays !== 'no tag' ? 'cq-warn' : 'cq-quiet',
        moved: r.file_track && r.file_track !== r.track ? `was ${r.file_track}` : '',
        len: clock(r.file_length),
        rel: clock(r.length),
        fp: (cand?.source ?? MB) !== MB ? 'not compared' : FINGERPRINT[r.fingerprint ?? (r.agrees === true ? 'matches' : r.agrees === false ? 'differs' : '')] ?? 'no answer',
        fpCls: (cand?.source ?? MB) !== MB ? 'cq-quiet' : r.agrees === true ? 'cq-ok' : r.agrees === false ? 'cq-warn' : 'cq-quiet',
      };
    });
    const w = why(album);
    return {
      title: album.title,
      artist: album.artist,
      meta: `${album.files} files${detail?.album?.formats?.length ? ' · ' + detail.album.formats.join(', ') : ''}`,
      why: w.text,
      whyCls: w.warn ? 'cq-chip--warn' : '',
      note: note(album),
      busy: album.state === 'failed',
      hasCands: cards.length > 0,
      candCount: cards.length,
      cards,
      hasRows: rows.length > 0,
      noRows: !!cand && rows.length === 0,
      rows,
      // On a phone the chosen candidate's files unfold under it (0069): the release's tracks
      // with no file here.
      tracks: Number(cand?.tracks ?? 0),
      missing: Math.max(0, Number(cand?.tracks ?? 0) - rows.length),
    };
  });

  function next() {
    const i = list.findIndex((a) => a.id === album?.id);
    const rest = list.filter((a) => a.id !== album?.id);
    sel = rest[Math.min(i, rest.length - 1)]?.id ?? null;
  }

  async function useRelease() {
    if (!album || !cand) return;
    const title = album.title;
    const result = await pickRelease(album.id, cand.release);
    if (isOk(result.status)) say(`Looking up ${title} · it moves to the preview once found`);
    else failed(result, `${title} wasn’t looked up`);
  }

  async function skip() {
    if (!album) return;
    const id = album.id;
    next();
    const result = await skipAlbum(id);
    if (isOk(result.status)) say('Skipped · asked again after the next scan');
    else failed(result, 'It wasn’t skipped');
  }

  // Retrying is a match: it says first what it takes (George, 16 December 2026).
  let retrying = $state(false);
  function retry() {
    retrying = true;
  }

  // Waiting with a copy bound for the same folder, for the user to choose (decision 0075).
  /** @param {any} a */
  const waits = (a) => a?.pair?.how === 'wait';
  /** @param {string} path */
  const leaf = (path) => path.split('/').pop() ?? path;
  /** @param {string} how */
  async function choose(how) {
    if (!album) return;
    const result = await choosePair(album.id, how);
    if (!isOk(result.status)) {
      failed(result, 'That wasn’t kept');
      return;
    }
    await loadProposals();
    say('Chosen for the two · Library → Folders says where each goes');
  }

  const actions = $derived(
    waits(album)
      ? [
          { label: 'Leave one where it is', cls: 'cq-btn--primary', go: () => choose('leave') },
          { label: 'Keep them apart', cls: 'cq-btn--quiet', go: () => choose('apart') },
          { label: 'Put them together', cls: 'cq-btn--quiet', go: () => choose('together') },
        ]
      : album?.state === 'failed'
      ? [
          { label: 'Retry now', cls: 'cq-btn--primary', go: retry },
          { label: 'Skip', cls: 'cq-btn--ghost', go: skip },
        ]
      : album?.state === 'working'
        ? []
        : [
            ...(cand ? [{ label: 'Use this release', cls: 'cq-btn--primary', go: useRelease }] : []),
            { label: sources.length > 1 ? 'Paste a release link' : 'Paste a MusicBrainz link', cls: 'cq-btn--quiet', go: () => (modal = true) },
            { label: 'Skip', cls: 'cq-btn--ghost', go: skip },
          ],
  );

  const queue = $derived(
    list.map((a) => {
      const w = why(a);
      return { id: a.id, title: a.title, artist: a.artist, why: w.text, whyCls: w.warn ? 'cq-chip--warn' : '', cls: a.id === album?.id ? 'is-sel' : '' };
    }),
  );

  /** @param {number} id */
  function open(id) {
    sel = id;
    view = 'detail';
  }

  let linkBad = $state(false);
  async function lookUp() {
    if (!album) return;
    const result = await pickRelease(album.id, link);
    if (result.status === 422) {
      linkBad = true;
      return;
    }
    if (!isOk(result.status)) {
      failed(result, 'The release wasn’t looked up');
      return;
    }
    modal = false;
    link = '';
    linkBad = false;
    say('Looked up · shown as a candidate when the release is found');
  }

  const last = $derived(lastMatch());
</script>

<main class="cq-main">
  {#if empty}
    <div class="cq-empty">
      <h1 class="cq-h1">Nothing waiting for review</h1>
      <p class="cq-sub">Every album from the last scan was matched or is in the preview.</p>
      {#if last}<p class="cq-mono cq-quiet" style="margin: 0;">Last match · {when(last.finished)} · {last.units.total} albums</p>{/if}
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => goPage('preview')}>Open the preview</button>
    </div>
  {:else if album && cur}
    <div class="cq-split {view === 'list' ? 'v-list' : 'v-detail'}">
      <section class="cq-queue" aria-label="Waiting for review">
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
        <div class="cq-actions">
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
  <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="pl-title">
    {#if sources.length > 1}
      <h2 class="cq-h2" id="pl-title">Match to a release</h2>
      <p class="cq-sub" style="margin: 0;">Paste the address of a release page on {joined(sources, 'or')}. It is looked up and shown as a candidate, with the same checks as the others.</p>
    {:else}
      <h2 class="cq-h2" id="pl-title">Match to a MusicBrainz release</h2>
      <p class="cq-sub" style="margin: 0;">Paste the address of a release page. It is looked up and shown as a candidate, with the same checks as the others.</p>
    {/if}
    <label class="cq-label" for="pl-input">Release address</label>
    <input id="pl-input" class="cq-input {linkBad ? 'is-bad' : ''}" type="url" placeholder={sources.length > 1 ? 'https://musicbrainz.org/release/… or another source’s release page' : 'https://musicbrainz.org/release/…'} aria-invalid={linkBad ? 'true' : 'false'} aria-describedby="pl-err" bind:value={link} />
    {#if linkBad}<p id="pl-err" class="cq-fielderr" role="alert">That isn’t the address of a release on {joined(sources, 'or')}.</p>{/if}
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (modal = false)}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" onclick={lookUp}>Look up</button>
    </div>
  </div>
{/if}

{#if retrying && current()}
  <MatchSheet library={current()?.id ?? 0} close={() => (retrying = false)} />
{/if}
