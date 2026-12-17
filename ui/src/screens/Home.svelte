<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Home with the health report inside (Phase 13; option A on the design canvas, version 98;
     decision 0042): the library, five health meters, what to do beside the latest changes,
     and the full report folded below. The health report's old address opens it here. -->
<script>
  import { onMount, tick, untrack } from 'svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { api } from '../lib/api.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, current, latestCheck, progress, checkLibrary, changeCheck, describeLibrary, when } from '../lib/library.svelte.js';
  import { match, matching } from '../lib/matching.svelte.js';
  import { writingJob, size } from '../lib/applying.svelte.js';
  import MatchSheet from './shared/MatchSheet.svelte';
  import CheckSheet from './shared/CheckSheet.svelte';
  import ArtistsSheet from './shared/ArtistsSheet.svelte';
  import AnalyseSheet from './shared/AnalyseSheet.svelte';
  import RunningNow from './shared/RunningNow.svelte';
  import FindLyricsSheet from './shared/FindLyricsSheet.svelte';
  import { lyrics, loadLyrics } from '../lib/lyrics.svelte.js';
  import { sound, loadSound, loadLibrarySound } from '../lib/sound.svelte.js';
  import { artists, loadArtists } from '../lib/artists.svelte.js';
  import Report from './home/Report.svelte';
  import { count, since, change } from './home/home.js';

  /** @type {{ report?: boolean }} */
  let { report: atReport = false } = $props();

  let sheet = $state(/** @type {'' | 'match' | 'check' | 'artists' | 'analyse' | 'lyrics'} */ (''));
  /** Which checks of the report are open. @type {Record<string, boolean>} */
  let open = $state({});

  const library = $derived(current());
  const described = $derived(library ? describeLibrary(library) : null);
  const now = $derived(progress());
  const check = $derived(latestCheck());
  const report = $derived(lib.report);
  const previous = $derived(lib.previous);
  const running = $derived(matching() ?? writingJob());
  const TITLES = /** @type {Record<string, string>} */ ({ match: 'Matching new music', apply: 'Applying the preview', undo: 'Putting albums back' });
  /** @param {import('../lib/library.svelte.js').Job} j */
  const title = (j) => (j.kind === 'apply' && j.params?.after ? 'Applying sure matches' : TITLES[j.kind]);

  // What a match would take, and what isn't about albums: the AcoustID key, plugin
  // updates and undo's space. Asked again when a job ends.
  /** @type {any} */
  let plan = $state(null);
  /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
  let upkeep = $state([]);
  async function loadAside() {
    if (!library) return;
    const [planned, keys, plugins, undo] = await Promise.all([
      api(`/api/libraries/${library.id}/match/plan`),
      api('/api/keys'),
      api('/api/plugins'),
      api('/api/undo'),
    ]);
    if (planned.status === 200) plan = planned.data;
    loadArtists();
    loadSound();
    loadLibrarySound();
    loadLyrics();
    /** @type {{ title: string, meta: string, page: 'settings' | 'plugins', action: string }[]} */
    const items = [];
    if (keys.status === 200 && !keys.data.acoustid?.set) {
      items.push({ title: 'Add your AcoustID key', meta: 'Files with wrong or missing tags can’t be identified by their sound until a key is added.', page: 'settings', action: 'Settings' });
    }
    if (plugins.status === 200) {
      for (const p of plugins.data.plugins.filter((/** @type {any} */ p) => p.update && !p.blocked)) {
        items.push({ title: `${p.name} ${p.update} is out`, meta: `You have ${p.version}, from the plugin catalogue.`, page: 'plugins', action: 'Plugins' });
      }
    }
    if (undo.status === 200 && undo.data.albums) {
      items.push({ title: `Undo records use ${size(undo.data.bytes)}`, meta: `For ${count(undo.data.albums, 'album')} written, kept until you clear them.`, page: 'settings', action: 'Settings' });
    }
    upkeep = items;
  }
  onMount(loadAside);
  // Again when another library is shown, or a job ends.
  const finishedJobs = $derived(lib.jobs.filter((j) => j.state === 'finished').length);
  $effect(() => {
    void library?.id;
    void finishedJobs;
    untrack(loadAside);
  });

  // The health report's address opens Home at the report.
  $effect(() => {
    if (!atReport || !report) return;
    untrack(() => tick().then(() => document.getElementById('report')?.scrollIntoView({ block: 'start' })));
  });

  /** Open one check of the report and bring it into view. @param {string} section */
  async function show(section) {
    open = { ...open, [section]: true };
    await tick();
    document.getElementById('report-' + section)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // Five meters, each full when all is well, with what changed since the last check and
  // what applying the preview would bring.
  const sections = $derived(Object.fromEntries((report?.sections ?? []).map((s) => [s.section, s])));
  /** @param {string} id */
  const flagged = (id) => new Set((sections[id]?.findings ?? []).map((f) => f.album));
  const waitingToApply = $derived(match.proposals.filter((p) => ['sure', 'picked', 'edited'].includes(p.state)));
  const gainIds = $derived.by(() => {
    const without = flagged('unmatched');
    return waitingToApply.filter((p) => p.release && (p.chosen?.source ?? 'MusicBrainz') === 'MusicBrainz' && without.has(p.folder)).length;
  });
  const gainCovers = $derived.by(() => {
    const without = flagged('artwork');
    return waitingToApply.filter((p) => p.cover && without.has(p.folder)).length;
  });
  const unreadable = $derived(sections.unreadable?.findings.length ?? 0);
  /** @typedef {Record<string, number>} Figures */
  const meters = $derived.by(() => {
    if (!report) return [];
    const s = report.summary;
    const p = previous?.summary ?? null;
    const was = (/** @type {(x: Figures) => number} */ f) => (p ? f(s) - f(p) : null);
    const covered = (/** @type {Figures} */ x) => x.albums - x.no_cover;
    const together = (/** @type {Figures} */ x) => x.albums - x.split;
    return [
      { label: 'albums fully tagged', num: s.complete, total: s.albums, hint: since(was((x) => x.complete)), mood: '' },
      {
        label: 'albums identified on MusicBrainz',
        num: s.matched,
        total: s.albums,
        hint: gainIds ? `${s.matched + gainIds} once the preview is applied` : since(was((x) => x.matched)),
        mood: gainIds ? 'up' : '',
      },
      {
        label: 'albums with a front cover',
        num: covered(s),
        total: s.albums,
        hint: gainCovers ? `${covered(s) + gainCovers} once the preview is applied` : since(was(covered)),
        mood: gainCovers ? 'up' : '',
      },
      { label: 'albums in one folder', num: together(s), total: s.albums, hint: s.split ? `${count(s.split, 'album')} split across folders` : since(was(together)), mood: s.split ? 'warn' : '' },
      { label: 'files that can be read', num: s.files - unreadable, total: s.files, hint: unreadable ? `${count(unreadable, 'file')} can’t be read` : 'every file was read', mood: unreadable ? 'warn' : '' },
    ].map((m) => ({ ...m, pct: m.total ? `${(100 * m.num) / m.total}%` : '0%' }));
  });

  // What to do: what waits in the preview and in review, what a match would take, and the
  // findings only a person can fix.
  const todos = $derived.by(() => {
    const c = match.counts;
    const ready = (c.sure ?? 0) + (c.picked ?? 0) + (c.edited ?? 0);
    const review = (c.review ?? 0) + (c.working ?? 0);
    const items = [];
    if (ready) {
      const gains = [gainIds ? `identifies ${count(gainIds, 'album')}` : '', gainCovers ? `adds ${count(gainCovers, 'cover')}` : ''].filter(Boolean).join(' and ');
      items.push({ n: ready, title: ready === 1 ? 'album ready to apply' : 'albums ready to apply', meta: `${gains ? gains[0].toUpperCase() + gains.slice(1) + '. ' : ''}Nothing is written until you apply.`, action: 'Open the preview', primary: true, go: () => go('preview') });
    }
    if (review) items.push({ n: review, title: review === 1 ? 'album waits for review' : 'albums wait for review', meta: 'No release was close enough to choose without asking.', action: 'Review', primary: false, go: () => go('review') });
    if (c.failed) items.push({ n: c.failed, title: c.failed === 1 ? 'album to try again' : 'albums to try again', meta: 'A service was busy or couldn’t be reached.', action: 'Review', primary: false, go: () => go('review') });
    const fresh = (plan?.reasons?.new ?? 0) + (plan?.reasons?.changed ?? 0);
    if (plan?.checked && fresh) {
      const changed = plan.reasons.changed ?? 0;
      const why = [plan.reasons.new ? `${plan.reasons.new} new` : '', changed ? `${changed} changed since ${changed === 1 ? 'it was' : 'they were'} matched` : ''].filter(Boolean).join(', ');
      items.push({ n: fresh, title: fresh === 1 ? 'album not matched yet' : 'albums not matched yet', meta: `${why[0].toUpperCase()}${why.slice(1)}.`, action: 'Match', primary: false, go: () => (sheet = 'match') });
    }
    const untagged = sections.untagged?.findings.length ?? 0;
    if (untagged) items.push({ n: untagged, title: untagged === 1 ? 'album without any tags' : 'albums without any tags', meta: 'Edit them, or match them if a release can be found.', action: 'Show', primary: false, go: () => show('untagged') });
    const split = sections.split?.findings ?? [];
    if (split.length) items.push({ n: split.length, title: split.length === 1 ? 'album split across folders' : 'albums split across folders', meta: split.slice(0, 2).map((f) => report?.albums[f.album]?.title ?? f.album).join(', '), action: 'Show', primary: false, go: () => show('split') });
    // Artist pictures and biographies (Phase 15): found and waiting, or still to look up.
    const found = artists.list.filter((a) => a.state === 'found' && a.folder).length;
    if (found) items.push({ n: found, title: found === 1 ? 'artist’s picture and biography ready to write' : 'artists’ pictures and biographies ready to write', meta: 'Found and waiting in the preview, with their credits. Nothing is written until you apply.', action: 'Open the preview', primary: false, go: () => go('preview') });
    const missing = artists.plan?.artists ?? 0;
    if (missing) items.push({ n: missing, title: missing === 1 ? 'album artist without a picture or biography' : 'album artists without a picture or biography', meta: 'Looked up from your sources, in order, then waiting in the preview.', action: 'Find them', primary: false, go: () => (sheet = 'artists') });
    // The sound analysis (Phase 16): albums whose tempo, key, moods and styles aren't worked out.
    const unanalysed = sound.job ? 0 : (sound.albums ?? 0);
    if (unanalysed) items.push({ n: unanalysed, title: unanalysed === 1 ? 'album not analysed' : 'albums not analysed', meta: 'Tempo, key, moods and styles from the sound, waiting in the preview before anything is written.', action: 'Analyse', primary: false, go: () => (sheet = 'analyse') });
    // Lyrics (Phase 17), only while they are on: tracks of albums not looked up yet.
    const unlooked = lyrics.on && !lyrics.job ? lyrics.tracks : 0;
    if (unlooked) items.push({ n: unlooked, title: unlooked === 1 ? 'track not looked up for lyrics' : 'tracks not looked up for lyrics', meta: 'Looked up on LRCLIB, synced where they exist, then waiting in the preview.', action: 'Find lyrics', primary: false, go: () => (sheet = 'lyrics') });
    const broken = sections.unreadable?.findings ?? [];
    if (broken.length) items.push({ n: broken.length, title: broken.length === 1 ? 'file that can’t be read' : 'files that can’t be read', meta: 'Set it aside, or leave it as it is.', action: 'Show', primary: false, go: () => show('unreadable') });
    return items;
  });

  // The latest changes: the library's finished checks, matches, applies, put-backs and edits.
  const changes = $derived(
    library
      ? lib.jobs
          .filter((j) => (j.library === String(library.id) || j.library === `${library.id}:you`) && j.state === 'finished')
          .map((j) => ({ j, c: change(j) }))
          .filter((x) => x.c !== null)
          .slice(0, 6)
      : [],
  );

  const matchLabel = $derived(plan?.checked && plan.albums ? `Match ${count(plan.albums, 'album')}` : 'Match new music');

  async function checkNow() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }
  async function toggle() {
    const paused = now?.state === 'paused';
    await changeCheck(paused ? 'resume' : 'pause');
    say(paused ? 'Resumed from the next album' : 'Paused · the current album finishes first');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <span class="gx-label">Library</span>
      <h1 class="cq-h1">{library?.name ?? ''}</h1>
      {#if library && described}
        <!-- Joined with a non-breaking space before each dot, so a wrapped line never starts with one. -->
        <p class="ho-facts">{[count(library.counts.albums, 'album'), count(library.counts.files, 'track'), size(library.counts.bytes), described.mode, `read by ${described.players}`].join('\u00a0· ')}</p>
      {/if}
      <p class="cq-hint" style="margin-top: 4px;">
        {#if check?.finished}Checked {when(check.finished)} · the check writes nothing{:else if check?.active}Checking now · nothing is changed{:else}Not checked yet{/if}
      </p>
    </div>
    <div class="cq-row ho-pagehead-acts">
      <button type="button" class="cq-btn cq-btn--quiet" disabled={!!check?.active} onclick={() => (sheet = 'check')}>{report ? 'Check again' : 'Check the library'}</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={!!matching()} onclick={() => (sheet = 'match')}>{matchLabel}</button>
    </div>
  </div>

  <!-- Every job in progress, first (George's rc.6 findings). -->
  <RunningNow />

  {#if running}
    <section class="cq-card" aria-label="Current job" style="gap: 10px;">
      <div class="cq-row" style="justify-content: space-between;">
        <h2 class="cq-h2">{title(running)}</h2>
        <span class="cq-chip {running.state === 'paused' ? '' : 'cq-chip--ok'}">{running.state}</span>
      </div>
      <div class="cq-bar {running.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {running.units.total ? Math.round((100 * running.units.done) / running.units.total) : 0}%;"></span></div>
      <div class="cq-row" style="justify-content: space-between;">
        <span class="cq-quiet">{running.units.done} of {running.units.total} albums · {running.kind === 'match' ? 'nothing is written' : 'undo kept for every file'}</span>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open the job</button>
      </div>
    </section>
  {:else if now && now.state !== 'finished'}
    <section class="cq-card" aria-label="Checking the library" style="gap: 10px;">
      <div class="cq-row" style="justify-content: space-between;"><h2 class="cq-h2">Checking the library</h2><span class="cq-chip {now.chip}">{now.state}</span></div>
      <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
      <div class="cq-row" style="justify-content: space-between;">
        <span class="cq-quiet">{now.sub}</span>
        <button type="button" class="cq-btn cq-btn--quiet" onclick={toggle}>{now.state === 'paused' ? 'Resume' : 'Pause'}</button>
      </div>
    </section>
  {/if}

  {#if report}
    <section aria-label="Health" class="cq-stack" style="gap: 12px;">
      <SectionLabel>Health</SectionLabel>
      <div class="ho-meters">
        {#each meters as m (m.label)}
          <div class="ho-meter">
            <div class="ho-meter__top"><span class="ho-num">{m.num}</span><span class="cq-quiet">of {m.total}</span></div>
            <span class="ho-meter__label">{m.label}</span>
            <div class="cq-bar ho-thin {m.mood === 'warn' ? 'cq-bar--warn' : ''}" aria-hidden="true"><span style="width: {m.pct};"></span></div>
            <span class="cq-hint {m.mood === 'up' ? 'ho-up' : m.mood === 'warn' ? 'cq-warn' : ''}">{m.hint}</span>
          </div>
        {/each}
      </div>
    </section>
  {:else if !check?.active}
    <section class="cq-card" style="gap: 14px; align-items: flex-start;">
      <h2 class="cq-h2">Not checked yet</h2>
      <p class="cq-sub" style="margin: 0;">A check reads every file’s tags and covers, and changes nothing. Then Home shows the library’s health: what is missing, what disagrees and what is split.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (sheet = 'check')}>Check the library</button>
    </section>
  {/if}

  <div class="ho-cols">
    <section class="cq-card" aria-label="To do">
      <SectionLabel count={todos.length}>To do</SectionLabel>
      {#if todos.length}
        <div>
          {#each todos as t (t.title)}
            <div class="ho-todo">
              <span class="ho-num">{t.n}</span>
              <div class="ho-todo__main"><span class="ho-todo__title">{t.title}</span><span class="ho-todo__meta">{t.meta}</span></div>
              <button type="button" class="cq-btn {t.primary ? 'cq-btn--primary' : 'cq-btn--quiet'}" onclick={t.go}>{t.action}</button>
            </div>
          {/each}
        </div>
      {:else}
        <p class="cq-hint">Nothing waits for you{report ? '' : ' yet'}.</p>
      {/if}
      {#if upkeep.length}
        <p class="ho-sub">Upkeep</p>
        <div>
          {#each upkeep as u (u.title)}
            <div class="ho-todo">
              <span class="ho-dot is-upkeep" style="margin: 0 6px;"></span>
              <div class="ho-todo__main"><span class="ho-todo__title">{u.title}</span><span class="ho-todo__meta">{u.meta}</span></div>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go(u.page)}>{u.action}</button>
            </div>
          {/each}
        </div>
      {/if}
    </section>

    <section class="cq-card" aria-label="Latest changes">
      <SectionLabel>Latest changes</SectionLabel>
      {#if changes.length}
        <div>
          {#each changes as { j, c } (j.id)}
            <div class="ho-time {c?.write ? 'is-write' : ''}">
              <span class="ho-time__when">{when(j.finished)}</span>
              <span class="cq-li__title">{c?.title}</span>
              <span class="cq-li__meta">{c?.meta}</span>
            </div>
          {/each}
        </div>
      {:else}
        <p class="cq-hint">Nothing has run yet.</p>
      {/if}
      <button type="button" class="cq-linkbtn cq-quiet" style="align-self: flex-start;" onclick={() => go('jobs')}>Every job on Jobs</button>
    </section>
  </div>

  {#if report}
    <Report bind:open />
  {/if}
</div>

{#if sheet === 'match' && library}
  <MatchSheet library={library.id} close={() => (sheet = '')} />
{:else if sheet === 'check'}
  <CheckSheet go={checkNow} close={() => (sheet = '')} />
{:else if sheet === 'artists'}
  <ArtistsSheet close={() => (sheet = '')} />
{:else if sheet === 'analyse'}
  <AnalyseSheet close={() => (sheet = '')} />
{:else if sheet === 'lyrics'}
  <FindLyricsSheet close={() => (sheet = '')} />
{/if}
