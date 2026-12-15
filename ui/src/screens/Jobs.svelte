<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Jobs.dc.html. -->
<script>
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, progress, changeCheck, when } from '../lib/library.svelte.js';
  import { api } from '../lib/api.js';
  import { match, matching } from '../lib/matching.svelte.js';

  // The library's checks (Phase 4) and matches (Phase 5). Time left per service comes
  // with Phase 8, so the services' table isn't shown yet.
  /** @type {import('../lib/library.svelte.js').Job | null} */
  let report = $state(null);
  const running = $derived(matching());
  const now = $derived(progress());
  const library = $derived(lib.libraries[0] ?? null);
  const NAMES = /** @type {Record<string, string>} */ ({ scan: 'Check', report: 'Health report', match: 'Match', pick: 'Look-up' });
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
          <h2 class="cq-h2">Matching new music</h2>
          <p class="cq-sub" style="margin: 2px 0 0;">{library?.name ?? ''} · {running.units.done} of {running.units.total} albums · nothing is written</p>
        </div>
        <span class="cq-chip {running.state === 'paused' ? '' : 'cq-chip--ok'}">{running.state}</span>
      </div>
      <div class="cq-bar {running.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {running.units.total ? Math.round((100 * running.units.done) / running.units.total) : 0}%;"></span></div>
      <div class="cq-actions">
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => changeMatch(running.state === 'paused' ? 'resume' : 'pause')}>{running.state === 'paused' ? 'Resume' : 'Pause'}</button>
      </div>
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
    {:else}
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
              <span class="cq-li__meta">{j.state === 'cancelled' ? 'Cancelled' : j.kind === 'scan' ? `${j.units.done} ${j.units.done === 1 ? 'album' : 'albums'} read · nothing changed` : j.kind === 'match' ? `${j.units.done} ${j.units.done === 1 ? 'album' : 'albums'} matched · nothing written` : 'Report written'}{j.units.failed ? ` · ${j.units.failed} failed` : ''}</span>
            </div>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (j.kind === 'match' ? (report = j) : go('health'))}>Report</button>
          </div>
        {:else}
          <p class="cq-hint">Nothing has run yet.</p>
        {/each}
      </div>
    </section>
  </div>

  {#if report}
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
