<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- At the top of Library: another folder its albums come from too, being read for the first
     time while the library itself is in use (decision 0092). A library that is still being
     loaded shows LoadingPage in place of its pages (0093). -->
<script>
  import { go } from '../../lib/router.svelte.js';
  import { lib, loading, latestCheck } from '../../lib/library.svelte.js';
  import { left } from '../../lib/jobs.svelte.js';

  const now = $derived(loading());
  const source = $derived(now ? lib.libraries.find((l) => String(l.id) === latestCheck()?.scan.library) : null);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const far = $derived.by(() => {
    if (!now) return '';
    if (now.paused) return now.finding ? 'paused' : `paused at ${n(now.read)} of ${n(now.total)} folders`;
    if (now.finding) return now.found ? `looking through its folders · ${n(now.found)} found so far` : 'looking through its folders';
    if (!now.total) return 'writing its health report';
    if (now.read >= now.total) return `${n(now.total)} folders read · writing its health report`;
    return [`${n(now.read)} of ${n(now.total)} folders read`, now.seconds != null ? left(now.seconds) : ''].filter(Boolean).join(' · ');
  });
</script>

{#if now}
  <div class="ld" role="status">
    <div class="ld-head"><strong>Loading <span class="cq-path">{source?.folder ?? ''}</span></strong><span>{far}</span></div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open Jobs</button>
    {#if now.finding && !now.paused}
      <div class="cq-finding" aria-hidden="true"><i></i></div>
    {:else}
      <div class="cq-bar {now.paused ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {now.pct}%;"></span></div>
    {/if}
    {#if now.wrong}<p class="cq-warn">{now.wrong === 1 ? 'One file doesn’t' : `${n(now.wrong)} files don’t`} play so far; Identify lists {now.wrong === 1 ? 'it' : 'them'} under Don’t play.</p>{/if}
    <p>Its albums whose files have a MusicBrainz ID are ready to {source?.mode === 'copy' ? 'copy' : 'move'} once it has loaded. The rest wait in Identify.</p>
  </div>
{/if}

<style>
  .ld {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px 18px;
    align-items: center;
    padding: 16px 18px;
    border-radius: var(--r-lg);
    border: 1px solid rgba(126, 214, 188, 0.45);
    background: rgba(126, 214, 188, 0.07);
  }
  .ld-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 12px;
    min-width: 0;
  }
  .ld-head strong {
    font-size: 17px;
    color: var(--ink);
    overflow-wrap: anywhere;
  }
  .ld-head > span {
    font: 14px var(--font-mono);
    color: var(--ink-muted);
  }
  .ld .cq-bar,
  .ld .cq-finding,
  .ld p {
    grid-column: 1 / -1;
  }
  .ld p {
    margin: 0;
    font-size: 15px;
    color: var(--ink-body);
  }
  @media (max-width: 760px) {
    .ld {
      grid-template-columns: minmax(0, 1fr);
    }
    .ld .cq-btn {
      order: 9;
      justify-self: start;
      border: 1px solid var(--line-strong);
    }
  }
</style>
