<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Preview.dc.html. -->
<script>
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { onMount, untrack } from 'svelte';
  import Artwork from '../lib/ds/Artwork.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say, failed, fail } from '../lib/toast.svelte.js';
  import { api, isOk } from '../lib/api.js';
  import { match, loadDetail, loadProposals, tagRows, region, settings, loadSettings, score, needed } from '../lib/matching.svelte.js';
  import { applyAlbums, applyAlbum } from '../lib/applying.svelte.js';
  import { current, lib } from '../lib/library.svelte.js';
  import { loadAlbums, sendEdit } from '../lib/albums.svelte.js';
  import EditSheet from './shared/EditSheet.svelte';
  import FindArtSheet from './shared/FindArtSheet.svelte';
  import ArtistsPart from './preview/ArtistsPart.svelte';
  import { albumSound } from '../lib/sound.svelte.js';
  import { albumLyrics, LOOKED, shownLyrics } from '../lib/lyrics.svelte.js';

  // The albums matching chose, or the user picked, with every change they propose (Phase 5).
  // Nothing is written until applied (Phase 6): an apply job in the library's queue, each
  // file written to a copy, checked and swapped in, its undo record kept first.
  const FIRST = 20;
  // A match's score, as a percentage (decision 0074).
  const pct = (/** @type {number} */ x) => `${score(x)}%`;

  // An album opened from the Library page shows first.
  const focus = untrack(() => match.focus);
  match.focus = null;
  let view = $state(focus ? 'album' : 'list');
  /** @type {number | null} */
  let sel = $state(focus);
  let tab = $state('tags');
  /** @type {number[]} */
  let off = $state([]);
  let sort = $state('least');
  let all = $state(false);

  // Matching's settings are the shown library's profile's (decision 0070): asked once it is
  // known, and again when another library is shown.
  $effect(() => {
    const profile = current()?.profile?.id ?? null;
    if (profile !== null) untrack(() => loadSettings(profile));
  });
  // The app keeps the proposals current; opening the page asks once more.
  // Where a chosen cover comes from (Phase 15, decision 0044).
  const COVER_SOURCES = /** @type {Record<string, string>} */ ({ caa: 'the Cover Art Archive', fanart: 'fanart.tv', theaudiodb: 'TheAudioDB' });

  onMount(() => {
    loadProposals();
  });

  const left = $derived(
    match.proposals
      .filter((p) => p.state === 'sure' || p.state === 'picked' || p.state === 'edited')
      .map((p) => ({
        id: p.id,
        title: p.title,
        artist: p.artist,
        files: p.files,
        dist: p.chosen?.distance ?? p.top?.distance ?? 0,
        agree: p.chosen?.acoustid.agree ?? 0,
        known: p.chosen?.acoustid.files ?? 0,
        picked: p.state === 'picked',
        // Edited by hand (Phase 12): on a match, or on its own with no release; or by the
        // sound analysis (Phase 16).
        edited: p.state === 'edited',
        sound: !!p.sound,
        lyrics: !!p.lyrics,
        folder: p.folder,
        release: !!p.release,
      })),
  );
  const ticked = $derived(left.filter((a) => !off.includes(a.id)));

  // What still runs on albums of the preview, said before they are applied, so they are
  // applied once (decision 0066).
  const KIND_NAMES = /** @type {Record<string, string>} */ ({ sound: 'sound analysis', lyrics: 'lyrics look-up' });
  const busyOf = (/** @type {{ folder: string }} */ a) => match.running?.[a.folder] ?? [];
  const named = (/** @type {string[]} */ kinds) => kinds.map((k) => KIND_NAMES[k] ?? k);
  const busy = $derived(left.filter((a) => busyOf(a).length));
  const busyKinds = $derived([...new Set(busy.flatMap(busyOf))]);
  const runningJobs = $derived(lib.jobs.filter((j) => [`${current()?.id}:sound`, `${current()?.id}:lyrics`].includes(j.library) && ['queued', 'running', 'paused'].includes(j.state)));
  // A sound analysis held by its hours, as Jobs says it (decision 0047).
  const heldBy = $derived(runningJobs.find((j) => j.waiting !== undefined) ?? null);
  const paused = $derived(runningJobs.find((j) => j.state === 'paused') ?? null);
  // Not running now: waiting for its hours, or paused in Jobs.
  const stopped = $derived(!!heldBy || !!paused);
  // When it should end: the longest estimate, only when every job running has one.
  const eta = $derived(runningJobs.length && runningJobs.every((j) => j.state === 'running' && j.seconds_left != null) ? Math.max(...runningJobs.map((j) => j.seconds_left ?? 0)) : null);
  /** @param {number} seconds */
  function about(seconds) {
    const minutes = Math.round(seconds / 60);
    if (minutes < 1) return 'less than a minute';
    if (minutes < 90) return `about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}`;
    return `about ${Math.round(minutes / 60)} hours`;
  }
  const noteBody = $derived.by(() => {
    const one = busyKinds.length === 1;
    const finds = one ? 'it finds' : 'they find';
    const soon = eta != null ? (eta < 60 ? ', in less than a minute' : `, ${about(eta)} from now`) : '';
    const hours = heldBy ? (heldBy.waiting ? ` The sound analysis waits until ${heldBy.waiting}, as set in Settings → Sound.` : ' The sound analysis is paused in Settings → Sound.') : paused ? ` The ${KIND_NAMES[paused.kind] ?? paused.kind} is paused in Jobs.` : '';
    return `${named(busyKinds).join(', ')}. What ${finds} joins ${busy.length === 1 ? 'it' : 'these albums'} here when ${one ? 'it ends' : 'they end'}${soon}.${hours} Applying before then writes what is here now; what ${finds} comes later, to apply again.`;
  });
  /** What runs on some of the albums an apply would write, and what waiting gives. @param {{ folder: string }[]} albums */
  function stillRunning(albums) {
    const on = albums.filter((a) => busyOf(a).length);
    if (!on.length) return '';
    const kinds = named([...new Set(on.flatMap(busyOf))]);
    const which = albums.length === 1 ? 'this album' : on.length === albums.length ? `all ${albums.length} of them` : `${on.length} of them`;
    const one = kinds.length === 1;
    return `The ${kinds.join(' and the ')} ${one ? 'is' : 'are'} still ${stopped ? 'to run' : 'running'} on ${which}. What ${one ? 'it finds' : 'they find'} comes after, to apply again; or wait for ${one ? 'it' : 'them'}${eta != null ? `, ${about(eta)},` : ''} and apply once.`;
  }
  // Read again as what runs moves on, so the note and the tags stay true.
  let progress = '';
  $effect(() => {
    const now = runningJobs.map((j) => `${j.id}:${j.state}:${j.units.done}`).join(',');
    if (now !== progress) {
      const first = progress === '' && !now;
      progress = now;
      if (!first) untrack(() => loadProposals());
    }
  });
  const n = $derived(ticked.length);
  const ordered = $derived(
    [...left].sort(
      sort === 'least'
        ? (a, b) => b.dist - a.dist || a.title.localeCompare(b.title)
        : (a, b) => a.artist.localeCompare(b.artist, undefined, { sensitivity: 'base' }) || a.title.localeCompare(b.title),
    ),
  );
  const shown = $derived(all ? ordered : ordered.slice(0, FIRST));
  const allOn = $derived(n === left.length);
  const noneOn = $derived(n === 0);
  const curA = $derived(left.find((a) => a.id === sel) ?? left[0] ?? null);
  $effect(() => {
    const a = curA;
    if (a && view === 'album') untrack(() => loadDetail(a.id));
  });
  // The open album's lyrics look-up, if it has one (Phase 17): its Lyrics tab, each track's
  // result and the text that waits in the preview.
  let lyricsOf = $state(/** @type {any} */ (null));
  let lyricOpen = $state('');
  $effect(() => {
    const a = curA;
    const library = current();
    lyricsOf = null;
    lyricOpen = '';
    if (a && library && view === 'album') untrack(() => albumLyrics(library.id, a.folder).then((found) => a === curA && (lyricsOf = found)));
  });
  const lyricRows = $derived.by(() => {
    if (!lyricsOf) return [];
    const changes = /** @type {any[]} */ (detail?.proposal?.chosen?.changes ?? []);
    return Object.entries(/** @type {Record<string, any>} */ (lyricsOf.tracks)).map(([file, t]) => {
      const tag = changes.find((c) => c.file === file)?.tags.find((/** @type {any} */ x) => x.field === 'lyrics');
      return { file, what: LOOKED[t.state] ?? t.state, added: ['synced', 'plain'].includes(t.state), text: tag?.to ?? '' };
    });
  });
  // The open album's sound analysis, if it has one (Phase 16): its Sound tab.
  let soundOf = $state(/** @type {any} */ (null));
  $effect(() => {
    const a = curA;
    const library = current();
    soundOf = null;
    if (a && library && view === 'album') untrack(() => albumSound(library.id, a.folder).then((found) => a === curA && (soundOf = found)));
  });
  const detail = $derived(curA ? match.details[curA.id] : null);

  // Change the cover… (George's rc.13 findings; PreviewCover.dc.html, canvas version 166): every
  // source and the cover the album has, the choice replacing the preview's cover until applied.
  let findingCover = $state(false);
  let changingCover = $state(false);
  // The cover after can't always be loaded (the Cover Art Archive slow or away): said, with Try again.
  let afterFailed = $state(false);
  let afterTry = $state(0);
  $effect(() => {
    void curA?.id;
    afterFailed = false;
    afterTry = 0;
  });
  /** @param {{ upload?: string, path?: string }} picked */
  async function changeCover(picked) {
    if (!curA || !detail || changingCover) return;
    const id = curA.id;
    const title = curA.title || detail.proposal?.folder;
    changingCover = true;
    const result = await sendEdit({
      folders: [detail.proposal.folder],
      album: {},
      tracks: {},
      cover: picked.upload ? { upload: picked.upload } : { path: picked.path },
    });
    changingCover = false;
    if (!result.ok) {
      fail([{ head: 'The cover wasn’t changed:', text: result.reason.replace(/^./, (c) => c.toLowerCase()) }]);
      return;
    }
    await Promise.all([loadProposals(), loadDetail(id)]);
    say(`${title}’s cover is changed in the preview · written when the preview is applied`);
  }
  const curOn = $derived(curA ? !off.includes(curA.id) : false);
  const isList = $derived(view === 'list' || left.length === 0);

  /** @param {{ known: number, agree: number, edited?: boolean, release?: boolean, sound?: boolean, lyrics?: boolean }} a */
  const prints = (a) => (a.edited && !a.release ? (a.sound ? 'from the sound' : a.lyrics ? 'lyrics found' : 'edited by you') : a.known ? `${a.agree} of ${a.known} files` : 'not compared');
  /** @param {{ dist: number, edited?: boolean, release?: boolean }} a */
  const dist = (a) => (a.edited && !a.release ? '—' : pct(a.dist));
  /** @param {{ dist: number, known: number, agree: number, picked: boolean, edited: boolean, release: boolean, sound: boolean, lyrics: boolean }} a */
  const how = (a) =>
    a.edited && a.lyrics && !a.sound && !a.release
      ? 'Lyrics from LRCLIB · no release'
      : a.edited && a.sound
      ? a.release
        ? `Sound analysis, on a match · ${pct(a.dist)} · fingerprints ${prints(a)}`
        : 'From the sound analysis · no release'
      : a.edited
      ? a.release
        ? `Edited by you, on a match · ${pct(a.dist)} · fingerprints ${prints(a)}`
        : 'Edited by you · no release'
      : `${a.picked ? 'Chosen by you' : 'Matched with confidence'} · ${pct(a.dist)} · fingerprints ${prints(a)}`;

  // The open album's changes, as the preview shows them.
  const dr = $derived.by(() => {
    const chosen = detail?.proposal?.chosen;
    if (!chosen || !curA) return null;
    const candidate = (detail.proposal.candidates ?? []).find((/** @type {any} */ c) => c.release === chosen.release);
    const changes = /** @type {any[]} */ (chosen.changes);
    const embedded = (detail.files ?? []).filter((/** @type {any} */ f) => f.images).length;
    const total = changes.length;
    const folder = detail.proposal.folder;
    const renamed = changes.filter((c) => c.path);
    const newFolder = renamed.length ? renamed[0].path.to.split('/').slice(0, -1).join('/') : folder;
    const coverFile = detail.cover_file;
    const artNow = embedded === total && coverFile
      ? `Every file carries a cover, and the folder has ${coverFile}.`
      : embedded === total
        ? 'Every file already carries a cover. None is saved in the folder.'
        : embedded
          ? `${embedded} of ${total} files carry a cover${coverFile ? `, and the folder has ${coverFile}` : ''}.`
          : coverFile
            ? `No file carries a cover; the folder has ${coverFile}.`
            : 'No cover in any file, and none in the folder.';
    // The cover now, through the service (a folder's file, else the one embedded); and the
    // one after: the hand-chosen image, the Cover Art Archive's thumbnail fetched by the
    // service, or the one kept (George, 16 December 2026: the preview showed no covers).
    const library = current();
    const nowSrc = library && (coverFile || embedded)
      ? `/api/libraries/${library.id}/album/cover?${new URLSearchParams({ folder, v: `${coverFile ?? ''}${embedded}` })}`
      : null;
    const moves = chosen.aside || (chosen.together !== undefined && chosen.together !== null);
    return {
      nowSrc,
      release: [candidate?.year, region(candidate?.country), candidate?.media].filter(Boolean).join(' · '),
      tags: tagRows(changes),
      artNowNote: embedded ? 'embedded' : 'none embedded',
      artNow,
      // Files set aside, or another folder's put with this one (Phase 12): moves only.
      moves: chosen.aside ? 'aside' : chosen.together !== undefined && chosen.together !== null ? 'together' : '',
      into: chosen.together ?? null,
      artSrc: chosen.cover_path
        ? chosen.cover_path.includes('/uploads/')
          ? `/api/uploads/${chosen.cover_path.slice(chosen.cover_path.lastIndexOf('/') + 1)}`
          : `/api/browse/image?${new URLSearchParams({ path: chosen.cover_path })}`
        : chosen.cover && !moves
          ? `/api/proposals/${curA.id}/cover`
          : nowSrc,
      artAfter: chosen.aside || (chosen.together !== undefined && chosen.together !== null)
        ? 'The covers stay as they are: only files move.'
        : chosen.cover_path
        ? `The cover you chose, ${chosen.cover_path.slice(chosen.cover_path.lastIndexOf('/') + 1)}, embedded in all ${total} files and saved as ${chosen.cover_path.toLowerCase().endsWith('.png') ? 'cover.png' : 'cover.jpg'}.`
        : chosen.cover
        ? `Front cover from ${COVER_SOURCES[chosen.cover.source ?? 'caa'] ?? 'the Cover Art Archive'}, embedded in all ${total} files and saved as cover.jpg.`
        : embedded === total
          ? coverFile
            ? 'The covers are kept as they are.'
            : 'The embedded cover is kept, and also saved as cover.jpg in the folder.'
          : 'No cover is added: none of the sources in Settings → Sources, in order, has one for this release.',
      folder: folder ? `/${folder}/` : '/',
      newFolder: `/${newFolder}/`,
      files: renamed.map((c) => [c.path.from.split('/').pop(), c.path.to.split('/').pop()]),
    };
  });

  /** @param {number} id */
  function flip(id) {
    off = off.includes(id) ? off.filter((x) => x !== id) : [...off, id];
  }
  /** @param {number} id */
  function open(id) {
    view = 'album';
    sel = id;
    tab = 'tags';
  }
  let sending = $state(false);
  // Writing asks first, saying what is written (George, 16 December 2026).
  let asking = $state(/** @type {'' | 'all' | 'one'} */ (''));
  const files = $derived(ticked.reduce((sum, a) => sum + (a.files ?? 0), 0));
  async function applyAll() {
    if (sending || n === 0) return;
    sending = true;
    const count = n;
    const result = await applyAlbums(ticked.map((a) => a.id));
    sending = false;
    off = [];
    if (isOk(result.status)) say(`Applying ${count} ${count === 1 ? 'album' : 'albums'} · undo kept for every file`);
    else failed(result, 'Nothing was applied');
  }
  async function applyOne() {
    if (sending || !curA) return;
    sending = true;
    const title = curA.title;
    const result = await applyAlbum(curA.id);
    sending = false;
    view = 'list';
    if (isOk(result.status)) say(`Applying ${title} · undo kept`);
    else failed(result, `${title} wasn’t applied`);
  }
  /** @type {string | null} */
  let editing = $state(null);
  async function takeBack() {
    if (!curA) return;
    const title = curA.title;
    const result = await api(`/api/proposals/${curA.id}/unedit`, {});
    await Promise.all([loadProposals(), loadAlbums()]);
    view = 'list';
    if (isOk(result.status)) say(`${title} is out of the preview · it waits as it did before`);
    else failed(result, `${title} wasn’t taken out of the preview`);
  }
  async function backToReview() {
    if (!curA) return;
    const result = await api(`/api/proposals/${curA.id}/review`, {});
    await loadProposals();
    if (!isOk(result.status)) {
      failed(result, 'It didn’t go back to Review');
      return;
    }
    view = 'list';
    go('review');
    say('Opened in review · pick another release there');
  }
</script>

<div class="cq-page">
  {#if isList}
    <div class="cq-pagehead">
      <div>
        <h1 class="cq-h1">Preview</h1>
        <p class="cq-sub">
          {left.length ? 'Nothing is written until it is applied · ' + n + ' of ' + left.length + ' albums ticked' : 'Up to date'}
        </p>
      </div>
      {#if n > 0}
        <button type="button" class="cq-btn cq-btn--primary" disabled={sending} onclick={() => (asking = 'all')}
          >Apply {n}{n === 1 ? ' album' : ' albums'}</button
        >
      {/if}
    </div>
  {/if}

  {#if left.length === 0}
    <div class="cq-empty">
      <h2 class="cq-h2">Nothing in the preview</h2>
      <p class="cq-sub">Every change was written, and the undo record keeps what each file had before.</p>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('jobs')}>See the job report</button>
    </div>
  {/if}

  {#if isList && busy.length}
    <div class="pv-run" role="status">
      <span class="pv-rundot" aria-hidden="true"></span>
      <p><strong>{stopped ? 'Still to run on' : 'Still running on'} {busy.length} of {left.length === 1 ? 'this album' : 'these albums'}:</strong> {noteBody}</p>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>See it in Jobs</button>
    </div>
  {/if}

  {#if isList && left.length > 0}
    <div class="cq-stack" style="gap: 14px;">
      <div class="cq-row" style="justify-content: space-between;">
        <div class="cq-seg" role="tablist" aria-label="Order">
          {#each [['least', 'Least sure first'], ['az', 'Artist A–Z']] as [id, label] (id)}
            <button type="button" role="tab" aria-selected={sort === id} class={sort === id ? 'is-on' : ''} onclick={() => (sort = id)}>{label}</button>
          {/each}
        </div>
        <p class="cq-hint">100% is a perfect match. At {needed(settings.threshold)}% or more, an album is sure enough to be chosen without asking.</p>
      </div>

      <div class="cq-plist" role="list" aria-label="Albums in the preview">
        <div class="cq-prow cq-prow--head">
          <button
            type="button"
            role="checkbox"
            aria-checked={allOn ? 'true' : noneOn ? 'false' : 'mixed'}
            aria-label="Tick every album"
            class="cq-check {allOn ? 'is-on' : noneOn ? '' : 'is-mixed'}"
            onclick={() => (off = allOn ? left.map((a) => a.id) : [])}><span class="cq-check__box" aria-hidden="true"></span></button
          >
          <div class="cq-prow__open cq-prow__labels">
            <span>Album · {allOn ? 'all ticked' : noneOn ? 'none ticked' : n + ' ticked'}</span>
            <span class="cq-prow__fact">Files</span>
            <span class="cq-prow__fact">Score</span>
            <span class="cq-prow__fact">Fingerprints</span>
            <span></span>
          </div>
        </div>
        {#each shown as a (a.id)}
          {@const on = !off.includes(a.id)}
          <div class="cq-prow {on ? '' : 'is-out'}" role="listitem">
            <button
              type="button"
              role="checkbox"
              aria-checked={on ? 'true' : 'false'}
              aria-label={'Tick ' + a.title}
              class="cq-check {on ? 'is-on' : ''}"
              onclick={() => flip(a.id)}><span class="cq-check__box" aria-hidden="true"></span></button
            >
            <button type="button" class="cq-prow__open" onclick={() => open(a.id)}>
              <span class="cq-prow__main">
                <span class="cq-qrow__title">{a.title}{#if busyOf(a).length}<span class="pv-busy">{named(busyOf(a)).join(', ')} {stopped ? 'to come' : 'running'}</span>{/if}</span>
                <span class="cq-qrow__meta">{a.artist}</span>
                <span class="cq-prow__sub">{a.edited && !a.release ? `${a.files} files · ${prints(a)}` : a.files + ' files · ' + pct(a.dist) + ' · fingerprints ' + prints(a)}</span>
              </span>
              <span class="cq-prow__fact cq-mono">{a.files}</span>
              <span class="cq-prow__fact cq-mono">{dist(a)}</span>
              <span class="cq-prow__fact">{prints(a)}</span>
              <span class="cq-quiet" aria-hidden="true">›</span>
            </button>
          </div>
        {/each}
      </div>
      {#if !all && left.length > FIRST}
        <button type="button" class="cq-btn cq-btn--quiet" style="align-self: center;" onclick={() => (all = true)}>Show all {left.length} albums</button>
      {/if}
    </div>
  {/if}

  <!-- Artists waiting to be written (Phase 15, decision 0044). -->
  {#if isList}<ArtistsPart />{/if}

  {#if !isList && curA}
    <div class="cq-stack">
      <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start; margin-left: -12px;" onclick={() => (view = 'list')}
        >‹ All albums in the preview · {left.length}</button
      >
      <div class="cq-pagehead">
        <div style="display: flex; flex-direction: column; gap: 6px; min-width: 0;">
          <span class="cq-mono cq-quiet" style="font-size: 14px;"
            >{dr?.moves === 'aside' ? 'Set aside by you' : dr?.moves === 'together' ? `Put together by you, into /${dr.into}/` : how(curA)}</span
          >
          <h1 class="cq-h1" style="overflow-wrap: anywhere;">{curA.title}</h1>
          <p class="cq-sub" style="margin: 0;">{curA.artist}{dr?.release ? ' · ' + dr.release : ''}</p>
        </div>
        <button
          type="button"
          role="checkbox"
          aria-checked={curOn ? 'true' : 'false'}
          class="cq-checkrow {curOn ? 'is-on' : ''}"
          onclick={() => flip(curA.id)}><span class="cq-check__box" aria-hidden="true"></span>Ticked for Apply all</button
        >
      </div>

      {#if dr}
        <div class="cq-stack">
          <div class="cq-seg" role="tablist" aria-label="Changes" style="align-self: flex-start;">
            {#each [['tags', 'Tags'], ['art', 'Artwork'], ['files', 'File names'], ...(soundOf ? [['sound', 'Sound']] : []), ...(lyricsOf ? [['lyrics', 'Lyrics']] : [])] as [id, label] (id)}
              <button type="button" role="tab" aria-selected={tab === id} class={tab === id ? 'is-on' : ''} onclick={() => (tab = id)}>{label}</button>
            {/each}
          </div>

          {#if tab === 'tags'}
            <div class="cq-tablebox">
              <table class="cq-t">
                <thead>
                  <tr>
                    <th scope="col" style="width: 14%;">Where</th>
                    <th scope="col" style="width: 22%;">Tag</th>
                    <th scope="col" style="width: 32%;">Now</th>
                    <th scope="col" style="width: 32%;">After</th>
                  </tr>
                </thead>
                <tbody>
                  {#each dr.tags as r, i (i)}
                    <tr>
                      <td><span class="cq-mono">{r.where}</span></td>
                      <td>{r.field}</td>
                      <td><span class={r.nowCls}>{r.now}</span></td>
                      <td><span class={r.afterCls}>{r.after}</span></td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          {/if}

          {#if tab === 'art'}
            <div class="cq-grid2">
              <div class="cq-card">
                <span class="gx-label">Now</span>
                <Artwork src={dr.nowSrc} note={dr.artNowNote} size="220px" radius="var(--r-xl)" lift={false} />
                <p class="cq-hint">{dr.artNow}</p>
              </div>
              <div class="cq-card">
                <span class="gx-label">After</span>
                {#if afterFailed}
                  <div class="pv-nocover" role="status">The cover couldn’t be loaded just now.</div>
                  <p class="cq-hint">Applying fetches it again. Try again, or change the cover.</p>
                {:else}
                  <Artwork src={afterTry ? `${dr.artSrc}${dr.artSrc?.includes('?') ? '&' : '?'}try=${afterTry}` : dr.artSrc} note="front cover" size="220px" radius="var(--r-xl)" lift={false} onfail={() => dr.artSrc?.startsWith('/api/proposals/') && (afterFailed = true)} />
                  <p class="cq-hint">{dr.artAfter}</p>
                {/if}
                {#if !dr.moves}
                  <div class="cq-row" style="gap: 8px;">
                    <button type="button" class="cq-btn cq-btn--quiet" disabled={changingCover} onclick={() => (findingCover = true)}>{changingCover ? 'Changing the cover…' : 'Change the cover…'}</button>
                    {#if afterFailed}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => ((afterTry += 1), (afterFailed = false))}>Try again</button>{/if}
                  </div>
                {/if}
              </div>
            </div>
          {/if}

          {#if tab === 'sound' && soundOf}
            <!-- The album's analysis (SoundAnalysis.dc.html, canvas version 121): values in grey
                 are below Written when the analysis is, shown but not written. -->
            <div class="cq-card pv-sound" role="table" aria-label="Sound">
              <div class="pv-srow is-head" role="row"><span role="columnheader">Track</span><span role="columnheader">Tempo</span><span role="columnheader">Key</span><span role="columnheader">Moods</span></div>
              {#each soundOf.tracks as t (t.file)}
                <div class="pv-srow" role="row">
                  <span class="pv-sfile" role="cell">{t.file}</span>
                  {#if t.skipped}
                    <span class="cq-quiet pv-swide" role="cell">{t.skipped === 'long' ? 'Longer than 40 minutes: not analysed' : 'Couldn’t be analysed'}</span>
                  {:else}
                    <span role="cell" class={t.bpm_sure ? '' : 'pv-doubt'}>{t.bpm}<span class="pv-sunit">{'\u00a0BPM'}</span></span>
                    <span role="cell" class={t.key_sure ? '' : 'pv-doubt'}>{t.key}</span>
                    <span role="cell">{#each t.moods as m, i (i)}<span class={m.sure ? '' : 'pv-doubt'}>{m.name}</span>{i < t.moods.length - 1 ? ', ' : ''}{/each}{#if !t.moods.length}<span class="cq-quiet">{soundOf.models ? 'no mood' : 'moods need the models'}</span>{/if}</span>
                  {/if}
                </div>
              {/each}
            </div>
            <p class="cq-hint" style="margin: 0;">
              {#if soundOf.models}
                Styles, added to the genres: {#each soundOf.styles as st, i (i)}<span class={st.sure ? 'cq-new' : 'pv-doubt'}>{st.name}</span>{i < soundOf.styles.length - 1 ? ', ' : ''}{/each}{#if !soundOf.styles.length}none found{/if}.
              {:else}
                Moods and styles need the mood and style models, in Settings → Sound.
              {/if}
              In grey: values below Written when the analysis is, shown but not written. A tempo or key already in a file is kept.
            </p>
          {/if}

          {#if tab === 'lyrics' && lyricsOf}
            <!-- The album's lyrics look-up (Lyrics.dc.html, canvas version 124). -->
            <div class="cq-card pv-sound" role="table" aria-label="Lyrics">
              <div class="pv-lrow is-head" role="row"><span role="columnheader">Track</span><span role="columnheader">Lyrics</span><span></span></div>
              {#each lyricRows as r (r.file)}
                <div class="pv-lrow" role="row">
                  <span class="pv-sfile" role="cell">{r.file}</span>
                  <span role="cell" class={r.added ? 'cq-new' : 'cq-quiet'}>{r.what}</span>
                  <span role="cell">{#if r.text}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (lyricOpen = lyricOpen === r.file ? '' : r.file)}>{lyricOpen === r.file ? 'Hide' : 'Show'}</button>{/if}</span>
                </div>
              {/each}
            </div>
            {#if lyricOpen}
              {@const open = lyricRows.find((r) => r.file === lyricOpen)}
              {#if open}
                <div class="cq-card" style="gap: 10px;">
                  <strong style="overflow-wrap: anywhere;">{open.file}</strong>
                  <pre class="pv-lyrics">{shownLyrics(open.text)}</pre>
                </div>
              {/if}
            {/if}
            <p class="cq-hint" style="margin: 0;">Synced lyrics go in the track and in a .lrc file beside it; plain ones in the track and a .txt file.</p>
          {/if}

          {#if tab === 'files'}
            <div class="cq-card" style="gap: 10px;">
              <span class="cq-hint">Folder <span class="cq-path cq-before">{dr.folder}</span> becomes <span class="cq-path cq-after">{dr.newFolder}</span></span>
              <div class="cq-list">
                {#each dr.files as f, i (i)}
                  <div class="cq-li">
                    <span class="cq-path cq-before" style="flex: 1 1 260px;">{dr.folder + f[0]}</span>
                    <span class="cq-quiet" aria-hidden="true">→</span>
                    <span class="cq-path cq-after" style="flex: 1 1 260px;">{dr.newFolder + f[1]}</span>
                  </div>
                {/each}
              </div>
            </div>
          {/if}
        </div>
      {/if}

      <p class="cq-hint">Before any file is written, the undo record keeps every tag it had, its cover and its name. Files are written to a copy and swapped in.</p>
      <div class="cq-actions">
        <button type="button" class="cq-btn cq-btn--primary" disabled={sending} onclick={() => (asking = 'one')}>Apply this album</button>
        {#if dr?.moves}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={takeBack}>Remove from the preview</button>
        {:else if curA.edited}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => curA && (editing = curA.folder)}>Edit again</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={takeBack}>Remove the edit</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={backToReview}>Choose another release</button>
        {/if}
      </div>
    </div>
  {/if}
</div>

{#if asking === 'all'}
  <ConfirmSheet
    title={`Write ${n} ${n === 1 ? 'album' : 'albums'}?`}
    lines={[`Their tags, covers and names change as the preview shows: ${files} ${files === 1 ? 'file' : 'files'}.`]}
    note="The undo record keeps what each file had, so each album can be put back from Jobs."
    warn={stillRunning(ticked)}
    cancel={stillRunning(ticked) ? 'Wait' : ''}
    confirm={`Write ${n} ${n === 1 ? 'album' : 'albums'}${stillRunning(ticked) ? ' now' : ''}`}
    go={applyAll}
    close={() => (asking = '')}
  />
{:else if asking === 'one' && curA}
  <ConfirmSheet
    title={`Write ${curA.title}?`}
    lines={['Its tags, cover and names change as shown here.']}
    note="The undo record keeps what each file had, so it can be put back from Jobs."
    warn={stillRunning([curA])}
    cancel={stillRunning([curA]) ? 'Wait' : ''}
    confirm={stillRunning([curA]) ? 'Write this album now' : 'Write this album'}
    go={applyOne}
    close={() => (asking = '')}
  />
{/if}

{#if editing}
  <EditSheet folder={editing} close={() => ((editing = null), curA && loadDetail(curA.id))} />
{/if}
{#if findingCover && curA && detail?.proposal}
  <FindArtSheet
    kind="cover"
    folder={detail.proposal.folder}
    name={curA.title || detail.proposal.folder}
    files={(detail.files ?? []).length}
    now={dr?.nowSrc ?? null}
    pick={changeCover}
    pickNote="Replaces the cover in this album’s preview; written with its other changes when the preview is applied."
    heading={`Change the cover of ${curA.title || detail.proposal.folder}`}
    close={() => (findingCover = false)}
  />
{/if}

<style>
  .pv-run { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 8px 14px; align-items: center; margin-bottom: 14px; padding: 12px 14px; border-radius: 14px; background: var(--fill-card); border: 1px solid var(--line-strong); }
  .pv-run p { margin: 0; min-width: 0; font-size: 15px; color: var(--ink-body); }
  .pv-run strong { color: var(--ink); }
  .pv-rundot { width: 10px; height: 10px; border-radius: 50%; background: var(--accent-lms); box-shadow: 0 0 0 4px rgba(126, 214, 189, 0.18); align-self: start; margin-top: 6px; }
  .pv-busy { display: inline-block; margin-left: 8px; padding: 1px 8px; border-radius: 999px; font: 600 12px var(--font-mono); color: var(--accent-lms); background: rgba(126, 214, 189, 0.12); white-space: nowrap; vertical-align: 1px; }
  @media (max-width: 760px) {
    .pv-run { grid-template-columns: auto minmax(0, 1fr); }
    .pv-run .cq-btn { grid-column: 2; justify-self: start; padding-left: 0; }
  }
  .pv-doubt { color: var(--ink-quiet); font-style: italic; }
  /* The Sound tab (SoundAnalysis.dc.html): four columns, stacked on a phone. */
  .pv-sound { gap: 0; padding: 4px 16px; }
  .pv-srow { display: grid; grid-template-columns: minmax(0, 2.2fr) 0.7fr 0.5fr minmax(0, 2fr); gap: 10px; align-items: baseline; padding: 10px 0; border-bottom: 1px solid var(--line); font-size: 14px; color: var(--ink-body); }
  .pv-srow:last-child { border-bottom: 0; }
  .pv-srow.is-head { font: 600 11px var(--font-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--ink-quiet); }
  .pv-sfile { overflow-wrap: anywhere; }
  .pv-swide { grid-column: 2 / -1; }
  .pv-sunit { display: none; }
  .pv-lrow { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1.4fr) 5.5em; gap: 12px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 14px; color: var(--ink-body); }
  .pv-lrow:last-child { border-bottom: 0; }
  .pv-lrow.is-head { font: 600 11px var(--font-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--ink-quiet); }
  .pv-lyrics { font: 13px/1.7 var(--font-mono); color: var(--ink-body); white-space: pre-wrap; margin: 0; max-height: 420px; overflow: auto; }
  @media (max-width: 640px) {
    .pv-srow { grid-template-columns: auto auto minmax(0, 1fr); gap: 4px 12px; }
    .pv-srow.is-head { display: none; }
    .pv-sfile, .pv-swide { grid-column: 1 / -1; }
    .pv-sunit { display: inline; }
    .pv-lrow { grid-template-columns: minmax(0, 1fr) auto; gap: 2px 12px; }
    .pv-lrow.is-head { display: none; }
  }
  .pv-nocover { width: 220px; height: 220px; box-sizing: border-box; padding: 16px; border-radius: var(--r-xl); display: grid; place-items: center; text-align: center; font-size: 14px; color: var(--accent-warn); background: var(--fill); border: 1px dashed rgba(224, 167, 88, 0.5); }
</style>
