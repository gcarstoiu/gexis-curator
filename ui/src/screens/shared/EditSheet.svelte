<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Edit an album by hand (design/screens/K-ByHand.dc.html and Library.dc.html, canvas
     versions 77 to 83; decision 0040), with every tag since Phase 14 (EveryTag.dc.html, canvas
     version 100; decision 0042): its fields, its release, each track's fields, and what is
     shown but not edited. The changes are worked out from the files by the library's worker
     and written at once, one album's (decisions 0079, 0081). They can be put back from Jobs. -->
<script>
  import { onMount, tick } from 'svelte';
  import Unsaved from './Unsaved.svelte';
  import { OWN, api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { current } from '../../lib/library.svelte.js';
  import { loadProposals, region } from '../../lib/matching.svelte.js';
  import { loadAlbums, loadAlbum, loadTags, coverUrl, sendEdit } from '../../lib/albums.svelte.js';
  import { TOP, RELEASE, MORE, ALBUM, ROW, TRACK_MORE, TRACK, NUMBERS, LABELS, WIDE, parseDate, showDate, audioLine, loudnessLine, shared, unshownLine } from '../../lib/tags.js';
  import { onTop } from '../../lib/onTop.js';
  import Explorer from './Explorer.svelte';
  import FindArtSheet from './FindArtSheet.svelte';

  /** identify: a folder in Identify, which stays there until it is added to Library.
   *  @type {{ folder: string, close: () => void, browse?: boolean, track?: string, identify?: boolean }} */
  let { folder, close, browse = false, track = undefined, identify = false } = $props();
  // Tempo, key, moods and lyrics sit in each track's row (George's rc.9 findings, decision
  // 0056); All tags opens the rest.
  const SOUND = ['bpm', 'initial_key', 'mood', 'lyrics'];
  const REST = TRACK_MORE.filter((k) => !SOUND.includes(k));
  const KEYS = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B', 'Cm', 'C#m', 'Dm', 'Ebm', 'Em', 'Fm', 'F#m', 'Gm', 'G#m', 'Am', 'Bbm', 'Bm'];
  const MOODS = ['Happy', 'Sad', 'Relaxed', 'Aggressive', 'Party', 'Acoustic', 'Electronic'];
  let keyFor = $state(/** @type {string | null} */ (null));
  let lyricsFor = $state(/** @type {string | null} */ (null));
  /** @type {Record<string, string>} */
  let moodDraft = $state({});
  /** @param {string} name */
  const moodsOf = (name) => (tracks[name]?.mood ?? '').split(';').map((m) => m.trim()).filter(Boolean);
  /** @param {string} name @param {string[]} list */
  const setMoods = (name, list) => (tracks[name].mood = [...new Set(list)].join('; '));
  /** @param {string} name */
  function addMood(name) {
    const typed = (moodDraft[name] ?? '').trim();
    if (!typed) return;
    setMoods(name, [...moodsOf(name), typed.charAt(0).toUpperCase() + typed.slice(1)]);
    moodDraft[name] = '';
  }
  /** @param {string} text */
  const synced = (text) => /^\s*\[\d+:\d{1,2}(?:[.:]\d+)?\]/m.test(text ?? '');
  /** Synced lyrics without their times. @param {string} name */
  function plainOnly(name) {
    tracks[name].lyrics = (tracks[name].lyrics ?? '').replace(/^\s*(\[\d+:\d{1,2}(?:[.:]\d+)?\])+\s?/gm, '');
  }
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const library = $derived(current());

  let detail = $state(/** @type {import('../../lib/albums.svelte.js').Detail | null} */ (null));
  let proposed = $state(/** @type {Record<string, Record<string, any>>} */ ({}));
  let loaded = $state(false);
  // What the fields start at: the files' tags, or what waits to be written for them.
  let start = $state(/** @type {{ album: Record<string, string>, mixed: Record<string, boolean>, tracks: Record<string, Record<string, string>> }} */ ({ album: {}, mixed: {}, tracks: {} }));
  let album = $state(/** @type {Record<string, string>} */ ({}));
  let tracks = $state(/** @type {Record<string, Record<string, string>>} */ ({}));
  // What each file shows but isn't edited: its audio, identifiers, loudness and other tags.
  let facts = $state(/** @type {Record<string, { audio: string, loudness: string, recording: string, acoustid: string, other: string }>} */ ({}));
  // The tags of each file that can't be shown: left as they are, and not editable here.
  let held = $state(/** @type {Record<string, string[]>} */ ({}));
  /** @param {string} name @param {string} key */
  const isHeld = (name, key) => !!held[name]?.includes(key);
  /** An album-wide field some file holds that can't be shown. @param {string} key */
  const heldAlbum = (key) => Object.values(held).some((f) => f.includes(key));
  const heldLine = $derived(unshownLine(Object.values(held).flat()));
  let ids = $state(/** @type {{ release: string, group: string, artist: string }} */ ({ release: '', group: '', artist: '' }));
  let open = $state(/** @type {Record<string, boolean>} */ ({ release: true, more: false, ids: false }));
  let openTrack = $state(/** @type {string | null} */ (null));
  // A date being typed that isn't a whole date yet.
  let drafts = $state(/** @type {Record<string, string | null>} */ ({ date: null, original: null }));
  /** @type {{ path?: string, upload?: string, name: string, width: number, height: number, url: string } | null} */
  let cover = $state(null);
  // svelte-ignore state_referenced_locally
  let browsing = $state(browse);
  let finding = $state(false);
  let busy = $state(false);
  let fault = $state('');
  /** @type {HTMLInputElement | undefined} */
  let picker = $state();

  /** @param {any} v */
  const text = (v) => (v === null || v === undefined || v === 0 || v === false ? '' : v === true ? '1' : Array.isArray(v) ? v.join('; ') : String(v));

  onMount(async () => {
    dialog?.focus();
    const [data, read] = await Promise.all([loadAlbum(folder), loadTags(folder)]);
    if (!data || !read) {
      fault = 'The album can’t be opened. It may have moved since the page was loaded.';
      loaded = true;
      return;
    }
    detail = /** @type {import('../../lib/albums.svelte.js').Detail} */ (data);
    // An album whose changes wait to be written is edited as it will be once written.
    if (data.proposal && ['sure', 'picked', 'edited'].includes(data.proposal.state)) {
      const { status, data: full } = await api(`/api/proposals/${data.proposal.id}`);
      if (isOk(status) && full.proposal.chosen) {
        /** @type {Record<string, Record<string, any>>} */
        const out = {};
        for (const c of full.proposal.chosen.changes) out[c.file] = Object.fromEntries(c.tags.map((/** @type {any} */ t) => [t.field, t.to]));
        proposed = out;
      }
    }
    // A file that can't be read can't be edited: the album waits until it is set aside.
    const usable = new Set(data.files.filter((/** @type {any} */ x) => !x.error && !x.ignored).map((/** @type {any} */ x) => x.name));
    /** @type {Record<string, Record<string, any>>} */
    const all = {};
    for (const f of read.filter((x) => usable.has(x.name) && x.tags)) {
      const tags = { ...f.tags, ...(proposed[f.name] ?? {}) };
      all[f.name] = tags;
      facts[f.name] = {
        audio: audioLine(f.audio ?? {}),
        loudness: loudnessLine(f.tags ?? {}),
        recording: text(f.tags?.mb_trackid),
        acoustid: text(f.tags?.acoustid_id),
        other: Object.entries(f.other ?? {}).map(([k, v]) => `${k} ${v}`).join(' · '),
      };
    }
    held = Object.fromEntries(read.filter((x) => usable.has(x.name) && x.unshown?.length).map((x) => [x.name, x.unshown ?? []]));
    const values = Object.values(all);
    /** @type {Record<string, string>} */
    const albumStart = {};
    /** @type {Record<string, boolean>} */
    const mixed = {};
    for (const k of ALBUM) {
      const found = shared(values.map((t) => Object.fromEntries([[k, text(t[k])]])), k);
      albumStart[k] = found.value;
      mixed[k] = found.mixed;
    }
    const one = (/** @type {string} */ k) => shared(values.map((t) => ({ [k]: text(t[k]) })), k).value;
    ids = { release: one('mb_albumid'), group: one('mb_releasegroupid'), artist: one('mb_albumartistid') };
    start = { album: albumStart, mixed, tracks: Object.fromEntries(Object.entries(all).map(([name, t]) => [name, Object.fromEntries(TRACK.map((k) => [k, text(t[k])]))])) };
    album = { ...albumStart };
    tracks = Object.fromEntries(Object.entries(start.tracks).map(([name, t]) => [name, { ...t }]));
    loaded = true;
    // Opened at one track, from the Library's album panel.
    if (track && tracks[track]) {
      openTrack = track;
      await tick();
      document.getElementById(`ed-trk-${names.indexOf(track)}`)?.scrollIntoView({ block: 'center' });
    }
  });

  const names = $derived(Object.keys(tracks));
  /** The album fields changed: a mixed one only once something is typed. */
  const albumChanges = $derived(
    Object.fromEntries(
      ALBUM.filter((k) => (start.mixed[k] ? album[k] !== '' : album[k] !== start.album[k])).map((k) => [k, k === 'comp' ? album[k] === '1' : album[k]]),
    ),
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
  /** A field of the release: one tag, or a date made of three. @param {string} key */
  const releaseChanged = (key) => (key === 'date' ? ['year', 'month', 'day'].some(albumChanged) : key === 'original' ? ['original_year', 'original_month', 'original_day'].some(albumChanged) : albumChanged(key));
  /** @param {string} key */
  const mixedHint = (key) => (start.mixed[key] ? 'Mixed' : 'none');

  // The two dates, each typed as 2012, 2012-05 or 2012-05-04 and kept as a year, month and day.
  const DATES = /** @type {Record<string, [string, string, string]>} */ ({ date: ['year', 'month', 'day'], original: ['original_year', 'original_month', 'original_day'] });
  /** @param {'date' | 'original'} key */
  const dateValue = (key) => drafts[key] ?? showDate(album[DATES[key][0]], album[DATES[key][1]], album[DATES[key][2]]);
  /** @param {'date' | 'original'} key @param {string} typed */
  function setDate(key, typed) {
    const [y, m, d] = DATES[key];
    if (!typed.trim()) {
      album[y] = album[m] = album[d] = '';
      drafts[key] = null;
      return;
    }
    const found = parseDate(typed);
    if (!found) {
      drafts[key] = typed;
      return;
    }
    album[y] = found.year;
    album[m] = found.month;
    album[d] = found.day;
    drafts[key] = typed === showDate(found.year, found.month, found.day) ? null : typed;
  }
  // Numbers a file can't take as typed ("19x5" for a year): marked in the field, and said beside Save.
  const WHOLE = /** @type {Record<string, RegExp>} */ ({
    year: /^\d{1,4}$/, original_year: /^\d{1,4}$/, month: /^\d{1,2}$/, day: /^\d{1,2}$/, original_month: /^\d{1,2}$/, original_day: /^\d{1,2}$/,
    track: /^\d{1,4}$/, disc: /^\d{1,3}$/, tracktotal: /^\d{1,4}$/, disctotal: /^\d{1,3}$/, bpm: /^\d{1,3}(\.\d+)?$/,
  });
  /** @param {string} key @param {string | undefined} value */
  const badValue = (key, value) => !!value?.trim() && !!WHOLE[key] && !WHOLE[key].test(value.trim());
  const badNumbers = $derived([
    ...Object.entries(albumChanges).filter(([k, v]) => badValue(k, String(v))).map(([k, v]) => ({ key: k, at: '', label: LABELS[k] ?? k, value: String(v) })),
    ...Object.entries(trackChanges).flatMap(([name, t]) => Object.entries(t).filter(([k, v]) => badValue(k, String(v))).map(([k, v]) => ({ key: k, at: name, label: LABELS[k] ?? k, value: String(v) }))),
  ]);
  const badSaid = $derived.by(() => {
    const first = badNumbers[0];
    if (!first) return '';
    const more = badNumbers.length > 1 ? ` ${badNumbers.length - 1 === 1 ? 'Another field has' : `${badNumbers.length - 1} more fields have`} the same fault.` : '';
    return `${first.label}${first.at ? ` of ${first.at}` : ''} can’t be “${first.value}”: use digits only.${more}`;
  });
  /** A date field holds what a file can't take: typed so, or made of a year, month or day that is. @param {'date' | 'original'} key */
  const dateBad = (key) => badDate === key || DATES[key].some((k) => badValue(k, album[k]));
  const badDate = $derived(Object.entries(drafts).find(([, v]) => v !== null && !parseDate(v))?.[0] ?? null);

  const matched = $derived(!!detail?.matched);
  // Files left as they are don't count: the worker skips them.
  const unreadable = $derived((detail?.files ?? []).filter((f) => f.error && !f.ignored).map((f) => f.name));
  /** They are skipped from now on; in an album of disc folders, each is its disc's. */
  async function leaveThem() {
    if (!detail) return;
    busy = true;
    const own = detail.folder;
    const named = [...unreadable];
    for (const file of named) {
      const at = file.lastIndexOf('/');
      const where = { folder: at < 0 ? own : `${own ? `${own}/` : ''}${file.slice(0, at)}`, name: file.slice(at + 1) };
      const result = await api(`/api/libraries/${library?.id}/leave`, { ...where, ignore: true });
      if (!isOk(result.status)) {
        fault = sentence(result, 'That wasn’t kept. Try again.');
        busy = false;
        return;
      }
    }
    for (const f of detail.files) if (named.includes(f.name)) f.ignored = true;
    busy = false;
  }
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
    let response;
    try {
      response = await fetch('/api/uploads', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': file.type, ...OWN }, body: file });
    } catch {
      // The service couldn't be reached: said as every call says it.
      fault = sentence({ status: 0, data: {} }, '');
      return;
    }
    if (!isOk(response.status)) {
      const data = await response.json().catch(() => ({}));
      fault = sentence({ status: response.status, data }, response.status === 413 ? 'That image is larger than 32 MB.' : 'That image can’t be used. Choose a JPEG or PNG.');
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

  /** The first field holding what a file can't take, in view: its section opened if it was shut. */
  async function showBad() {
    const keys = [...(badDate ? [badDate === 'date' ? 'date' : 'original'] : []), ...badNumbers.filter((x) => !x.at).map((x) => x.key)];
    if (keys.some((k) => /** @type {readonly string[]} */ (RELEASE).includes(k) || ['year', 'month', 'day', 'original_year', 'original_month', 'original_day'].includes(k))) open.release = true;
    if (keys.some((k) => /** @type {readonly string[]} */ (MORE).includes(k))) open.more = true;
    await tick();
    const first = /** @type {HTMLElement | null} */ (dialog?.querySelector('[aria-invalid="true"]'));
    first?.scrollIntoView({ block: 'center' });
    first?.focus({ preventScroll: true });
  }

  async function add() {
    if (busy || !changed || !detail || unreadable.length) return;
    if (badDate || badNumbers.length) return showBad();
    busy = true;
    fault = '';
    const body = {
      folders: [folder],
      album: albumChanges,
      tracks: trackChanges,
      cover: cover ? (cover.upload ? { upload: cover.upload } : { path: cover.path }) : null,
      // One album's edit is written at once (decisions 0079, 0081).
      write: true,
    };
    const result = await sendEdit(body);
    busy = false;
    if (!result.ok) {
      fault = result.reason;
      return;
    }
    await Promise.all([loadAlbums(), loadProposals()]);
    say(`Started: write edits to ${detail.title} · ${changed === 1 ? '1 change' : changed + ' changes'} · progress in Jobs`);
    close();
  }
  // Closing with changes in it asks first; Cancel throws them away, as it says.
  let asking = $state(false);
  function leave() {
    if (changed && !busy) asking = true;
    else close();
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close the editor" onclick={leave}></button>
<div class="cq-sheet" role="dialog" aria-modal="true" aria-labelledby="ed-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => (browsing ? (browsing = false) : leave())}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: nowrap;">
      <div class="cq-stack" style="gap: 4px; min-width: 0;">
        <h2 id="ed-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">Edit {detail?.title ?? ''}</h2>
        <p class="cq-sub" style="margin: 0;">
          {identify && library?.source_for && library.mode === 'copy'
            ? `Every tag, by hand. Save copies the folder into ${library.copy_to} with them, and the original stays as it is. The copy waits in Identify, under that folder, marked Edited, until you add it to Library.`
            : identify
            ? 'Every tag, by hand. Save writes them into its files now; the folder stays in Identify, marked Edited, until you add it to Library. Its Changes, on its row, can undo it.'
            : 'Save writes the changes into its files now. The album’s Changes can undo it.'}
        </p>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={leave}>Close</button>
    </div>

    {#if !loaded}
      <p class="cq-hint">Opening the album…</p>
    {:else if detail}
      {#if unreadable.length}
        <!-- Left as they are here: a folder that music is copied or moved from has no health
             report to say it in (0099; design/screens/Damaged.dc.html). -->
        <div class="ed-unread" role="alert">
          <p>{unreadable.join(', ')} can’t be read, so the album can’t be edited with {unreadable.length === 1 ? 'it' : 'them'}. Left as {unreadable.length === 1 ? 'it is, it stays where it is' : 'they are, they stay where they are'}, and editing skips {unreadable.length === 1 ? 'it' : 'them'}.</p>
          <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={leaveThem}>Leave {unreadable.length === 1 ? 'it as it is' : 'them as they are'}</button>
        </div>
      {/if}
      {#if heldLine}<p class="cq-hint cq-warn" style="margin: 0;" role="alert">{heldLine}</p>{/if}
      {#if matched}
        <p class="cq-hint" style="margin: 0;">Its tags come from a MusicBrainz release. What you change here stays changed: matching it again later doesn’t put the release’s values back.</p>
      {/if}
      {#snippet field(/** @type {string} */ key, /** @type {Record<string, string>} */ model, /** @type {boolean} */ isNew, /** @type {string} */ hint, /** @type {string} */ label)}
        <label class="cq-field {WIDE.includes(key) ? 'is-wide' : ''} {key === 'lyrics' ? 'is-full' : ''}"
          ><span class="cq-hint">{LABELS[key]}</span>{#if key === 'lyrics'}<textarea class="cq-input {isNew ? 'k-changed' : ''}" bind:value={model[key]} placeholder={hint} aria-label={label} spellcheck="false"></textarea>{:else}<input
              class="cq-input {isNew ? 'k-changed' : ''} {badValue(key, model[key]) ? 'is-bad' : ''}"
              aria-invalid={badValue(key, model[key]) ? 'true' : 'false'}
              bind:value={model[key]}
              disabled={model === album && heldAlbum(key)}
              placeholder={model === album && heldAlbum(key) ? 'Kept as it is' : hint}
              inputmode={NUMBERS.includes(key) ? 'numeric' : undefined}
              aria-label={label}
              spellcheck="false"
            />{/if}</label
        >
      {/snippet}

      <div class="ed-grid">
        {#each TOP as key (key)}{@render field(key, album, albumChanged(key), start.mixed[key] ? 'Mixed' : '', LABELS[key])}{/each}
      </div>

      <button type="button" class="ed-group {open.release ? 'is-open' : ''}" aria-expanded={open.release ? 'true' : 'false'} onclick={() => (open.release = !open.release)}
        ><b>Release</b><span>label, catalogue number, dates, format, barcode</span><i aria-hidden="true"></i></button
      >
      {#if open.release}
        <div class="ed-grid">
          {#each RELEASE as key (key)}
            {#if key === 'date' || key === 'original'}
              {@const parts = key === 'date' ? ['year', 'month', 'day'] : ['original_year', 'original_month', 'original_day']}
              <label class="cq-field"
                ><span class="cq-hint">{LABELS[key]}</span><input
                  class="cq-input {releaseChanged(key) ? 'k-changed' : ''} {dateBad(key) ? 'is-bad' : ''}"
                  value={dateValue(key)}
                  oninput={(event) => setDate(key, event.currentTarget.value)}
                  placeholder={parts.some((k) => start.mixed[k]) ? 'Mixed' : 'YYYY-MM-DD'}
                  inputmode="numeric"
                  aria-label={LABELS[key]}
                  aria-invalid={dateBad(key) ? 'true' : 'false'}
                /></label
              >
            {:else}
              {@render field(key, album, albumChanged(key), mixedHint(key), LABELS[key])}
            {/if}
          {/each}
          <button type="button" class="ed-check {album.comp === '1' ? 'is-on' : ''} {albumChanged('comp') ? 'k-changed' : ''}" role="checkbox" aria-checked={album.comp === '1' ? 'true' : 'false'} onclick={() => (album.comp = album.comp === '1' ? '' : '1')}
            ><span class="ed-box" aria-hidden="true"></span>Part of a compilation{start.mixed.comp ? ' (mixed)' : ''}</button
          >
        </div>
        {#if badDate}<p class="cq-fielderr" role="alert" style="margin: 0;">Type the {badDate === 'date' ? 'release date' : 'first release date'} as a year, such as 2012, or with its month and day: 2012-05-04.</p>{/if}
      {/if}

      <button type="button" class="ed-group {open.more ? 'is-open' : ''}" aria-expanded={open.more ? 'true' : 'false'} onclick={() => (open.more = !open.more)}
        ><b>More</b><span>sort name, grouping, comments, copyright, on every track</span><i aria-hidden="true"></i></button
      >
      {#if open.more}
        <div class="ed-grid">
          {#each MORE as key (key)}{@render field(key, album, albumChanged(key), mixedHint(key), LABELS[key])}{/each}
        </div>
      {/if}

      <button type="button" class="ed-group {open.ids ? 'is-open' : ''}" aria-expanded={open.ids ? 'true' : 'false'} onclick={() => (open.ids = !open.ids)}
        ><b>Identifiers</b><span>shown, changed by choosing a release</span><i aria-hidden="true"></i></button
      >
      {#if open.ids}
        <div class="ed-ro">
          {#if ids.release || ids.group || ids.artist}
            <dl class="cq-facts">
              {#if ids.release}<dt>MusicBrainz release</dt><dd>{ids.release}</dd>{/if}
              {#if ids.group}<dt>Release group</dt><dd>{ids.group}</dd>{/if}
              {#if ids.artist}<dt>Album artist</dt><dd>{ids.artist}</dd>{/if}
            </dl>
          {:else}
            <p class="cq-hint">No MusicBrainz identifiers in these files, or not the same in all of them.</p>
          {/if}
          <p class="cq-hint">A mistyped identifier would point every player and later match at another release, so they change only by choosing one in Identify: Identify again, or paste a release link.</p>
          {#if ids.release}<a class="lb-release" style="color: var(--accent-lms); font-weight: 600; font-size: 14px;" href={'https://musicbrainz.org/release/' + ids.release} target="_blank" rel="noopener noreferrer">Open the release on MusicBrainz ↗</a>{/if}
        </div>
      {/if}

      <div class="cq-row" style="justify-content: space-between; flex-wrap: wrap; gap: 8px;">
        <span class="cq-label">Tracks · {names.length} files</span>
        <div class="cq-row" style="gap: 8px; flex-wrap: wrap;">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={numberThem}>Number in file order</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={titleThem}>Titles from file names</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={artistOnAll}>Album artist on every track</button>
        </div>
      </div>
      <div class="cq-stack" style="gap: 10px;">
        <div class="ed-trk ed-trk--more is-head"><span class="ed-disc">Disc</span><span class="ed-num">No.</span><span class="ed-title">Title</span><span class="ed-art">Artist</span><span></span></div>
        {#each names as name, i (name)}
          {@const isOpen = openTrack === name}
          {@const lyrics = tracks[name].lyrics ?? ''}
          <div class="ed-trk ed-trk--more" id="ed-trk-{i}">
            <input class="ed-n ed-disc {isChanged(name, 'disc') ? 'k-changed' : ''} {badValue('disc', tracks[name].disc) ? 'is-bad' : ''}" aria-invalid={badValue('disc', tracks[name].disc) ? 'true' : 'false'} bind:value={tracks[name].disc} disabled={isHeld(name, 'disc')} inputmode="numeric" placeholder="Disc" aria-label="Disc of {name}" />
            <input class="ed-n ed-num {isChanged(name, 'track') ? 'k-changed' : ''} {badValue('track', tracks[name].track) ? 'is-bad' : ''}" aria-invalid={badValue('track', tracks[name].track) ? 'true' : 'false'} bind:value={tracks[name].track} disabled={isHeld(name, 'track')} inputmode="numeric" aria-label="Track number of {name}" />
            <input class="ed-title {isChanged(name, 'title') ? 'k-changed' : ''}" bind:value={tracks[name].title} disabled={isHeld(name, 'title')} placeholder={isHeld(name, 'title') ? 'Kept as it is' : ''} aria-label="Title of {name}" spellcheck="false" />
            <input class="ed-art {isChanged(name, 'artist') ? 'k-changed' : ''}" bind:value={tracks[name].artist} disabled={isHeld(name, 'artist')} placeholder={isHeld(name, 'artist') ? 'Kept as it is' : 'Artist'} aria-label="Artist of {name}" spellcheck="false" />
            <button type="button" class="ed-alltags {isOpen ? 'is-open' : ''} {REST.some((k) => isChanged(name, k)) ? 'k-changed' : ''}" aria-expanded={isOpen ? 'true' : 'false'} aria-label={(isOpen ? 'Close all tags of ' : 'All tags of ') + name} onclick={() => (openTrack = isOpen ? null : name)}>All tags</button>
            <div class="ed-sound">
              <input class="ed-bpm {isChanged(name, 'bpm') ? 'k-changed' : ''} {badValue('bpm', tracks[name].bpm) ? 'is-bad' : ''}" aria-invalid={badValue('bpm', tracks[name].bpm) ? 'true' : 'false'} bind:value={tracks[name].bpm} inputmode="numeric" placeholder="BPM" aria-label="BPM of {name}" />
              <button type="button" class="ed-chipbtn {isChanged(name, 'initial_key') ? 'k-changed' : ''} {keyFor === name ? 'is-on' : ''}" aria-expanded={keyFor === name ? 'true' : 'false'} aria-label="Key of {name}" onclick={() => (keyFor = keyFor === name ? null : name)}>{tracks[name].initial_key || 'Key'}</button>
              <div class="ed-moods {isChanged(name, 'mood') ? 'k-changed' : ''}" role="group" aria-label="Moods of {name}">
                {#each moodsOf(name) as m, mi (mi)}
                  <span class="ed-mood">{m}<button type="button" aria-label="Remove {m}" onclick={() => setMoods(name, moodsOf(name).filter((x) => x !== m))}>×</button></span>
                {/each}
                <input class="ed-moodin" list="ed-moods-list" bind:value={moodDraft[name]} placeholder={moodsOf(name).length ? '+ mood' : 'Moods'} aria-label="Add a mood to {name}" onkeydown={(event) => event.key === 'Enter' && (event.preventDefault(), addMood(name))} onchange={() => addMood(name)} />
              </div>
              <button type="button" class="ed-chipbtn {isChanged(name, 'lyrics') ? 'k-changed' : ''} {lyricsFor === name ? 'is-on' : ''}" aria-expanded={lyricsFor === name ? 'true' : 'false'} onclick={() => (lyricsFor = lyricsFor === name ? null : name)}>{lyrics ? (synced(lyrics) ? 'Synced lyrics' : 'Plain lyrics') : 'Add lyrics'}</button>
            </div>
            <span class="ed-file">{name}</span>
          </div>
          {#if keyFor === name}
            <div class="ed-trkopen">
              <span class="gx-label">Key of {tracks[name].title || name}</span>
              <div class="ed-keys">
                {#each KEYS as k (k)}<button type="button" class="ed-key {tracks[name].initial_key === k ? 'is-on' : ''}" onclick={() => ((tracks[name].initial_key = k), (keyFor = null))}>{k}</button>{/each}
              </div>
              <div class="cq-row" style="justify-content: space-between;">
                <span class="cq-hint">Written as players read it: m for minor, such as Am.</span>
                <button type="button" class="cq-btn cq-btn--ghost" onclick={() => ((tracks[name].initial_key = ''), (keyFor = null))}>No key</button>
              </div>
            </div>
          {/if}
          {#if lyricsFor === name}
            <div class="ed-trkopen">
              <div class="cq-row" style="justify-content: space-between;">
                <span class="gx-label">Lyrics of {tracks[name].title || name}</span>
                {#if synced(lyrics)}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => plainOnly(name)}>Remove the times</button>{/if}
              </div>
              <textarea class="cq-input ed-lyrics {isChanged(name, 'lyrics') ? 'k-changed' : ''}" bind:value={tracks[name].lyrics} placeholder="Type or paste the lyrics. Synced lines start with their time: [00:12.40] First line" aria-label="Lyrics of {name}" spellcheck="false"></textarea>
              <p class="cq-hint" style="margin: 0;">{synced(lyrics) ? 'Synced: each line starts with its time.' : 'Plain lyrics.'} Applied, they go in the track’s lyrics tag and in a {synced(lyrics) ? '.lrc' : '.txt'} file beside it, as lyrics from LRCLIB do; a lyrics file already there is left as it is.</p>
            </div>
          {/if}
          {#if isOpen}
            <div class="ed-trkopen">
              <div class="ed-grid">
                {#each REST as key (key)}{@render field(key, tracks[name], isChanged(name, key), 'none', `${LABELS[key]} of ${name}`)}{/each}
              </div>
              <div class="ed-ro">
                <span class="gx-label">Shown, not edited</span>
                <dl class="cq-facts">
                  {#if facts[name]?.audio}<dt>Audio</dt><dd>{facts[name].audio}</dd>{/if}
                  {#if facts[name]?.loudness}<dt>Loudness</dt><dd>{facts[name].loudness}</dd>{/if}
                  {#if facts[name]?.recording}<dt>MusicBrainz recording</dt><dd>{facts[name].recording}</dd>{/if}
                  {#if facts[name]?.acoustid}<dt>AcoustID</dt><dd>{facts[name].acoustid}</dd>{/if}
                  {#if facts[name]?.other}<dt>Old tags</dt><dd>{facts[name].other}</dd>{/if}
                </dl>
                <p class="cq-hint">The audio’s own properties aren’t tags. Loudness is measured from the audio, so a typed value would change how loud players play the track. Old tags were written by other programs under names the curator doesn’t know; they are kept until cleared with Look up.</p>
              </div>
            </div>
          {/if}
        {/each}
        <datalist id="ed-moods-list">{#each MOODS as m (m)}<option value={m}></option>{/each}</datalist>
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
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (finding = true)}>Find a cover…</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = true)}>{hasCover || cover ? 'Choose another from the folders' : 'Choose from the library’s folders'}</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => picker?.click()}>Upload from this device</button>
            <input bind:this={picker} type="file" accept="image/jpeg,image/png" hidden onchange={upload} />
          </div>
        </div>
      </div>
      {#if browsing}
        <Explorer purpose="cover" start={detail.path} pick={pickCover} cancel={() => (browsing = false)} />
      {/if}
      {#if finding}
        <!-- Every service's covers (decision 0063): the one chosen joins this edit. -->
        <FindArtSheet kind="cover" folder={detail.folder} name={detail.title || detail.folder} now={nowCover} pick={(c) => (cover = c)} close={() => (finding = false)} />
      {/if}

      <p class="cq-sub" style="margin: 0;">Names stay as they are: Rename, in Library, names the folder and files by the library’s pattern.</p>
    {/if}
    {#if asking}
      <Unsaved n={changed} keep={() => (asking = false)} discard={close} />
    {:else}
      <div class="ed-foot">
        {#if fault}<span class="cq-fielderr" role="alert">{fault}</span>
        {:else if badSaid || badDate}<span class="cq-fielderr" role="alert">{badSaid || `Type the ${badDate === 'date' ? 'release date' : 'first release date'} as a year, such as 2012, or with its month and day: 2012-05-04.`}</span>
        {:else}<span class="cq-hint">{busy ? 'Working out the changes from the files…' : changed === 0 ? 'No changes yet' : `${changed === 1 ? '1 change' : changed + ' changes'}, marked in teal`}</span>{/if}
        <div class="cq-row" style="gap: 10px;">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !changed || !detail || unreadable.length > 0} onclick={add}>Save</button>
        </div>
      </div>
    {/if}
  </div>
</div>

<style>
  .ed-unread { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; padding: 12px 14px; border-radius: 12px; background: rgba(224, 167, 88, 0.1); border: 1px solid rgba(224, 167, 88, 0.4); }
  .ed-unread p { flex: 1 1 320px; margin: 0; font-size: 15px; overflow-wrap: anywhere; }
</style>
