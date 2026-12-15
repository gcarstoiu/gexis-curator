<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Jobs.dc.html. -->
<script>
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, progress, changeCheck, when } from '../lib/library.svelte.js';
  import { api } from '../lib/api.js';
  import { match, matching } from '../lib/matching.svelte.js';
  import { undo, loadUndo, undoJob, jobUnits, writingJob, albumName } from '../lib/applying.svelte.js';

  // The library's checks (Phase 4), matches (Phase 5), and applying and undo (Phase 6, as
  // drawn on the canvas, version 53). Time left per service comes with Phase 8, so the
  // services' table isn't shown yet.
  /** @type {import('../lib/library.svelte.js').Job | null} */
  let report = $state(null);
  /** @type {Record<number, import('../lib/applying.svelte.js').Unit[]>} */
  let units = $state({});
  const running = $derived(matching() ?? writingJob());
  const TITLES = /** @type {Record<string, string>} */ ({ match: 'Matching new music', apply: 'Applying the preview', undo: 'Putting albums back' });
  const DOING = /** @type {Record<string, string>} */ ({ match: 'nothing is written', apply: 'each file written to a copy, checked and swapped in', undo: 'each file checked, then put back as it was' });
  const now = $derived(progress());
  const library = $derived(lib.libraries[0] ?? null);
  const NAMES = /** @type {Record<string, string>} */ ({ scan: 'Check', report: 'Health report', match: 'Match', pick: 'Look-up', apply: 'Apply', undo: 'Undo' });
  const name = (/** @type {import('../lib/library.svelte.js').Job} */ j) =>
    `${NAMES[j.kind] ?? j.kind} · ${library && String(library.id) === j.library ? library.name : 'library ' + j.library}`;
  // A check's report job is part of the check, and a look-up part of the review: they show
  // on their own only if they failed.
  const own = $derived(lib.jobs.filter((j) => !['report', 'pick'].includes(j.kind) || j.units.failed > 0));
  const left = $derived(match.proposals.filter((p) => p.state === 'failed'));

  /** @param {'pause' | 'resume'} action */
  async function changeMatch(action) {
    if (!running) return;
    await api(`/api/jobs/${running.id}/${action}`, {});
    say(action === 'pause' ? 'Paused · the current album finishes first' : 'Resumed from the next album');
  }
  const waiting = $derived(own.filter((j) => j.state === 'queued' || j.state === 'paused').reverse());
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
    if (j.kind === 'undo') {
      const part = count(j.id, 'partly undone');
      return `${plural(count(j.id, 'undone'))} put back${part ? ` · ${part} in part` : ''}${failed}`;
    }
    return 'Report written';
  }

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
      <p class="cq-sub">One job at a time. Each outside service keeps its own limit, shared by every library.</p>
    </div>
  </div>

  <section class="cq-card" aria-label="Current job">
    {#if running}
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <h2 class="cq-h2">{TITLES[running.kind]}</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{library?.name ?? ''} · {running.units.done} of {running.units.total} albums · {DOING[running.kind]}</p>
        </div>
        <span class="cq-chip {running.state === 'paused' ? '' : 'cq-chip--ok'}">{running.state}</span>
      </div>
      <div class="cq-bar {running.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {running.units.total ? Math.round((100 * running.units.done) / running.units.total) : 0}%;"></span></div>
      <div class="cq-actions">
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => changeMatch(running.state === 'paused' ? 'resume' : 'pause')}>{running.state === 'paused' ? 'Resume' : 'Pause'}</button>
      </div>
    {:else if lastWrite}
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <h2 class="cq-h2">{TITLES[lastWrite.kind]}</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{library?.name ?? ''} · {meta(lastWrite)} · finished {when(lastWrite.finished)}</p>
        </div>
        <span class="cq-chip cq-chip--ok">finished</span>
      </div>
      <div class="cq-bar" aria-hidden="true"><span style="width: 100%;"></span></div>
      {#if lastWrite.kind === 'apply'}
        <div class="cq-actions">
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (report = lastWrite)}>Open the report</button>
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
            <div class="cq-li__main"><span class="cq-li__title">{name(j)}</span><span class="cq-li__meta">{j.state === 'paused' ? 'Paused' : 'Waits for the current job'}</span></div>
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
                <button type="button" class="cq-btn cq-btn--ghost" onclick={() => undoApply(j)}>Undo</button>
              {/if}
              {#if j.kind !== 'undo'}
                <button type="button" class="cq-btn {j.kind === 'scan' ? 'cq-btn--ghost' : 'cq-btn--quiet'}" onclick={() => (['match', 'apply'].includes(j.kind) ? (report = j) : go('health'))}>Report</button>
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
    <section class="cq-card" aria-label="Job report">
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <span class="gx-label">Job report</span>
          <h2 class="cq-h2">{name(report)} · {when(report.finished ?? report.created)}</h2>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (report = null)}>Close</button>
      </div>
      <div class="cq-grid">
        <div class="cq-tile"><span class="cq-tile__num">{count(report.id, 'applied')}</span><span class="cq-tile__label">{count(report.id, 'applied') === 1 ? 'album' : 'albums'} written</span><span class="cq-hint">Tags, covers and names. The undo record keeps what each file had.</span></div>
        <button type="button" class="cq-tile" onclick={() => go('preview')}><span class="cq-tile__num">{count(report.id, 'not applied')}</span><span class="cq-tile__label">not applied</span><span class="cq-hint">Nothing was written to them. They stay in the preview.</span></button>
        <div class="cq-tile"><span class="cq-tile__num">{applied.filter((u) => u.result?.cover).length}</span><span class="cq-tile__label">covers saved</span><span class="cq-hint">Embedded in each file and saved in the album’s folder.</span></div>
      </div>
      <SectionLabel count={count(report.id, 'applied')}>Written</SectionLabel>
      <div class="cq-list">
        {#each applied.filter((u) => u.result?.state === 'applied') as u (u.seq)}
          <div class="cq-li">
            <div class="cq-li__main"><span class="cq-li__title">{albumName(u.result?.to || u.subject)}</span><span class="cq-li__meta">{written(u)}</span></div>
            {#if undo.jobs[report.id]}
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => report && undoApply(report, u.subject, albumName(u.result?.to || u.subject))}>Undo</button>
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
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => report && undoApply(report)}>Undo every album</button>
        </div>
      {/if}
    </section>
  {:else if report}
    <section class="cq-card" aria-label="Job report">
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <span class="gx-label">Job report</span>
          <h2 class="cq-h2">{name(report)} · {when(report.finished)}</h2>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (report = null)}>Close</button>
      </div>
      <div class="cq-grid">
        <button type="button" class="cq-tile" onclick={() => go('preview')}><span class="cq-tile__num">{(match.counts.sure ?? 0) + (match.counts.picked ?? 0)}</span><span class="cq-tile__label">ready in the preview</span><span class="cq-hint">Matched with confidence, or chosen by you.</span></button>
        <button type="button" class="cq-tile" onclick={() => go('review')}><span class="cq-tile__num">{match.counts.review ?? 0}</span><span class="cq-tile__label">wait for review</span><span class="cq-hint">No candidate was sure enough to apply without asking.</span></button>
        <div class="cq-tile"><span class="cq-tile__num">{match.counts['up to date'] ?? 0}</span><span class="cq-tile__label">already up to date</span><span class="cq-hint">Their tags already match the release.</span></div>
      </div>
      <SectionLabel>Skipped, and why</SectionLabel>
      <div class="cq-list">
        {#each left as p (p.id)}
          <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">{p.artist ? p.artist + ' · ' : ''}{p.title}</span><span class="cq-li__meta">{p.error ?? 'An outside service didn’t answer'}. Retried in the next match.</span></div></div>
        {:else}
          <p class="cq-hint">None: every album got an answer.</p>
        {/each}
      </div>
    </section>
  {/if}
</div>
