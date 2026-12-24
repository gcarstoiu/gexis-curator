<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One of Library's actions for several albums, checked and written where it started
     (decision 0081; design/screens/PreviewJobs3.dc.html, alternative A): Start says for which
     albums, what it changes, what it asks and how long; Find shows its progress; Check and
     write lists the albums it found something for, all ticked, each opening on its changes,
     then Write writes the ticked ones and Discard leaves them all as they were. Closed before
     writing, the run waits on Library as a chip that opens this again. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { current, lib, pokeJobs } from '../../lib/library.svelte.js';
  import { albums as albumStore, loadAlbums, coverUrl } from '../../lib/albums.svelte.js';
  import { sound, duration, loadSound, albumSound } from '../../lib/sound.svelte.js';
  import { albumLyrics, LOOKED } from '../../lib/lyrics.svelte.js';
  import { match, loadProposals, tagRows } from '../../lib/matching.svelte.js';
  import { applyAlbums, undoJob } from '../../lib/applying.svelte.js';
  import { loadArtists, writeArtists, dismiss, pictureUrl, waitingOf } from '../../lib/artists.svelte.js';
  import { runs } from '../../lib/runs.svelte.js';
  import { TEMPLATE } from '../../lib/names.js';
  import { ACTIONS, COLOR, KEEPS, icon, isHeld, waitsOf } from '../../lib/actions.js';
  import { startedOf, saidOf, laterLine, waitsFor } from '../../lib/jobNames.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ action: string, albums?: Album[], run?: string, close: () => void }} */
  let { action, albums = [], run = '', close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  /** @param {string[]} names */
  const listed = (names) => (names.length <= 3 ? names.join(', ').replace(/, ([^,]*)$/, ' and $1') : `${names.slice(0, 2).join(', ')} and ${names.length - 2} more`);
  const LABEL = /** @type {Record<string, string>} */ ({ ...Object.fromEntries(ACTIONS.map(([id, label]) => [id, label])), edit: 'Edit' });
  // svelte-ignore state_referenced_locally
  const name = LABEL[action] ?? action;
  // svelte-ignore state_referenced_locally
  const unit = action === 'artists' ? 'artist' : 'album';

  // The run this sheet shows: one that already exists, or the one Start makes.
  // svelte-ignore state_referenced_locally
  let key = $state(run);
  let busy = $state(false);
  const live = $derived(key ? (runs().find((r) => r.key === key) ?? (action === 'artists' ? runs().find((r) => r.key === 'artists') : null) ?? null) : null);
  // Between Start and the job list showing it: finding.
  let starting = $state(false);
  // Its job ended: what it found is read again before the sheet says it found nothing,
  // as the job list can tell of the end before the albums are read (walk, 22 December).
  const jobId = $derived(key.startsWith('job:') ? Number(key.slice(4)) : null);
  const ended = $derived(jobId !== null && lib.jobs.some((j) => j.id === jobId && !['running', 'queued', 'paused'].includes(j.state)));
  let reread = $state(false);
  // Seen looking in this sheet: what it found shows only once all of it is read, not the
  // albums the list happened to have as it ended (rc.21 findings).
  let watched = $state(false);
  $effect(() => {
    if (live?.state === 'finding') watched = true;
  });
  $effect(() => {
    if (ended && (watched || !live) && !reread)
      untrack(async () => {
        await Promise.all([loadProposals(), loadAlbums(), loadArtists()]);
        reread = true;
      });
  });
  // A sound analysis held by its hours, set in Settings → Sound (decision 0047), says so.
  const held = $derived.by(() => {
    const j = jobId === null ? null : lib.jobs.find((x) => x.id === jobId);
    if (!j || j.waiting === undefined) return '';
    return j.waiting ? `Waits until ${j.waiting}, as set in Settings → Sound` : 'Paused in Settings → Sound';
  });
  const phase = $derived(!key ? 'ask' : ended && watched && !reread ? 'finding' : live ? live.state : starting || (ended && !reread) ? 'finding' : ended ? 'empty' : 'gone');
  $effect(() => {
    if (live && starting) starting = false;
  });
  // Written or discarded elsewhere, with no job to tell of: nothing left to show.
  $effect(() => {
    if (phase === 'gone' && !busy) close();
  });
  // Found nothing to write: why, from its job's albums.
  let nothing = $state('');
  $effect(() => {
    if (phase !== 'empty' || jobId === null) return;
    untrack(async () => {
      const { status, data } = await api(`/api/jobs/${jobId}/units`);
      const units = isOk(status) ? /** @type {any[]} */ (data.units ?? []) : [];
      if (elsewhere.length) {
        nothing = elsewhereLine;
        return;
      }
      const why = [...new Set(units.map((u) => (u.state === 'failed' ? u.error : u.result?.reason)).filter(Boolean))];
      nothing = units.length
        ? `${name} found nothing to write for ${count(units.length, unit)}.${why.length ? ` ${why.slice(0, 3).join(' ')}` : ''}`
        : `${name} found nothing to write.`;
    });
  });

  // ---- Start: for which albums, what it changes, what it asks, how long
  // Albums whose changes from another action wait to be written are left out (0081); a look-up
  // or an analysis keeps them, and takes them once those are written (rc.21 findings).
  // svelte-ignore state_referenced_locally
  const left = albums.filter(isHeld);
  // svelte-ignore state_referenced_locally
  const taking = albums.filter((a) => !isHeld(a));
  // svelte-ignore state_referenced_locally
  const keeps = KEEPS.includes(action);
  const waits = waitsOf(left);
  const folders = (keeps ? [...taking, ...left] : taking).map((a) => a.folder);
  const tracks = (taking.length ? taking : left).reduce((n, a) => n + (a.files ?? 0), 0);
  const artistNames = [...new Set(taking.map((a) => a.artist).filter(Boolean))];

  let old = $state(/** @type {{ name: string, files: number, albums: number, example: string, read_by?: string[], over?: boolean }[] | null} */ (null));
  let keep = $state(/** @type {Record<string, boolean>} */ ({}));
  let oldFault = $state('');
  onMount(async () => {
    dialog?.focus();
    loadProposals();
    if (action === 'sound') loadSound();
    if (action === 'artists') loadArtists();
    if (key || action !== 'clean' || !folders.length) return;
    const { status, data } = await api(`/api/libraries/${current()?.id}/old-tags`, { folders });
    if (!isOk(status)) {
      oldFault = 'The old tags couldn’t be read. Try again.';
      return;
    }
    const used = (data.tags ?? []).filter((/** @type {{ read_by?: string[], over?: boolean }} */ t) => t.read_by?.length && !t.over).map((/** @type {{ name: string }} */ t) => t.name);
    keep = Object.fromEntries([...(data.keep ?? []), ...used].map((/** @type {string} */ n) => [n, true]));
    old = data.tags;
  });
  const clearing = $derived((old ?? []).filter((t) => !keep[t.name]));

  const facts = $derived.by(() => {
    const forWhom = !taking.length ? 'No album for now' : action === 'artists' ? `${count(artistNames.length, 'artist')}: ${listed(artistNames)}` : `${count(taking.length, 'album')}: ${listed(taking.map((a) => a.title))}`;
    const minutes = Math.max(1, Math.round((tracks * 1.5) / 90));
    const long = duration(tracks, sound.settings, sound.models === 'ready');
    /** @type {Record<string, [string, string, string]>} */
    const what = {
      rename: [`Folder and file names, by the library’s pattern, ${current()?.template || TEMPLATE}. Disc folders, an album in two folders and a folder holding two albums are put right. No tag is touched; an album already named so is left as it is.`, 'No outside service.', 'A moment for each album.'],
      covers: ['A front cover for each, embedded in its files and saved as cover.jpg in its folder, from the first of your cover sources that has one for its release.', 'Your cover sources, in the order set in Settings → Profiles.', 'A request or two for each album.'],
      clean: ['Clears the tags ticked below, which other programs left. The tags your players read stay.', 'No outside service.', 'A moment for each album.'],
      sound: [`Each track’s tempo and key${sound.models === 'ready' ? ', moods and styles' : ''}, worked out from the sound on this server. Styles are added to the genres; a tempo or key already in a file is kept.`, 'None: it runs here. Nothing is sent anywhere.', long ? `${long.startsWith('less') ? 'Less' + long.slice(4) : `About ${long}`} at your settings in Settings → Sound; slower processors take longer.` : 'The analysis is paused in Settings → Sound: it starts once you choose when it runs.'],
      lyrics: ['Lyrics for each track without synced lyrics, by its title, artist, album and length; synced where LRCLIB has them, as a file beside the track.', 'LRCLIB.', `About ${minutes < 60 ? count(minutes, 'minute') : count(Math.round(minutes / 60), 'hour')}: LRCLIB is asked about 90 times a minute.`],
      artists: ['A picture, a background and a biography for each artist with a folder of their own, with its source and licence.', 'MusicBrainz, then your sources for pictures and biographies, in the order set in Settings → Profiles.', 'A few requests for each artist.'],
    };
    const [changes, asks, takes] = what[action] ?? ['', '', ''];
    return [
      ['For', forWhom],
      ...(left.length
        ? [
            keeps
              ? ['Later', laterLine(action, waits, taking.length ? 'more ' : '')]
              : ['Left out', `${count(left.length, 'album')}: ${waitsFor(waits)} for ${left.length === 1 ? 'it' : 'them'} isn’t written yet. Write or discard it, then start ${name} again.`],
          ]
        : []),
      ['Changes', changes],
      ['Asks', asks],
      ['Takes', takes],
      ['Then', 'What it finds shows here for you to check. Nothing is written until you say Write.'],
    ];
  });
  const canStart = $derived(!busy && (taking.length > 0 || (keeps && left.length > 0)) && (action !== 'clean' || clearing.length > 0));

  async function start() {
    if (!canStart) return;
    busy = true;
    const library = current()?.id;
    /** @type {{ status: number, data: Record<string, any> }} */
    let result;
    if (action === 'rename') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, rename: true });
    else if (action === 'covers') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, find_cover: true });
    else if (action === 'clean') result = await api(`/api/libraries/${library}/edit`, { folders, album: {}, clean: clearing.map((t) => t.name), keep: (old ?? []).filter((t) => keep[t.name]).map((t) => t.name) });
    else if (action === 'artists') result = await api(`/api/libraries/${library}/artists/look-up`, { folders });
    else result = await api(`/api/libraries/${library}/${action}`, { folders });
    busy = false;
    if (!isOk(result.status)) {
      fail([{ head: `${name} didn’t start.`, text: why(result).text }], why(result).ref);
      return;
    }
    if (keeps && result.data.job == null) {
      // Every album waits: nothing runs yet. Worded before the sheet, and what it was given, go.
      const line = laterLine(action, waits);
      await Promise.all([pokeJobs(), loadAlbums()]);
      close();
      say(line);
      return;
    }
    if (left.length) loadAlbums();
    starting = true;
    key = result.data.job?.id != null ? `job:${result.data.job.id}` : action === 'artists' ? 'artists' : '';
    await pokeJobs();
  }

  // ---- Find: how far it has got; Stop leaves nothing written
  const pct = $derived(live && live.total ? Math.round((100 * live.done) / live.total) : 0);
  async function stop() {
    if (!live?.job) return;
    const { data } = await api(`/api/jobs/${live.job}/cancel`, {});
    await Promise.all([pokeJobs(), loadAlbums()]);
    close();
    say(`Cancelled: ${data.job ? saidOf(data.job) : name.toLowerCase()} · nothing was written`);
  }
  // The albums it was asked for that wait for something to be written first: with the run
  // while it goes on, then on their own.
  const still = $derived.by(() => {
    if (!keeps) return '';
    const mine = jobId === null ? null : lib.jobs.find((x) => x.id === jobId)?.left;
    const w = mine ?? lib.later.find((l) => l.library === current()?.id && l.action === action)?.waits;
    return w ? laterLine(action, w, 'more ') : '';
  });
  // What a look-up or an analysis found for albums the other then found something for too:
  // both wait in the other's sheet, and are written together.
  const elsewhere = $derived(keeps ? match.proposals.filter((p) => p.state === 'edited' && !p.alone && p[/** @type {'sound' | 'lyrics'} */ (action)] && p.action !== action) : []);
  const elsewhereLine = $derived(
    elsewhere.length
      ? `What it found for ${count(elsewhere.length, live ? 'more album' : 'album')} is in the ${action === 'lyrics' ? 'Sound' : 'Lyrics'} sheet, and is written with what ${action === 'lyrics' ? 'Sound' : 'Lyrics'} found.`
      : '',
  );

  // ---- Check and write: the albums found for, all ticked; each opens on its changes
  let off = $state(/** @type {Set<string>} */ (new Set()));
  let open = $state('');
  /** @type {Record<string, { k: string, now: string, after: string, mono?: boolean, img?: string }[] | string>} */
  let details = $state({});
  const items = $derived.by(() => {
    if (!live || live.state !== 'ready') return [];
    if (live.action === 'artists')
      return live.artists.map((a) => ({ id: `a:${a.id}`, title: a.name, sub: waitingOf(a).map((t) => (t === 'bio' ? 'biography' : t)).join(', '), img: pictureUrl(a), round: true, ref: a, error: a.detail?.write_error ?? '' }));
    return live.proposals.map((p) => {
      const album = albumStore.list.find((x) => x.folder === p.folder);
      return { id: `p:${p.id}`, title: p.title, sub: [p.artist, summary(p)].filter(Boolean).join(' · '), img: album ? coverUrl(album, true) : null, round: false, ref: p, error: p.error ?? '' };
    });
  });
  const ticked = $derived(items.filter((i) => !off.has(i.id)));
  /** One line on what waits for an album. @param {any} p */
  function summary(p) {
    const n = p.changed_files ?? p.files ?? 0;
    if (live?.action === 'rename') return p.to?.[0] && p.to[0] !== p.folder ? `to ${p.to[0]}` : `${count(n, 'file name')}`;
    if (live?.action === 'covers') return 'Front cover found';
    if (live?.action === 'clean') return `Old tags in ${count(n, 'file')}`;
    if (live?.action === 'sound') return `Tempo, key and moods${p.lyrics ? ', and its lyrics,' : ''} for ${count(n, 'track')}`;
    if (live?.action === 'lyrics') return `Lyrics${p.sound ? ', and its tempo, key and moods,' : ''} for ${count(n, 'track')}`;
    return `${count(n, 'file')} changed`;
  }
  /** @param {any} item */
  function tick(item) {
    const next = new Set(off);
    if (next.has(item.id)) next.delete(item.id);
    else next.add(item.id);
    off = next;
  }
  function tickAll() {
    off = ticked.length === items.length ? new Set(items.map((i) => i.id)) : new Set();
  }
  /** @param {any} item */
  async function toggle(item) {
    open = open === item.id ? '' : item.id;
    if (!open || details[item.id]) return;
    details = { ...details, [item.id]: await detailOf(item) };
  }
  /** What an album's row shows opened: before → after. @param {any} item */
  async function detailOf(item) {
    const library = current()?.id ?? 0;
    if (live?.action === 'artists') {
      const a = item.ref;
      return waitingOf(a).map((t) => ({ k: t === 'bio' ? 'Biography' : t === 'picture' ? 'Picture' : 'Background', now: a.has?.length ? 'What its folder has' : 'None', after: `${a.detail?.[t]?.source ?? ''}${a.detail?.[t]?.licence ? ` · ${a.detail[t].licence}` : ''}` }));
    }
    const p = item.ref;
    if (live?.action === 'sound') {
      const got = await albumSound(library, p.folder);
      const rows = (got?.tracks ?? []).slice(0, 4).map((/** @type {any} */ t) => ({ k: t.file, now: '', after: t.skipped ? 'Not analysed' : `${t.bpm} BPM · ${t.key}${t.moods?.length ? ` · ${t.moods.map((/** @type {any} */ m) => m.name).join(', ')}` : ''}` }));
      return rows.length ? rows : 'Nothing to show.';
    }
    if (live?.action === 'lyrics') {
      const got = await albumLyrics(library, p.folder);
      const rows = Object.entries(got?.tracks ?? {}).slice(0, 5).map(([file, t]) => ({ k: file, now: '', after: LOOKED[/** @type {any} */ (t).state] ?? String(/** @type {any} */ (t).state) }));
      return rows.length ? rows : 'Nothing to show.';
    }
    const { status, data } = await api(`/api/proposals/${p.id}`);
    if (!isOk(status)) return 'Its changes couldn’t be read. Try again.';
    const changes = /** @type {any[]} */ (data.proposal?.chosen?.changes ?? []);
    if (live?.action === 'rename') {
      const moved = changes.filter((c) => c.path);
      const dir = (/** @type {string} */ x) => x.split('/').slice(0, -1).join('/');
      const into = [...new Set(moved.map((c) => dir(c.path.to)))];
      const from = [...new Set(moved.map((c) => (c.folder ? c.folder : dir(c.path.from))))];
      return [
        { k: from.length > 1 || into.length > 1 ? 'Folders' : 'Folder', now: from.join('\n') || p.folder, after: into.join('\n') || p.folder, mono: true },
        ...moved.filter((c) => c.file.split('/').pop() !== c.path.to.split('/').pop()).slice(0, 3).map((c, i) => ({ k: i ? '' : 'Files', now: c.file, after: c.path.to.split('/').pop(), mono: true })),
      ];
    }
    if (live?.action === 'clean') {
      /** @type {Record<string, number>} */
      const dropped = {};
      for (const c of changes) for (const n of c.drop ?? []) dropped[n] = (dropped[n] ?? 0) + 1;
      return Object.entries(dropped).map(([n, k]) => ({ k: n, now: count(k, 'file'), after: 'Removed' }));
    }
    if (live?.action === 'covers') return [{ k: 'Front cover', now: item.img ? 'The one it has' : 'None', after: 'Found for its release', img: `/api/proposals/${p.id}/cover` }];
    // Each field's change, as the album's other sheets show it: where, before → after.
    const rows = tagRows(changes).slice(0, 8).map((r) => ({ k: `${r.field} · ${r.where}`, now: r.now, after: String(r.after).slice(0, 80) }));
    return rows.length ? rows : 'Nothing changes.';
  }

  /** Write the ticked; leave the others as they were. */
  async function write() {
    if (!live || !ticked.length || busy) return;
    busy = true;
    if (live.action === 'artists') {
      const ids = ticked.map((i) => i.ref.id);
      for (const i of items.filter((x) => off.has(x.id))) await dismiss(i.ref.id);
      const result = await writeArtists(ids);
      busy = false;
      if (!isOk(result.status)) return fail([{ head: 'The pictures weren’t written.', text: why(result).text }], why(result).ref);
      await pokeJobs();
      close();
      say(`${startedOf(result.data.job)} · Put back, on each artist’s page, removes them`);
      return;
    }
    const leaving = items.filter((x) => off.has(x.id)).map((x) => x.ref.id);
    if (leaving.length) await api(`/api/libraries/${current()?.id}/unedit`, { proposals: leaving });
    const result = await applyAlbums(ticked.map((i) => i.ref.id));
    busy = false;
    if (!isOk(result.status)) return fail([{ head: `${name} wasn’t written.`, text: why(result).text }], why(result).ref);
    const job = result.data.job?.id;
    await Promise.all([pokeJobs(), loadAlbums()]);
    close();
    say(startedOf(result.data.job), job != null ? { label: 'Undo', go: () => undoJob(job).then((r) => say(isOk(r.status) ? startedOf(r.data.job) : why(r).text)) } : null);
  }

  /** Leave every album as it was: nothing is written. */
  async function discard() {
    if (!live || busy) return;
    busy = true;
    if (live.action === 'artists') for (const i of items) await dismiss(i.ref.id);
    else await api(`/api/libraries/${current()?.id}/unedit`, { proposals: items.map((i) => i.ref.id) });
    busy = false;
    await Promise.all([loadProposals(), loadAlbums(), loadArtists()]);
    close();
    say(`Discarded · ${name} wrote nothing`);
  }

  // A run's units that failed: what couldn't be worked out, and why.
  let failures = $state(/** @type {{ subject: string, error: string }[]} */ ([]));
  $effect(() => {
    const job = live?.state === 'ready' ? live.job : null;
    if (job == null) return;
    const j = lib.jobs.find((x) => x.id === job);
    if (!j?.units?.failed) return;
    api(`/api/jobs/${job}/units`).then(({ status, data }) => {
      if (isOk(status)) failures = (data.units ?? []).filter((/** @type {any} */ u) => u.state === 'failed').map((/** @type {any} */ u) => ({ subject: u.subject, error: u.error ?? '' }));
    });
  });
  const steps = $derived(['Start', 'Find', 'Check and write'].map((label, i) => {
    const at = phase === 'ask' ? 0 : phase === 'finding' ? 1 : 2;
    return { n: i + 1, label, cls: i === at ? 'is-on' : i < at ? 'is-done' : '' };
  }));
  const title = $derived(`${name} · ${count(live ? (live.state === 'ready' ? items.length : live.total) : action === 'artists' ? artistNames.length : taking.length || (keeps ? left.length : 0), unit)}`);
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />
<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal rs-sheet {phase === 'ready' ? 'is-wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="rs-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <div class="cq-row" style="gap: 12px; flex-wrap: nowrap; min-width: 0;">
        <span class="rs-ico" style="background: {COLOR[action] ?? '#9fb4e8'}26;">{@html icon(action in COLOR ? action : 'apply')}</span>
        <h2 id="rs-title" class="cq-h2" style="margin: 0;">{title}</h2>
      </div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <ol class="rs-steps" aria-label="Steps">
      {#each steps as t (t.n)}<li class={t.cls}><b>{t.n}</b>{t.label}</li>{/each}
    </ol>

    {#if phase === 'ask'}
      <dl class="rs-facts">
        {#each facts as [k, v] (k)}<dt>{k}</dt><dd>{v}</dd>{/each}
      </dl>
      {#if action === 'clean'}
        {#if oldFault}<p class="cq-fielderr" role="alert" style="margin: 0;">{oldFault}</p>
        {:else if !old}<p class="cq-hint">Reading the old tags in these albums…</p>
        {:else if !old.length}<p class="cq-hint">None of these albums has old tags to clear.</p>
        {:else}
          <div class="cq-stack" role="group" aria-label="Old tags" style="gap: 6px;">
            {#each old as t (t.name)}
              <label class="rs-tag">
                <input type="checkbox" checked={!keep[t.name]} onchange={() => (keep = { ...keep, [t.name]: !keep[t.name] })} />
                <span><strong>{t.name}</strong><small>{count(t.files, 'file')} in {count(t.albums, 'album')}{t.read_by?.length ? ` · read by ${t.read_by.join(', ')}` : ''}{t.example ? ` · ${t.example}` : ''}</small></span>
              </label>
            {/each}
          </div>
        {/if}
      {/if}
      <div class="cq-actions" style="justify-content: flex-end;">
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
        <button type="button" class="cq-btn cq-btn--primary" disabled={!canStart} onclick={start}>{action === 'clean' && clearing.length ? `Start · clear ${count(clearing.length, 'tag')}` : 'Start'}</button>
      </div>
    {:else if phase === 'finding'}
      <div class="rs-busy" role="status">
        <strong>{live?.paused ? 'Paused · ' : ''}{ended ? 'Reading what it found…' : live && live.total ? `Finding · ${live.done} of ${count(live.total, unit)}` : 'Starting…'}</strong>
        <div class="rs-bar"><i style="width: {ended ? 100 : pct}%;"></i></div>
        {#if held}<span class="cq-hint">{held}.</span>{/if}
        {#if still}<span class="cq-hint cq-warn">{still}</span>{/if}
        <span class="cq-hint">You can close this: it carries on, and waits on Library until you write it. Nothing is written yet.</span>
      </div>
      <div class="cq-actions" style="justify-content: flex-end;">
        <button type="button" class="cq-btn cq-btn--ghost" disabled={!live?.job} onclick={stop}>Stop</button>
        <button type="button" class="cq-btn cq-btn--quiet" onclick={close}>Close</button>
      </div>
    {:else if phase === 'empty'}
      <p class="cq-sub" style="margin: 0;">{nothing || 'Reading what it found…'}</p>
      <div class="cq-actions" style="justify-content: flex-end;">
        <button type="button" class="cq-btn cq-btn--primary" onclick={close}>Close</button>
      </div>
    {:else if phase === 'ready'}
      <p class="cq-sub" style="margin: 0;">Found for {count(items.length, unit)}. Nothing is written yet: open {items.length === 1 ? 'it' : `an ${unit}`} to see its changes{items.length === 1 ? '' : `, untick one to leave it as it is`}.</p>
      {#if elsewhereLine}<p class="cq-hint" style="margin: 0;">{elsewhereLine}</p>{/if}
      {#if still}<p class="cq-hint cq-warn" style="margin: 0;">{still}</p>{/if}
      {#if failures.length}
        <p class="cq-hint cq-warn" style="margin: 0;">{failures.length === 1 ? '1 album' : `${failures.length} albums`} couldn’t be worked out: {failures.slice(0, 3).map((f) => `${f.subject} (${f.error.replace(/\.$/, '')})`).join('; ')}{failures.length > 3 ? '; …' : ''}.</p>
      {/if}
      <div class="rs-list">
        <div class="rs-head">
          <button type="button" class="cq-check {ticked.length === items.length ? 'is-on' : ticked.length ? 'is-mixed' : ''}" aria-label="Tick every {unit}" onclick={tickAll}><span class="cq-check__box"></span></button>
          <span>{unit === 'artist' ? 'Artist' : 'Album'} · {ticked.length === items.length ? 'all ticked' : `${ticked.length} of ${items.length} ticked`}</span>
        </div>
        {#each items as item (item.id)}
          {@const on = !off.has(item.id)}
          {@const opened = open === item.id}
          {@const d = details[item.id]}
          <div class="rs-row {opened ? 'is-open' : ''} {on ? '' : 'is-out'}">
            <div class="rs-main">
              <button type="button" class="cq-check {on ? 'is-on' : ''}" aria-label="Tick {item.title}" onclick={() => tick(item)}><span class="cq-check__box"></span></button>
              <button type="button" class="rs-text" aria-expanded={opened} onclick={() => toggle(item)}>
                <span class="rs-thumb {item.img ? '' : 'is-none'} {item.round ? 'is-round' : ''}">{#if item.img}<img src={item.img} alt="" />{/if}</span>
                <span class="rs-gtext"><strong>{item.title}</strong><span>{item.sub}</span>{#if item.error}<span class="rs-err">Not written: {item.error.replace(/\.$/, '')}.</span>{/if}</span>
                <span class="rs-chev" aria-hidden="true"></span>
              </button>
            </div>
            {#if opened}
              <div class="rs-detail">
                {#if !d}<span class="cq-hint">Reading its changes…</span>
                {:else if typeof d === 'string'}<span class="cq-hint">{d}</span>
                {:else}
                  {#each d as r, i (i)}
                    <div class="rs-d"><span class="rs-k">{r.k}</span><span class="rs-now {r.mono ? 'is-mono' : ''}">{r.now}</span><span class="rs-arrow" aria-hidden="true">→</span><span class="rs-after {r.mono ? 'is-mono' : ''}">{#if r.img}<img class="rs-art" src={r.img} alt="" />{/if}{r.after}</span></div>
                  {/each}
                {/if}
              </div>
            {/if}
          </div>
        {/each}
      </div>
      <div class="rs-foot">
        <p class="cq-hint" style="margin: 0;">{action === 'artists' ? 'Once written, Put back on each artist’s page removes it.' : 'Once written, each album’s Changes, in Library, can undo it.'}</p>
        <div class="cq-actions" style="justify-content: flex-end;">
          <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={discard}>Discard</button>
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !ticked.length} onclick={write}>Write {count(ticked.length, unit)}</button>
        </div>
      </div>
    {/if}
  </div>
</div>

<style>
  .rs-sheet.is-wide { width: min(780px, calc(100vw - 32px)); }
  .rs-ico { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 14px; }
  .rs-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .rs-steps { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
  .rs-steps li { display: inline-flex; align-items: center; gap: 8px; min-height: 30px; padding: 0 12px 0 4px; border-radius: var(--r-pill); background: var(--fill); font-size: 13px; color: var(--ink-quiet); }
  .rs-steps b { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: var(--fill-raised); font: 700 12px var(--font-mono); }
  .rs-steps li.is-on { color: var(--ink); background: var(--fill-raised); font-weight: 600; }
  .rs-steps li.is-on b { background: var(--accent-lms); color: var(--ink-on-accent); }
  .rs-steps li.is-done b { background: rgba(126, 214, 188, 0.22); color: var(--accent-lms); }
  .rs-facts { margin: 0; display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 8px 14px; font-size: 15px; }
  .rs-facts dt { color: var(--ink-quiet); }
  .rs-facts dd { margin: 0; overflow-wrap: anywhere; }
  .rs-tag { display: flex; gap: 10px; align-items: flex-start; padding: 8px 10px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: var(--fill-card); cursor: pointer; }
  .rs-tag input { margin-top: 3px; width: 18px; height: 18px; accent-color: var(--accent-lms); }
  .rs-tag span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .rs-tag small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rs-busy { display: flex; flex-direction: column; gap: 8px; padding: 8px 0; }
  .rs-busy strong { font-size: 16px; }
  .rs-bar { height: 6px; border-radius: 3px; background: var(--fill-raised); overflow: hidden; }
  .rs-bar i { display: block; height: 100%; border-radius: 3px; background: var(--accent-lms); }
  .rs-list { display: flex; flex-direction: column; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); overflow: hidden; }
  .rs-head { display: flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 12px 0 4px; border-bottom: 1px solid var(--line); font-size: 14px; color: var(--ink-quiet); }
  .rs-row { border-bottom: 1px solid var(--line); }
  .rs-row:last-child { border-bottom: 0; }
  .rs-row.is-open { background: rgba(126, 214, 188, 0.05); }
  .rs-row.is-out .rs-gtext, .rs-row.is-out .rs-thumb { opacity: 0.5; }
  .rs-main { display: grid; grid-template-columns: 44px minmax(0, 1fr); align-items: center; padding: 0 8px 0 4px; }
  .rs-text { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; gap: 12px; align-items: center; min-height: 58px; padding: 6px 0; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .rs-thumb { width: 40px; height: 40px; border-radius: 8px; overflow: hidden; background: var(--fill-raised); }
  .rs-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .rs-thumb.is-none { background: transparent; border: 1px dashed var(--line-strong); box-sizing: border-box; }
  .rs-thumb.is-round { border-radius: 50%; }
  .rs-gtext { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .rs-gtext strong { font-size: 15px; overflow-wrap: anywhere; }
  .rs-gtext > span { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rs-gtext > .rs-err { color: var(--accent-warn); }
  .rs-chev { width: 8px; height: 8px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); margin: 0 8px 4px; }
  [aria-expanded='true'] > .rs-chev { transform: rotate(225deg); margin: 4px 8px 0; }
  .rs-detail { display: flex; flex-direction: column; gap: 8px; padding: 2px 16px 16px 100px; }
  .rs-d { display: grid; grid-template-columns: 110px minmax(0, 1fr) 16px minmax(0, 1fr); gap: 10px; align-items: center; font-size: 14px; }
  .rs-k { color: var(--ink-quiet); font-size: 13px; overflow-wrap: anywhere; }
  .rs-now, .rs-after { display: flex; align-items: center; gap: 8px; min-width: 0; overflow-wrap: anywhere; white-space: pre-line; }
  .rs-now { color: var(--ink-quiet); }
  .rs-after { color: var(--accent-lms); }
  .rs-now.is-mono, .rs-after.is-mono { font-family: var(--font-mono); font-size: 13px; }
  .rs-arrow { color: var(--ink-quiet); text-align: center; }
  .rs-art { width: 40px; height: 40px; border-radius: 6px; object-fit: cover; }
  .rs-foot { position: sticky; bottom: -24px; display: flex; flex-direction: column; gap: 10px; margin: 0 -24px -24px; padding: 14px 24px 20px; border-top: 1px solid var(--line); background: var(--bg-panel); }
  @media (max-width: 640px) {
    .rs-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .rs-facts dd { margin-bottom: 8px; }
    .rs-detail { padding: 0 12px 14px 16px; gap: 10px; }
    .rs-d { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .rs-arrow { display: none; }
    .rs-after::before { content: '→'; color: var(--ink-quiet); }
    .rs-foot { bottom: -20px; margin: 0 -16px -20px; padding: 12px 16px 16px; }
  }
</style>
