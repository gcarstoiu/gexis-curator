<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library being loaded, at the top of Library and Identify while it lasts (rc.23
     findings; Find23.dc.html): first the folders found so far, then how many are read and
     about how long is left, and where their albums show. -->
<script>
  import { go } from '../../lib/router.svelte.js';
  import { loading, current } from '../../lib/library.svelte.js';
  import { left } from '../../lib/jobs.svelte.js';

  /** @type {{ says: string }} */
  let { says } = $props();
  const now = $derived(loading());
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
    <div class="ld-head"><strong>Loading {current()?.name ?? 'the library'}</strong><span>{far}</span></div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open Jobs</button>
    {#if now.finding && !now.paused}
      <div class="cq-finding" aria-hidden="true"><i></i></div>
    {:else}
      <div class="cq-bar {now.paused ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {now.pct}%;"></span></div>
    {/if}
    <p>{says}</p>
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
  .ld-head span {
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
