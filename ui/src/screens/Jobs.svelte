<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Jobs.dc.html. -->
<script>
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { job } from '../lib/mock.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { JOBS } from './jobs/mock.js';

  // As in the design, the report starts open when the job is done.
  let report = $state(job.state === 'done');
  const j = $derived(JOBS[job.state]);

  function toggle() {
    const paused = job.state === 'paused';
    job.state = paused ? 'running' : 'paused';
    say(paused ? 'Resumed from album 47' : 'Paused · the current album finishes first');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Jobs</h1>
      <p class="cq-sub">One job at a time. Each outside service keeps its own limit, shared by every library.</p>
    </div>
  </div>

  <section class="cq-card" aria-label="Current job" data-unwired="ph-health-report">
    <div class="cq-row" style="justify-content: space-between;">
      <div>
        <h2 class="cq-h2">Matching new music</h2>
        <p class="cq-sub" style="margin: 2px 0 0;">{j.sub}</p>
      </div>
      <span class="cq-chip {j.chip}">{j.state}</span>
    </div>
    <div class="cq-bar {j.bar}" aria-hidden="true"><span style="width: {j.pct};"></span></div>
    {#if job.state === 'busy'}
      <div class="cq-banner" style="margin: 0;">
        <span class="cq-dot" aria-hidden="true"></span>
        <span>MusicBrainz is refusing requests as busy. The job sends nothing faster, waits, and tries again every 30 seconds. Albums it can’t finish are retried in the next pass, never marked as unmatched.</span>
      </div>
    {/if}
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
          {#each j.svc as s (s.name)}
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
    <div class="cq-actions">
      {#if job.state === 'done'}
        <button
          type="button"
          class="cq-btn cq-btn--quiet"
          onclick={() => {
            job.state = 'running';
            say('Matching started');
          }}>Match new music again</button
        >
      {:else}
        <button type="button" class="cq-btn cq-btn--primary" onclick={toggle}>{job.state === 'paused' ? 'Resume' : 'Pause'}</button>
        <button
          type="button"
          class="cq-btn cq-btn--ghost"
          onclick={() => {
            job.state = 'paused';
            say('Stops after the current album · the rest stays queued');
          }}>Stop after this album</button
        >
      {/if}
    </div>
  </section>

  <div class="cq-grid2">
    <section class="cq-card" aria-label="Up next" data-unwired="ph-health-report">
      <SectionLabel count={2}>Up next</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Health check · Music</span><span class="cq-li__meta">Reads every file, changes nothing · queued from Home</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => say('Removed from the queue')}>Remove</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">First check · Incoming</span><span class="cq-li__meta">Waits for the current job</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => say('Removed from the queue')}>Remove</button></div>
      </div>
    </section>

    <section class="cq-card" aria-label="Earlier jobs" data-unwired="ph-health-report">
      <SectionLabel count={3}>Earlier</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Apply · Music · 14 December, 22:50</span><span class="cq-li__meta">16 albums written · undo kept</span></div><button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-apply-undo" onclick={() => say('Undo queued · 16 albums go back to their tags, covers and names from before 22:50')}>Undo</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Match · Music · 14 December, 21:58</span><span class="cq-li__meta">76 albums · 54 ready · 6 for review · 16 up to date</span></div><button type="button" class="cq-btn cq-btn--quiet" onclick={() => (report = true)}>Report</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">First check · Music · 14 December, 21:40</span><span class="cq-li__meta">772 files read · nothing changed</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('health')}>Report</button></div>
      </div>
    </section>
  </div>

  {#if report}
    <section class="cq-card" aria-label="Job report" data-unwired="ph-health-report">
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
