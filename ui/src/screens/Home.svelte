<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Home.dc.html. -->
<script>
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { job } from '../lib/mock.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { SVC, TOP } from './home/mock.js';

  const t = $derived(TOP[job.state]);
  const services = $derived(SVC[job.state].map(([name, pct, barCls, left]) => ({ name, pct, barCls, left })));

  function toggle() {
    const paused = job.state === 'paused';
    job.state = paused ? 'running' : 'paused';
    say(paused ? 'Resumed from album 47' : 'Paused · the current album finishes first');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <span class="gx-label">Library</span>
      <h1 class="cq-h1" data-unwired="ph-health-report">Music</h1>
      <p class="cq-sub" data-unwired="ph-health-report">76 albums · 772 tracks · 9.5 GB · cleaned in place · read by Lyrion and Plex</p>
    </div>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--quiet" data-unwired="ph-health-report" onclick={() => say('Health check queued · it reads every file and changes nothing')}>Check the library</button>
      <button type="button" class="cq-btn cq-btn--primary" data-unwired="ph-matching" onclick={() => say('Matching queued · it starts after the current job')}>Match new music</button>
    </div>
  </div>

  <SectionLabel>Needs you</SectionLabel>
  <div class="cq-grid">
    <button type="button" class="cq-tile" data-unwired="ph-matching" onclick={() => go('review')}>
      <span class="cq-tile__num">6</span>
      <span class="cq-tile__label">albums wait for review</span>
      <span class="cq-hint">No candidate was sure enough to apply without asking.</span>
    </button>
    <button type="button" class="cq-tile" data-unwired="ph-matching" onclick={() => go('preview')}>
      <span class="cq-tile__num">54</span>
      <span class="cq-tile__label">albums ready in the preview</span>
      <span class="cq-hint">Nothing is written to a file until applied.</span>
    </button>
    <button type="button" class="cq-tile" data-unwired="ph-health-report" onclick={() => go('health')}>
      <span class="cq-tile__num">4</span>
      <span class="cq-tile__label">albums without any tags</span>
      <span class="cq-hint">From the health report.</span>
    </button>
  </div>

  <div class="cq-grid2">
    <section class="cq-card" aria-label="Current job" data-unwired="ph-health-report">
      <div class="cq-row" style="justify-content: space-between;">
        <h2 class="cq-h2">Matching new music</h2>
        <span class="cq-chip {t[1]}">{t[0]}</span>
      </div>
      <p class="cq-sub" style="margin: 0;">{t[2]}</p>
      <div class="cq-bar {t[4]}" aria-hidden="true"><span style="width: {t[3]};"></span></div>
      <div class="cq-stack" style="gap: 12px;">
        {#each services as s (s.name)}
          <div class="cq-svc">
            <span>{s.name}</span>
            <div class="cq-bar {s.barCls}" aria-hidden="true"><span style="width: {s.pct};"></span></div>
            <span class="cq-mono cq-quiet" style="font-size: 14px; text-align: right;">{s.left}</span>
          </div>
        {/each}
      </div>
      <div class="cq-actions">
        {#if job.state === 'done'}
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('jobs')}>Open the report</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--quiet" onclick={toggle}>{job.state === 'paused' ? 'Resume' : 'Pause'}</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open the job</button>
        {/if}
      </div>
    </section>

    <section class="cq-card" aria-label="Last runs" data-unwired="ph-health-report">
      <h2 class="cq-h2">Last runs</h2>
      <div class="cq-list">
        <div class="cq-li">
          <div class="cq-li__main">
            <span class="cq-li__title">Match · 14 December, 21:58</span>
            <span class="cq-li__meta">54 ready in the preview · 6 for review · 16 up to date · 1 retried later</span>
          </div>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Report</button>
        </div>
        <div class="cq-li">
          <div class="cq-li__main">
            <span class="cq-li__title">First check · 14 December, 21:40</span>
            <span class="cq-li__meta">772 files read · nothing changed</span>
          </div>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('health')}>Report</button>
        </div>
      </div>
    </section>
  </div>

  <SectionLabel count={2}>Libraries</SectionLabel>
  <div class="cq-grid" data-unwired="ph-health-report">
    <div class="cq-tile">
      <span class="cq-li__title">Music</span>
      <span class="cq-path cq-quiet">/music</span>
      <span class="cq-tile__label">Cleaned in place · Lyrion, Plex · 76 albums</span>
      <span class="cq-chip cq-chip--ok" style="align-self: flex-start;">checked 14 December</span>
    </div>
    <div class="cq-tile">
      <span class="cq-li__title">Incoming</span>
      <span class="cq-path cq-quiet">/downloads → /music</span>
      <span class="cq-tile__label">Clean copy into Music · originals untouched</span>
      <span class="cq-chip" style="align-self: flex-start;">not checked yet</span>
    </div>
    <button type="button" class="cq-tile" style="border-style: dashed; align-items: flex-start; justify-content: center;" onclick={() => go('settings')}>
      <span class="cq-li__title">Add a library</span>
      <span class="cq-hint">A folder, a mode and the players that read it.</span>
    </button>
  </div>
</div>
