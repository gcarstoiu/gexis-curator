<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Jobs page as one timeline (rc.10 findings, option A on the canvas page "rc.10
     findings", version 147): what runs now, what waits, then what finished today, yesterday
     and earlier, newest first. A job opens its report right under it. The reports are the
     ones this page had: an apply's (Phase 6), a match's (Phase 8, M11), and for the other
     jobs what their units came to. -->
<script>
  import { tick, untrack } from 'svelte';
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { lib, current } from '../lib/library.svelte.js';
  import { match } from '../lib/matching.svelte.js';
  import { undo, loadUndo, undoJob, jobUnits, albumName } from '../lib/applying.svelte.js';
  import { jobsView, jobLists, jobName, liveLine, nowLine, outcome, troubled, canCancel, act, day, stamp, pct, watchLine } from '../lib/jobs.svelte.js';
  import { change } from './home/home.js';

  /** @typedef {import('../lib/library.svelte.js').Job} Job */
  /** @typedef {import('../lib/applying.svelte.js').Unit} Unit */

  const lists = $derived(jobLists());
  // Finished jobs shown, 20 at a time.
  let shownDone = $state(20);
  const groups = $derived.by(() => {
    const done = lists.done.slice(0, shownDone);
    return [
      { id: 'now', label: 'Now', items: lists.live },
      { id: 'next', label: 'Up next', items: lists.waiting },
      { id: 'today', label: 'Today', items: done.filter((j) => day(j) === 'today') },
      { id: 'yesterday', label: 'Yesterday', items: done.filter((j) => day(j) === 'yesterday') },
      { id: 'earlier', label: 'Earlier', items: done.filter((j) => day(j) === 'earlier') },
    ].filter((g) => g.items.length);
  });
  const watching = $derived(watchLine());

  // One report open at a time.
  let open = $state(/** @type {number | null} */ (null));
  /** @param {number} id */
  const toggle = (id) => (open = open === id ? null : id);
  // The drop-down's Report opens the page at that job's report.
  $effect(() => {
    const focus = jobsView.focus;
    if (focus === null) return;
    untrack(async () => {
      jobsView.focus = null;
      const at = lists.done.findIndex((j) => j.id === focus);
      if (at >= shownDone) shownDone = at + 1;
      open = focus;
      await tick();
      document.getElementById(`job-${focus}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });

  // What each unit of the open job returned: its report's lists.
  /** @type {Record<number, Unit[]>} */
  let units = $state({});
  const opened = $derived(open === null ? null : (lib.jobs.find((j) => j.id === open) ?? null));
  $effect(() => {
    const j = opened;
    if (!j || units[j.id]) return;
    if (['apply', 'undo', 'match'].includes(j.kind) || j.units.failed > 0) {
      const id = j.id;
      jobUnits(id).then((found) => (units = { ...units, [id]: found }));
    }
  });
  $effect(() => {
    if (lists.done.some((j) => j.kind === 'apply')) untrack(loadUndo);
  });

  const plural = (/** @type {number} */ x) => `${x.toLocaleString('en-GB')} ${x === 1 ? 'album' : 'albums'}`;
  /** @param {number} id @param {string} state */
  const count = (id, state) => (units[id] ?? []).filter((u) => u.result?.state === state).length;
  /** @param {number} id */
  const failedUnits = (id) => (units[id] ?? []).filter((u) => u.state === 'failed');

  /** @param {Unit} u */
  function written(u) {
    const r = u.result ?? {};
    const files = `${r.written || r.renamed || 0} ${(r.written || r.renamed) === 1 ? 'file' : 'files'}`;
    const where = r.to && r.to !== r.from ? `now in /${r.to}/` : 'tags only';
    const cover = r.cover ? 'cover saved' : r.cover_note ? r.cover_note.replace(/\.$/, '') : '';
    return [files, where, cover].filter(Boolean).join(' · ');
  }

  /**
   * A job's report, from what its units came to: a lead, its figures, and the jobs that
   * wrote nothing or more say so first.
   * @param {Job} j
   * @returns {{ lead: string, tiles: { num: number, label: string, hint?: string, warn?: boolean }[] }}
   */
  function summary(j) {
    const o = j.outcomes ?? {};
    const sofar = j.state === 'running' || j.state === 'paused' ? 'So far. ' : '';
    const failed = j.units.failed ? [{ num: j.units.failed, label: 'failed', hint: 'listed below, with why', warn: true }] : [];
    if (j.kind === 'scan') return { lead: `${sofar}Every file read; nothing written.`, tiles: [{ num: j.units.done, label: j.units.done === 1 ? 'album read' : 'albums read' }, ...failed] };
    if (j.kind === 'sound' || j.kind === 'lyrics') {
      const what = j.kind === 'sound' ? 'Tempo, key and moods' : 'Lyrics';
      return {
        lead: `${sofar}${what} wait in the preview, and are written to the files when it is applied.`,
        tiles: [
          { num: o.proposed ?? 0, label: 'waiting in the preview', hint: j.kind === 'sound' ? 'albums with tempo, key or moods to add' : 'albums with lyrics to add' },
          { num: o.nothing ?? 0, label: 'with nothing to add' },
          ...(o.waiting ? [{ num: o.waiting, label: 'busy', hint: 'changed or in use: taken up by the next run' }] : []),
          ...failed,
        ],
      };
    }
    if (j.kind === 'undo') {
      return {
        lead: 'Albums put back as they were before they were applied.',
        tiles: [{ num: o.undone ?? 0, label: 'put back' }, ...(o['partly undone'] ? [{ num: o['partly undone'], label: 'put back in part', hint: 'a file changed since was left as it is', warn: true }] : []), ...failed],
      };
    }
    if (j.kind === 'artists') return { lead: `${sofar}${change(j)?.meta ?? ''}`, tiles: [{ num: o.found ?? 0, label: 'with a picture or biography' }, { num: o.nothing ?? 0, label: 'with nothing found' }, ...failed] };
    if (j.kind === 'artist-files') return { lead: change(j)?.title ?? '', tiles: [{ num: (o.written ?? 0) + (o.removed ?? 0), label: j.params?.action === 'remove' ? 'artists put back' : 'artists written' }, ...(o.refused ? [{ num: o.refused, label: 'refused', warn: true }] : []), ...failed] };
    if (j.kind === 'edit') return { lead: `${sofar}${change(j)?.meta ?? ''}`, tiles: [{ num: o.edited ?? 0, label: 'waiting in the preview' }, ...failed] };
    if (j.kind === 'models') return { lead: j.units.failed ? 'Some files couldn’t be downloaded.' : 'The mood and style models are downloaded.', tiles: failed };
    return { lead: outcome(j), tiles: failed };
  }

  /** The latest check's report, which only the latest check can open. @param {Job} j */
  const latestScan = (j) => j.kind === 'scan' && j.library === String(current()?.id) && lib.jobs.find((x) => x.kind === 'scan' && x.library === j.library)?.id === j.id;
  const found = $derived((lib.report?.sections ?? []).filter((s) => s.findings.length).map((s) => ({ title: s.title, n: new Set(s.findings.map((f) => f.album)).size })));

  // Putting back asks first, saying what changes (George, 16 December 2026).
  /** @typedef {{ job: Job, folder?: string, label?: string }} Back */
  let back = $state(/** @type {Back | null} */ (null));
  /** @param {Job} job @param {string} [folder] @param {string} [label] */
  const askBack = (job, folder, label) => (back = { job, folder, label });
  const backAt = (/** @type {Job} */ j) => new Date(j.started ?? j.created).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  const backHow = $derived(back ? (back.folder ? (back.label ?? albumName(back.folder)) : plural(undo.jobs[back.job.id]?.albums ?? count(back.job.id, 'applied'))) : '');

  /** @param {Job} j @param {string} [folder] @param {string} [label] */
  async function undoApply(j, folder, label) {
    const at = backAt(j);
    const status = await undoJob(j.id, folder);
    if (status !== 202) {
      say(folder ? 'Already put back' : 'Nothing left to put back');
      return;
    }
    const what = folder ? `${label ?? albumName(folder)} goes back to its tags, cover and names` : `${plural(undo.jobs[j.id]?.albums ?? count(j.id, 'applied'))} go back to their tags, covers and names`;
    say(`Undo queued · ${what} from before ${at}`);
  }

  /** A length of time as the job's services say it. @param {number} seconds */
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
  /** Each outside service a running match or apply asks, with its pace (Phase 8). @param {Job} j */
  const services = (j) =>
    (j.services ?? []).map((s) => ({
      name: s.name,
      done: s.done,
      left: s.left ?? '–',
      pace: j.state === 'paused' ? 'paused' : s.busy ? (s.every >= 1 ? `busy · retry every ${Math.round(s.every)} s` : 'busy') : pace(s.every),
      paceCls: j.state !== 'paused' && s.busy ? 'cq-warn' : '',
      time: j.state === 'paused' ? '–' : s.left === 0 ? 'done' : s.busy ? 'unknown' : s.seconds_left == null ? '–' : span(s.seconds_left),
    }));
  /** @param {Job} j */
  const slowed = (j) => (j.state === 'paused' ? [] : (j.services ?? []).filter((s) => s.busy).map((s) => s.name));
  /** @param {Job} j */
  const dot = (j) => (j.state === 'running' ? 'is-run' : j.state === 'queued' || j.state === 'paused' ? 'is-wait' : troubled(j) ? 'is-warn' : 'is-ok');
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <span class="gx-label">Jobs</span>
      <h1 class="cq-h1">What runs and what it did</h1>
      <p class="cq-hint" style="margin: 4px 0 0;">Newest first. A job opens its report under it. A library’s jobs run one after another; the sound analysis and lyrics run beside them.</p>
    </div>
    {#if watching}
      <p class="jb-watch"><span class="jb-dot is-run"></span><span>Watching <span class="cq-path">{watching.folder}</span> {watching.every}</span></p>
    {/if}
  </div>

  {#if lib.jobsLoaded && !groups.length}
    <section class="cq-card">
      <h2 class="cq-h2">No job yet</h2>
      <p class="cq-hint" style="margin: 0;">Checks, matches and look-ups show here while they run, then with their reports.</p>
    </section>
  {/if}

  <section class="jb-tl" aria-label="Jobs">
    {#each groups as g (g.id)}
      <div class="jb-group">
        <p class="jb-label">{g.label} <span class="cq-count cq-count--quiet">{g.items.length}</span></p>
        <div class="cq-card jb-gcard">
          {#each g.items as j (j.id)}
            {@const live = j.state === 'running' || j.state === 'paused'}
            {@const isOpen = open === j.id}
            <div class="jb-item {isOpen ? 'is-open' : ''}" id="job-{j.id}">
              <button type="button" class="jb-row" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(j.id)}>
                <span class="jb-dot {dot(j)}"></span>
                <span class="jb-row__main"><span class="jb-row__title">{jobName(j)}</span><span class="jb-row__meta">{live || j.state === 'queued' ? liveLine(j) : outcome(j)}</span></span>
                <span class="jb-row__time">{stamp(j)}</span>
                <span class="jb-chev" aria-hidden="true"></span>
              </button>

              {#if live}
                <div class="jb-live">
                  <div class="cq-bar {j.state === 'paused' ? 'cq-bar--idle' : slowed(j).length ? 'cq-bar--warn' : ''}" aria-hidden="true"><span style="width: {pct(j)}%;"></span></div>
                  {#if j.state === 'running' && nowLine(j)}<span class="jb-live__now">{nowLine(j)}</span>{/if}
                  {#if slowed(j).length}
                    <div class="cq-banner" style="margin: 0;">
                      <span class="cq-dot" aria-hidden="true"></span>
                      <span>{slowed(j).join(' and ')} {slowed(j).length > 1 ? 'are' : 'is'} refusing requests as busy. The job sends nothing faster, waits, and tries again every 30 seconds at most. Albums it can’t finish are retried in the next pass, never marked as unmatched.</span>
                    </div>
                  {/if}
                  {#if isOpen && services(j).length}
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
                          {#each services(j) as s (s.name)}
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
                  <div class="cq-row jb-acts">
                    <button type="button" class="cq-btn cq-btn--quiet jb-small" onclick={() => act(j, j.state === 'paused' ? 'resume' : 'pause')}>{j.state === 'paused' ? 'Resume' : 'Pause'}</button>
                    {#if canCancel(j)}<button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => act(j, 'cancel')}>Cancel</button>{/if}
                  </div>
                </div>
              {:else if j.state === 'queued'}
                <div class="jb-live">
                  <div class="cq-row jb-acts">
                    {#if j.kind === 'sound'}<button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => act(j, 'pause')}>Pause</button>{/if}
                    <button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => act(j, 'cancel')}>Cancel</button>
                  </div>
                </div>
              {/if}

              {#if isOpen}
                <div class="jb-report">
                  {#if j.kind === 'apply'}
                    {@const not = count(j.id, 'not applied') + failedUnits(j.id).length}
                    <p class="jb-lead">The preview written to the files: tags, covers and names. The undo record keeps what each file had.</p>
                    <div class="jb-tiles">
                      <div class="cq-tile jb-tile"><span class="cq-tile__num">{count(j.id, 'applied')}</span><span class="cq-tile__label">{count(j.id, 'applied') === 1 ? 'album' : 'albums'} written</span><span class="cq-hint">tags, covers and names</span></div>
                      <div class="cq-tile jb-tile {not ? 'is-warn' : ''}"><span class="cq-tile__num">{not}</span><span class="cq-tile__label">not applied</span><span class="cq-hint">nothing written to them; they stay in the preview</span></div>
                      <div class="cq-tile jb-tile"><span class="cq-tile__num">{(units[j.id] ?? []).filter((u) => u.result?.cover).length}</span><span class="cq-tile__label">covers saved</span></div>
                    </div>
                    {#if not}
                      <div class="jb-lines">
                        <p class="jb-label">Not applied, and why</p>
                        {#each (units[j.id] ?? []).filter((u) => u.result?.state !== 'applied') as u (u.seq)}
                          <div class="jb-line"><strong>{albumName(u.subject)}</strong><span>{u.result?.reason ?? u.error ?? 'The worker stopped.'}</span></div>
                        {/each}
                      </div>
                    {/if}
                    <div class="jb-lines">
                      <p class="jb-label">Written</p>
                      {#each (units[j.id] ?? []).filter((u) => u.result?.state === 'applied') as u (u.seq)}
                        <div class="jb-line">
                          <strong>{albumName(u.result?.to || u.subject)}</strong>
                          <span>{written(u)}</span>
                          {#if undo.jobs[j.id]}<button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => askBack(j, u.subject, albumName(u.result?.to || u.subject))}>Undo</button>{/if}
                        </div>
                      {:else}
                        <p class="cq-hint" style="margin: 0;">{units[j.id] ? 'No album was written.' : 'Reading the report…'}</p>
                      {/each}
                    </div>
                    <div class="cq-row jb-acts">
                      {#if undo.jobs[j.id]}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => askBack(j)}>Undo</button>{/if}
                      {#if not}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('preview')}>Open the preview</button>{/if}
                    </div>
                    {#if undo.jobs[j.id]}{@const n = undo.jobs[j.id]?.albums ?? count(j.id, 'applied')}<p class="cq-hint" style="margin: 0;">Undo puts {n === 1 ? 'the album’s files' : `the ${plural(n)}’ files`} back as they were before this job: tags, covers and names. It asks first.</p>{/if}
                  {:else if j.kind === 'match'}
                    {@const skipped = failedUnits(j.id)}
                    <p class="jb-lead">New albums matched on MusicBrainz. Nothing is written until the preview is applied.</p>
                    <div class="jb-tiles">
                      <div class="cq-tile jb-tile"><span class="cq-tile__num">{count(j.id, 'sure') + count(j.id, 'picked')}</span><span class="cq-tile__label">ready in the preview</span><span class="cq-hint">matched with confidence, or chosen by you</span></div>
                      <div class="cq-tile jb-tile"><span class="cq-tile__num">{count(j.id, 'review')}</span><span class="cq-tile__label">wait in Review</span><span class="cq-hint">no candidate sure enough</span></div>
                      <div class="cq-tile jb-tile"><span class="cq-tile__num">{count(j.id, 'up to date')}</span><span class="cq-tile__label">already up to date</span></div>
                      {#if skipped.length}<div class="cq-tile jb-tile is-warn"><span class="cq-tile__num">{skipped.length}</span><span class="cq-tile__label">no answer</span><span class="cq-hint">tried again in the next match</span></div>{/if}
                    </div>
                    {#if skipped.length}
                      <div class="jb-lines">
                        <p class="jb-label">No answer, and why</p>
                        {#each skipped.slice(0, 50) as u (u.seq)}
                          {@const p = match.proposals.find((x) => x.folder === u.subject)}
                          <div class="jb-line"><strong>{p ? (p.artist ? p.artist + ' · ' : '') + p.title : albumName(u.subject)}</strong><span>{u.error ?? 'An outside service didn’t answer'}. Tried again in the next match.</span></div>
                        {/each}
                        {#if skipped.length > 50}<p class="cq-hint" style="margin: 0;">And {skipped.length - 50} more, tried again in the next match too.</p>{/if}
                      </div>
                    {/if}
                    <div class="cq-row jb-acts">
                      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('preview')}>Open the preview</button>
                      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('review')}>Open Review</button>
                    </div>
                  {:else}
                    {@const r = summary(j)}
                    {@const fails = failedUnits(j.id)}
                    <p class="jb-lead">{r.lead}</p>
                    {#if r.tiles.length}
                      <div class="jb-tiles">
                        {#each r.tiles as t (t.label)}
                          <div class="cq-tile jb-tile {t.warn ? 'is-warn' : ''}"><span class="cq-tile__num">{t.num.toLocaleString('en-GB')}</span><span class="cq-tile__label">{t.label}</span>{#if t.hint}<span class="cq-hint">{t.hint}</span>{/if}</div>
                        {/each}
                      </div>
                    {/if}
                    {#if latestScan(j) && found.length}
                      <div class="jb-lines">
                        <p class="jb-label">The health report found</p>
                        {#each found as s (s.title)}
                          <div class="jb-line"><strong>{s.title}</strong><span>{s.n}</span></div>
                        {/each}
                      </div>
                    {/if}
                    {#if fails.length}
                      <div class="jb-lines">
                        <p class="jb-label">Failed, and why</p>
                        {#each fails.slice(0, 50) as u (u.seq)}
                          <div class="jb-line"><strong>{j.kind === 'artists' || j.kind === 'artist-files' || j.kind === 'models' ? u.subject : albumName(u.subject)}</strong><span>{u.error ?? 'The worker stopped.'}</span></div>
                        {/each}
                        {#if fails.length > 50}<p class="cq-hint" style="margin: 0;">And {fails.length - 50} more.</p>{/if}
                      </div>
                    {/if}
                    <div class="cq-row jb-acts">
                      {#if latestScan(j) && j.state === 'finished'}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('health')}>Open the health report</button>{/if}
                      {#if ['sound', 'lyrics', 'artists', 'edit'].includes(j.kind) && (j.outcomes?.proposed || j.outcomes?.found || j.outcomes?.edited)}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('preview')}>Open the preview</button>{/if}
                    </div>
                  {/if}
                </div>
              {/if}
            </div>
          {/each}
        </div>
      </div>
    {/each}
    {#if lists.done.length > shownDone}
      <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start;" onclick={() => (shownDone += 20)}>Show {Math.min(20, lists.done.length - shownDone)} more</button>
    {/if}
  </section>
</div>

{#if back}
  <ConfirmSheet
    title={`Put back ${backHow}?`}
    lines={[`${back.folder ? 'Its files get' : 'Their files get'} back the tags, covers and names they had before ${backAt(back.job)}.`]}
    note="A file changed since then is left as it is, and the report says which."
    confirm={`Put back ${backHow}`}
    go={async () => {
      if (back) await undoApply(back.job, back.folder, back.label);
    }}
    close={() => (back = null)}
  />
{/if}

<style>
  .jb-watch { display: flex; gap: 10px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--fill); font-size: 14px; color: var(--ink-body); min-width: 0; overflow-wrap: anywhere; }
  .jb-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--ink-quiet); }
  .jb-dot.is-ok { background: var(--accent-lms); }
  .jb-dot.is-warn { background: var(--accent-warn); }
  .jb-dot.is-run { background: var(--accent-lms); box-shadow: 0 0 0 4px rgba(126, 214, 188, 0.18); }
  .jb-dot.is-wait { background: transparent; box-shadow: inset 0 0 0 2px var(--ink-quiet); }
  .jb-label { margin: 0; display: flex; align-items: center; gap: 10px; font: 600 12px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
  .jb-tl { display: flex; flex-direction: column; gap: 22px; }
  .jb-group { display: flex; flex-direction: column; gap: 10px; }
  .jb-gcard { padding: 4px 20px; gap: 0; }
  .jb-item { border-bottom: 1px solid var(--line); scroll-margin-top: 72px; }
  .jb-item:last-child { border-bottom: 0; }
  .jb-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto auto; gap: 2px 14px; align-items: center; width: 100%; min-height: 60px; padding: 10px 0; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .jb-row__main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .jb-row__title { font-weight: 700; overflow-wrap: anywhere; }
  .jb-row__meta { font-size: 14px; color: var(--ink-muted); overflow-wrap: anywhere; }
  .jb-row__time { font: 600 13px var(--font-mono); color: var(--ink-quiet); white-space: nowrap; }
  .jb-chev { width: 8px; height: 8px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); margin: 0 6px 4px; }
  .jb-item.is-open .jb-chev { transform: rotate(225deg); margin-bottom: -4px; }
  .jb-live { display: flex; flex-direction: column; gap: 8px; padding: 0 0 14px 24px; min-width: 0; }
  .jb-live__now { font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .jb-acts { gap: 8px; }
  .jb-small { min-height: 36px; padding: 0 12px; font-size: 14px; }
  .jb-report { display: flex; flex-direction: column; gap: 14px; padding: 4px 0 18px 24px; min-width: 0; }
  .jb-lead { margin: 0; font-size: 15px; color: var(--ink-body); }
  .jb-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .jb-tile { padding: 12px 14px; gap: 2px; }
  .jb-tile .cq-tile__num { font-size: 22px; }
  .jb-tile .cq-tile__label { font-size: 14px; }
  .jb-tile .cq-hint { font-size: 13px; }
  .jb-tile.is-warn .cq-tile__num { color: var(--accent-warn); }
  .jb-lines { display: flex; flex-direction: column; gap: 6px; }
  .jb-line { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; justify-content: space-between; padding: 8px 12px; border-radius: 10px; background: var(--fill); font-size: 14px; }
  .jb-line strong { min-width: 0; overflow-wrap: anywhere; }
  .jb-line span { color: var(--ink-quiet); overflow-wrap: anywhere; }
  @media (max-width: 760px) {
    .jb-gcard { padding: 4px 16px; }
    .jb-live, .jb-report { padding-left: 0; }
    .jb-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .jb-row { grid-template-columns: auto minmax(0, 1fr) auto; }
    .jb-row__main { grid-column: 2; grid-row: 1; }
    .jb-row__time { grid-column: 2; grid-row: 2; }
    .jb-chev { grid-column: 3; grid-row: 1; }
  }
</style>
