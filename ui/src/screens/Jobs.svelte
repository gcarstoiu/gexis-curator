<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Jobs.dc.html. -->
<script>
  import { tick } from 'svelte';
  import RunningNow from './shared/RunningNow.svelte';
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, current, progress, changeCheck, when } from '../lib/library.svelte.js';
  import { api } from '../lib/api.js';
  import { match, matching } from '../lib/matching.svelte.js';
  import { undo, loadUndo, undoJob, jobUnits, writingJob, albumName } from '../lib/applying.svelte.js';
  import { change } from './home/home.js';

  // The library's checks (Phase 4), matches (Phase 5), applying and undo (Phase 6, as
  // drawn on the canvas, version 53), and each service's progress and time left (Phase 8,
  // as the approved design draws it).
  /** @type {import('../lib/library.svelte.js').Job | null} */
  let report = $state(null);
  /** A job's report opens below the lists: brought into view, or it seems not to open. @param {import('../lib/library.svelte.js').Job} j */
  async function openReport(j) {
    report = j;
    await tick();
    document.getElementById('job-report')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  /** @type {Record<number, import('../lib/applying.svelte.js').Unit[]>} */
  let units = $state({});
  const running = $derived(matching() ?? writingJob());
  const TITLES = /** @type {Record<string, string>} */ ({ match: 'Matching new music', apply: 'Applying the preview', undo: 'Putting albums back', sound: 'Analysing the sound', models: 'Downloading the mood and style models', lyrics: 'Looking up lyrics' });
  // An apply started by a match whose sure matches are applied when it ends (decision 0041).
  /** @param {{ kind: string, params?: Record<string, any> }} j */
  const title = (j) => (j.kind === 'apply' && j.params?.after ? 'Applying sure matches' : TITLES[j.kind]);
  const DOING = /** @type {Record<string, string>} */ ({ match: 'nothing is written', apply: 'each file written to a copy, checked and swapped in', undo: 'each file checked, then put back as it was', sound: 'nothing is written until you apply the preview', models: 'from essentia.upf.edu', lyrics: 'nothing is written until you apply the preview' });
  const now = $derived(progress());
  const library = $derived(current());
  const NAMES = /** @type {Record<string, string>} */ ({ names: 'New names', clean: 'Old tags', scan: 'Check', report: 'Health report', match: 'Match', pick: 'Look-up', edit: 'Edit', artists: 'Artist look-up', 'artist-files': 'Artist files', apply: 'Apply', undo: 'Undo', sound: 'Sound analysis', models: 'Mood and style models', lyrics: 'Lyrics look-up' });
  // A library's sound analysis runs on its own queue ('<id>:sound'); the models' download
  // belongs to no library (Phase 16).
  const name = (/** @type {import('../lib/library.svelte.js').Job} */ j) =>
    j.kind === 'models'
      ? NAMES.models
      : `${NAMES[j.kind === 'edit' && j.params?.rename ? 'names' : j.kind === 'edit' && j.params?.clean ? 'clean' : j.kind] ?? j.kind} · ${library && [String(library.id), `${library.id}:sound`, `${library.id}:lyrics`, `${library.id}:you`].includes(j.library) ? library.name : 'library ' + j.library.split(':')[0]}`;
  // A check's report job is part of the check, a look-up part of the review, and an edit
  // part of the editor: they show on their own only if they failed.
  // New names from Look up (decision 0055) show too, saying which albums were left as they are.
  const own = $derived(lib.jobs.filter((j) => !['report', 'pick', 'edit'].includes(j.kind) || j.units.failed > 0 || (j.kind === 'edit' && (j.params?.rename || j.params?.clean))));
  // The open match report's albums that got no answer.
  const skipped = $derived.by(() => {
    const open = /** @type {import('../lib/library.svelte.js').Job | null} */ (report);
    return open ? (units[open.id] ?? []).filter((u) => u.state === 'failed') : [];
  });

  /** @param {'pause' | 'resume'} action */
  async function changeMatch(action) {
    if (!running) return;
    await api(`/api/jobs/${running.id}/${action}`, {});
    say(action === 'pause' ? 'Paused · the current album finishes first' : 'Resumed from the next album');
  }
  // The sound analysis and the models' download run beside the library's other jobs (Phase 16).
  const BESIDE = ['sound', 'models', 'lyrics'];
  // Jobs that run beside the library's others show in Running now, above.
  const waiting = $derived(own.filter((j) => !BESIDE.includes(j.kind) && (j.state === 'queued' || j.state === 'paused')).reverse());
  /** @param {import('../lib/library.svelte.js').Job} j */
  const besideMeta = (j) => {
    const { done, total } = j.units;
    const state = j.state === 'paused' ? 'Paused' : j.waiting !== undefined ? (j.waiting ? `Waits until ${j.waiting}, as set in Settings → Sound` : 'Paused in Settings → Sound') : j.state === 'running' ? 'Running beside other jobs' : 'Starting';
    return j.kind === 'models' ? state : `${state} · ${done} of ${total} albums · ${DOING[j.kind]}`;
  };
  /** @param {number} id @param {'pause' | 'resume'} action */
  async function pauseBeside(id, action) {
    await api(`/api/jobs/${id}/${action}`, {});
    say(action === 'pause' ? 'Paused · the albums in progress finish first' : 'Resumed');
  }
  const earlier = $derived(own.filter((j) => j.state === 'finished' || j.state === 'cancelled').slice(0, 6));

  // What apply and undo jobs did, from their units, for the list and the report.
  $effect(() => {
    for (const j of earlier) {
      if (['apply', 'undo'].includes(j.kind) && !units[j.id]) {
        jobUnits(j.id).then((found) => (units = { ...units, [j.id]: found }));
      }
    }
  });
  $effect(() => {
    if (earlier.some((j) => j.kind === 'apply')) loadUndo();
  });
  // A match's report says what that run did (Phase 8, M11): its units, loaded when it opens.
  $effect(() => {
    const open = /** @type {import('../lib/library.svelte.js').Job | null} */ (report);
    if (open && open.kind === 'match' && !units[open.id]) {
      jobUnits(open.id).then((found) => (units = { ...units, [open.id]: found }));
    }
  });
  /** @param {number} id @param {string} state */
  const count = (id, state) => (units[id] ?? []).filter((u) => u.result?.state === state).length;
  const plural = (/** @type {number} */ x) => `${x} ${x === 1 ? 'album' : 'albums'}`;

  /** @param {import('../lib/library.svelte.js').Job} j */
  function meta(j) {
    if (j.state === 'cancelled') return 'Cancelled';
    const failed = j.units.failed ? ` · ${j.units.failed} failed` : '';
    if (j.kind === 'scan') return `${plural(j.units.done)} read · nothing changed${failed}`;
    if (j.kind === 'match') return `${plural(j.units.done)} matched · nothing written${failed}`;
    if (j.kind === 'apply') {
      const not = count(j.id, 'not applied');
      return `${plural(count(j.id, 'applied'))} written${not ? ` · ${not} not applied` : ''}${undo.jobs[j.id] ? ' · undo kept' : ''}${failed}`;
    }
    if (j.kind === 'edit' && (j.params?.rename || j.params?.clean)) return change(j)?.meta ?? '';
    if (j.kind === 'edit') return `${plural(j.units.done)} edited · nothing written${failed}`;
    if (j.kind === 'undo') {
      const part = count(j.id, 'partly undone');
      return `${plural(count(j.id, 'undone'))} put back${part ? ` · ${part} in part` : ''}${failed}`;
    }
    if (j.kind === 'report') return 'Report written';
    if (j.kind === 'sound') return `${plural(j.units.done)} analysed · nothing written until you apply${failed}`;
    if (j.kind === 'lyrics') return `${plural(j.units.done)} looked up · nothing written until you apply${failed}`;
    if (j.kind === 'models') return `Downloaded${failed}`;
    // The artist look-ups' own words, as Home's latest changes give them.
    const said = change(j)?.meta;
    return said ? `${said}${failed}` : `Finished${failed}`;
  }

  // Putting back asks first, saying what changes (George, 16 December 2026).
  /** @typedef {{ job: import('../lib/library.svelte.js').Job, folder?: string, label?: string }} Back */
  let back = $state(/** @type {Back | null} */ (null));
  /** @param {import('../lib/library.svelte.js').Job} job @param {string} [folder] @param {string} [label] */
  const askBack = (job, folder, label) => (back = { job, folder, label });
  const backAt = (/** @type {import('../lib/library.svelte.js').Job} */ j) =>
    new Date(j.started ?? j.created).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  const backHow = $derived(back ? (back.folder ? back.label ?? albumName(back.folder) : plural(undo.jobs[back.job.id]?.albums ?? count(back.job.id, 'applied'))) : '');

  /** @param {import('../lib/library.svelte.js').Job} j @param {string} [folder] @param {string} [label] */
  async function undoApply(j, folder, label) {
    const at = new Date(j.started ?? j.created).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
    const status = await undoJob(j.id, folder);
    if (status !== 202) {
      say(folder ? 'Already put back' : 'Nothing left to put back');
      return;
    }
    const what = folder ? `${label ?? albumName(folder)} goes back to its tags, cover and names` : `${plural(undo.jobs[j.id]?.albums ?? count(j.id, 'applied'))} go back to their tags, covers and names`;
    say(`Undo queued · ${what} from before ${at}`);
  }
  /** @param {import('../lib/applying.svelte.js').Unit} u */
  function written(u) {
    const r = u.result ?? {};
    const files = `${r.written || r.renamed || 0} ${(r.written || r.renamed) === 1 ? 'file' : 'files'}`;
    const where = r.to && r.to !== r.from ? `now in /${r.to}/` : 'tags only';
    const cover = r.cover ? 'cover saved' : r.cover_note ? r.cover_note.replace(/\.$/, '') : '';
    return [files, where, cover].filter(Boolean).join(' · ');
  }
  // An apply or undo that finished after the last check shows in the current card, as drawn.
  const lastWrite = $derived.by(() => {
    const newest = own.find((j) => j.library === String(library?.id));
    return newest && ['apply', 'undo'].includes(newest.kind) && newest.state === 'finished' ? newest : null;
  });
  const applied = $derived.by(() => {
    const open = /** @type {import('../lib/library.svelte.js').Job | null} */ (report);
    return open && open.kind === 'apply' ? (units[open.id] ?? []) : [];
  });

  async function toggle() {
    const paused = now?.state === 'paused';
    await changeCheck(paused ? 'resume' : 'pause');
    say(paused ? 'Resumed from the next album' : 'Paused · the current album finishes first');
  }

  /** A length of time as the job card says it. @param {number} seconds */
  function span(seconds) {
    if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
    if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.round((seconds % 3600) / 60);
    return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
  }

  /** How often the limiter lets a request go to a service. @param {number} every */
  function pace(every) {
    if (every <= 0) return 'no limit';
    if (every < 1) return `${Math.round(1 / every)} a second`;
    if (every === 1) return '1 a second';
    return `1 every ${Number.isInteger(every) ? every : every.toFixed(1)} s`;
  }

  const paused = $derived(running?.state === 'paused');
  const slowed = $derived((running?.services ?? []).filter((s) => s.busy));
  const services = $derived(
    (running?.services ?? []).map((s) => ({
      name: s.name,
      done: s.done,
      left: s.left ?? '–',
      pace: paused ? 'paused' : s.busy ? (s.every >= 1 ? `busy · retry every ${Math.round(s.every)} s` : 'busy') : pace(s.every),
      paceCls: !paused && s.busy ? 'cq-warn' : '',
      time: paused ? '–' : s.left === 0 ? 'done' : s.busy ? 'unknown' : s.seconds_left == null ? '–' : span(s.seconds_left),
    }))
  );
  const sub = $derived.by(() => {
    if (!running) return '';
    const name = library?.name ?? '';
    const { done, total } = running.units;
    if (paused) return `${name} · paused at ${done} of ${total} albums · carries on from album ${done + 1}`;
    // Held by its schedule, set in Settings → Sound (decision 0047).
    if (running.waiting !== undefined) return `${name} · ${done} of ${total} albums · ${running.waiting ? `waits until ${running.waiting}, as set in Settings → Sound` : 'paused in Settings → Sound'}`;
    if (slowed.length) return `${name} · ${done} of ${total} albums · waiting for ${slowed.map((s) => s.name).join(' and ')}`;
    const started = running.started ? ` · started ${new Date(running.started).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}` : '';
    const left = running.kind === 'match' && running.seconds_left ? ` · about ${span(running.seconds_left)} left` : '';
    return running.kind === 'match' ? `${name} · ${done} of ${total} albums${started}${left}` : `${name} · ${done} of ${total} albums · ${DOING[running.kind]}`;
  });

  /** @param {number} id */
  async function cancel(id) {
    await api(`/api/jobs/${id}/cancel`, {});
    say('Cancelled · the current album finishes first');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Jobs</h1>
      <p class="cq-sub">A library's jobs run one after another; the sound analysis and lyrics run beside them. Each outside service keeps its own limit, shared by every library.</p>
    </div>
  </div>

  <RunningNow actions={true} />

  <section class="cq-card" aria-label="Current job">
    {#if running}
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <h2 class="cq-h2">{title(running)}</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{sub}</p>
        </div>
        <span class="cq-chip {paused ? '' : slowed.length ? 'cq-chip--warn' : 'cq-chip--ok'}">{paused ? 'paused' : slowed.length ? 'slowed down' : running.state}</span>
      </div>
      <div class="cq-bar {paused ? 'cq-bar--idle' : slowed.length ? 'cq-bar--warn' : ''}" aria-hidden="true"><span style="width: {running.units.total ? Math.round((100 * running.units.done) / running.units.total) : 0}%;"></span></div>
      {#if slowed.length && !paused}
        <div class="cq-banner" style="margin: 0;">
          <span class="cq-dot" aria-hidden="true"></span>
          <span>{slowed.map((s) => s.name).join(' and ')} {slowed.length > 1 ? 'are' : 'is'} refusing requests as busy. The job sends nothing faster, waits, and tries again every 30 seconds at most. Albums it can’t finish are retried in the next pass, never marked as unmatched.</span>
        </div>
      {/if}
      {#if services.length}
        <div class="cq-tablebox">
          <table class="cq-t" style="min-width: 600px;">
            <thead>
              <tr>
                <th scope="col" style="width: 24%;">Service</th>
                <th scope="col" style="width: 16%;">Done</th>
                <th scope="col" style="width: 16%;">Left</th>
                <th scope="col" style="width: 22%;">Pace</th>
                <th scope="col" style="width: 22%;">Time left</th>
              </tr>
            </thead>
            <tbody>
              {#each services as s (s.name)}
                <tr>
                  <td>{s.name}</td>
                  <td><span class="cq-mono">{s.done}</span></td>
                  <td><span class="cq-mono">{s.left}</span></td>
                  <td><span class={s.paceCls}>{s.pace}</span></td>
                  <td><span class="cq-mono">{s.time}</span></td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
      <div class="cq-actions">
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => changeMatch(running.state === 'paused' ? 'resume' : 'pause')}>{running.state === 'paused' ? 'Resume' : 'Pause'}</button>
      </div>
    {:else if lastWrite}
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <h2 class="cq-h2">{title(lastWrite)}</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{library?.name ?? ''} · {meta(lastWrite)} · finished {when(lastWrite.finished)}</p>
        </div>
        <span class="cq-chip cq-chip--ok">finished</span>
      </div>
      <div class="cq-bar" aria-hidden="true"><span style="width: 100%;"></span></div>
      {#if lastWrite.kind === 'apply'}
        <div class="cq-actions">
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => lastWrite && openReport(lastWrite)}>Open the report</button>
        </div>
      {/if}
    {:else if now}
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <h2 class="cq-h2">{now.state === 'finished' ? 'Library checked' : 'Checking the library'}</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{library?.name ?? ''} · {now.sub}</p>
        </div>
        <span class="cq-chip {now.chip}">{now.state}</span>
      </div>
      <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
      <p class="cq-hint">A check asks no outside service, so it has no requests to pace.</p>
      <div class="cq-actions">
        {#if now.state === 'finished'}
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('health')}>Open the report</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--primary" onclick={toggle}>{now.state === 'paused' ? 'Resume' : 'Pause'}</button>
        {/if}
      </div>
    {:else if lib.jobsLoaded}
      <h2 class="cq-h2">No job yet</h2>
      <p class="cq-sub" style="margin: 0;">Checks of the library show here while they run.</p>
    {/if}
  </section>

  <div class="cq-grid2">
    <section class="cq-card" aria-label="Up next">
      <SectionLabel count={waiting.length}>Up next</SectionLabel>
      <div class="cq-list">
        {#each waiting as j (j.id)}
          <div class="cq-li">
            <div class="cq-li__main"><span class="cq-li__title">{name(j)}</span><span class="cq-li__meta">{BESIDE.includes(j.kind) ? besideMeta(j) : j.state === 'paused' ? 'Paused' : 'Waits for the current job'}</span></div>
            {#if j.kind === 'sound'}
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => pauseBeside(j.id, j.state === 'paused' ? 'resume' : 'pause')}>{j.state === 'paused' ? 'Resume' : 'Pause'}</button>
            {/if}
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => cancel(j.id)}>Cancel</button>
          </div>
        {:else}
          <p class="cq-hint">Nothing is waiting.</p>
        {/each}
      </div>
    </section>

    <section class="cq-card" aria-label="Earlier jobs">
      <SectionLabel count={earlier.length}>Earlier</SectionLabel>
      <div class="cq-list">
        {#each earlier as j (j.id)}
          <div class="cq-li">
            <div class="cq-li__main">
              <span class="cq-li__title">{name(j)} · {when(j.finished ?? j.created)}</span>
              <span class="cq-li__meta">{meta(j)}</span>
            </div>
            <div class="cq-row" style="gap: 4px; flex-wrap: nowrap;">
              {#if j.kind === 'apply' && undo.jobs[j.id]}
                <button type="button" class="cq-btn cq-btn--ghost" onclick={() => askBack(j)}>Undo</button>
              {/if}
              {#if ['match', 'apply'].includes(j.kind)}
                <button type="button" class="cq-btn cq-btn--quiet" onclick={() => openReport(j)}>Report</button>
              {:else if ['scan', 'report'].includes(j.kind)}
                <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('health')}>Report</button>
              {/if}
            </div>
          </div>
        {:else}
          <p class="cq-hint">Nothing has run yet.</p>
        {/each}
      </div>
    </section>
  </div>

  {#if report && report.kind === 'apply'}
    <section class="cq-card" aria-label="Job report" id="job-report" style="scroll-margin-top: 16px;">
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <span class="gx-label">Job report</span>
          <h2 class="cq-h2">{name(report)} · {when(report.finished ?? report.created)}</h2>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (report = null)}>Close</button>
      </div>
      <div class="cq-grid">
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'applied')}</span><span class="cq-tile__label">{count(report.id, 'applied') === 1 ? 'album' : 'albums'} written</span><span class="cq-hint">Tags, covers and names. The undo record keeps what each file had.</span></div>
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'not applied')}</span><span class="cq-tile__label">not applied</span><span class="cq-hint">Nothing was written to them. They stay in the preview.</span></div>
        <div class="cq-tile"><span class="cq-tile__num">{applied.filter((u) => u.result?.cover).length}</span><span class="cq-tile__label">covers saved</span><span class="cq-hint">Embedded in each file and saved in the album’s folder.</span></div>
      </div>
      {#if count(report.id, 'not applied')}
        <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('preview')}>Open the preview</button></div>
      {/if}
      <SectionLabel count={count(report.id, 'applied')}>Written</SectionLabel>
      <div class="cq-list">
        {#each applied.filter((u) => u.result?.state === 'applied') as u (u.seq)}
          <div class="cq-li">
            <div class="cq-li__main"><span class="cq-li__title">{albumName(u.result?.to || u.subject)}</span><span class="cq-li__meta">{written(u)}</span></div>
            {#if undo.jobs[report.id]}
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => report && askBack(report, u.subject, albumName(u.result?.to || u.subject))}>Undo</button>
            {/if}
          </div>
        {:else}
          <p class="cq-hint">No album was written.</p>
        {/each}
      </div>
      <SectionLabel>Not applied, and why</SectionLabel>
      <div class="cq-list">
        {#each applied.filter((u) => u.result?.state !== 'applied') as u (u.seq)}
          <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">{albumName(u.subject)}</span><span class="cq-li__meta">{u.result?.reason ?? u.error ?? 'The worker stopped.'}</span></div><span class="cq-chip">in the preview</span></div>
        {:else}
          <p class="cq-hint">None: every album was written.</p>
        {/each}
      </div>
      {#if undo.jobs[report.id]}
        <div class="cq-actions">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => report && askBack(report)}>Undo every album</button>
        </div>
      {/if}
    </section>
  {:else if report}
    <section class="cq-card" aria-label="Job report" id="job-report" style="scroll-margin-top: 16px;">
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <span class="gx-label">Job report</span>
          <h2 class="cq-h2">{name(report)} · {when(report.finished)}</h2>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (report = null)}>Close</button>
      </div>
      <div class="cq-grid">
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'sure') + count(report.id, 'picked')}</span><span class="cq-tile__label">ready in the preview</span><span class="cq-hint">Matched with confidence, or chosen by you.</span></div>
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'review')}</span><span class="cq-tile__label">wait for review</span><span class="cq-hint">No candidate was sure enough to apply without asking.</span></div>
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'up to date')}</span><span class="cq-tile__label">already up to date</span><span class="cq-hint">Their tags already match the release.</span></div>
      </div>
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('preview')}>Open the preview</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('review')}>Open the review</button>
      </div>
      <SectionLabel count={skipped.length}>Skipped, and why</SectionLabel>
      <div class="cq-list">
        {#each skipped.slice(0, 50) as u (u.seq)}
          {@const p = match.proposals.find((x) => x.folder === u.subject)}
          <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">{p ? (p.artist ? p.artist + ' · ' : '') + p.title : albumName(u.subject)}</span><span class="cq-li__meta">{u.error ?? 'An outside service didn’t answer'}. Retried in the next match.</span></div></div>
        {:else}
          <p class="cq-hint">{units[report.id] ? 'None: every album got an answer.' : 'Reading the report…'}</p>
        {/each}
        {#if skipped.length > 50}
          <p class="cq-hint">And {skipped.length - 50} more, retried in the next match too.</p>
        {/if}
      </div>
    </section>
  {/if}
</div>

{#if back}
  <ConfirmSheet
    title={`Put back ${backHow}?`}
    lines={[`${back.folder ? 'Its files get' : 'Their files get'} back the tags, covers and names they had before ${backAt(back.job)}.`]}
    note="A file changed since then is left as it is, and the report says which."
    confirm={`Put back ${backHow}`}
    go={async () => { if (back) await undoApply(back.job, back.folder, back.label); }}
    close={() => (back = null)}
  />
{/if}
