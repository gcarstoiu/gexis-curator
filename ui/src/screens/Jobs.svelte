<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Jobs.dc.html. -->
<script>
  // The design's matching job report opens only for a matching job; none exists before Phase 5.
  let report = $state(false);
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, progress, changeCheck, when } from '../lib/library.svelte.js';
  import { api } from '../lib/api.js';

  // The library's checks (Phase 4). Matching's job report, with its services, is the
  // design's and comes with matching jobs (Phase 5).
  const now = $derived(progress());
  const library = $derived(lib.libraries[0] ?? null);
  const NAMES = /** @type {Record<string, string>} */ ({ scan: 'Check', report: 'Health report' });
  const name = (/** @type {import('../lib/library.svelte.js').Job} */ j) =>
    `${NAMES[j.kind] ?? j.kind} · ${library && String(library.id) === j.library ? library.name : 'library ' + j.library}`;
  // A check's report job is part of the check: it shows on its own only if it failed.
  const own = $derived(lib.jobs.filter((j) => j.kind !== 'report' || j.units.failed > 0));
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
    {#if now}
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
              <span class="cq-li__meta">{j.state === 'cancelled' ? 'Cancelled' : j.kind === 'scan' ? `${j.units.done} ${j.units.done === 1 ? 'album' : 'albums'} read · nothing changed` : 'Report written'}{j.units.failed ? ` · ${j.units.failed} failed` : ''}</span>
            </div>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('health')}>Report</button>
          </div>
        {:else}
          <p class="cq-hint">Nothing has run yet.</p>
        {/each}
      </div>
    </section>
  </div>

  {#if report}
    <section class="cq-card" aria-label="Job report" data-unwired="ph-matching">
      <div class="cq-row" style="justify-content: space-between;">
        <div>
          <span class="gx-label">Job report</span>
          <h2 class="cq-h2">Match · Music · 14 December, 21:58</h2>
        </div>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (report = false)}>Close</button>
      </div>
      <div class="cq-grid">
        <button type="button" class="cq-tile" data-unwired="ph-matching" onclick={() => go('preview')}><span class="cq-tile__num">54</span><span class="cq-tile__label">ready in the preview</span><span class="cq-hint">Matched with confidence. Nothing written yet.</span></button>
        <button type="button" class="cq-tile" data-unwired="ph-matching" onclick={() => go('review')}><span class="cq-tile__num">6</span><span class="cq-tile__label">wait for review</span><span class="cq-hint">No candidate sure enough.</span></button>
        <div class="cq-tile" data-unwired="ph-matching"><span class="cq-tile__num">16</span><span class="cq-tile__label">already up to date</span><span class="cq-hint">Their tags already match the release.</span></div>
      </div>
      <SectionLabel>Skipped, and why</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Tom Fahy · 5 Minutes to Midnight</span><span class="cq-li__meta">MusicBrainz refused all 280 requests as busy. Retried in the next pass.</span></div><span class="cq-chip cq-chip--warn">retry pending</span></div>
      </div>
      <SectionLabel>Requests</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">MusicBrainz</span><span class="cq-li__meta">532 answered · 2271 refused as busy · at least 2 s apart</span></div></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">AcoustID</span><span class="cq-li__meta">772 answered · 1 per file · with your user key</span></div></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Cover Art Archive</span><span class="cq-li__meta">76 answered · 31 covers found</span></div></div>
      </div>
    </section>
  {/if}
</div>
