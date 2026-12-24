<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The jobs button in the header (rc.10 findings, option D on the canvas page "rc.10
     findings", version 147): a ring of how far the running jobs have got and how many run or
     wait. It opens the panel beside it, JobsPanel.svelte. -->
<script>
  import { jobsMenu, jobLists, jobsSaid, pct } from '../../lib/jobs.svelte.js';

  /** @type {{ place: 'top' | 'desk' }} */
  let { place } = $props();

  const lists = $derived(jobLists());
  const count = $derived(lists.live.length + lists.waiting.length);
  const running = $derived(lists.live.filter((j) => j.state === 'running'));
  // How far the running jobs have got together, for the ring.
  const ring = $derived(running.length ? Math.round(running.reduce((n, j) => n + pct(j), 0) / running.length) : 0);
  const open = $derived(jobsMenu.open && jobsMenu.place === place);

  /** @param {MouseEvent & { currentTarget: HTMLElement }} event */
  function show(event) {
    const at = event.currentTarget.getBoundingClientRect();
    Object.assign(jobsMenu, { open: true, place, top: at.bottom, right: document.documentElement.clientWidth - at.right });
  }
</script>

<button
  type="button"
  class="jm-btn jm-btn--{place} {count ? '' : 'is-idle'} {open ? 'is-open' : ''}"
  aria-haspopup="dialog"
  aria-expanded={open ? 'true' : 'false'}
  aria-label={count ? `Jobs: ${jobsSaid()}` : 'Jobs'}
  onclick={show}
>
  {#if count}
    <span class="jm-ring" style="background: conic-gradient(var(--accent-lms) 0 {ring}%, var(--track) {ring}% 100%);"><b>{count}</b></span>
    {#if place === 'desk'}<span>{count === 1 ? '1 job' : `${count} jobs`}</span>{/if}
  {:else}
    <span>Jobs</span>
  {/if}
</button>

<style>
  .jm-btn { display: inline-flex; align-items: center; gap: 10px; min-height: 44px; padding: 0 16px 0 7px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-weight: 700; cursor: pointer; }
  .jm-btn.is-idle { padding: 0 16px; color: var(--ink-muted); font-weight: 600; }
  .jm-btn.is-open { background: var(--fill-raised); box-shadow: var(--ring-ink); }
  .jm-btn--top:not(.is-idle) { width: 44px; padding: 0; justify-content: center; border-radius: 50%; }
  .jm-btn--top.is-idle { min-height: 40px; padding: 0 12px; font-size: 14px; }
  .jm-ring { position: relative; width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; flex: none; }
  .jm-ring::before { content: ''; position: absolute; inset: 4px; border-radius: 50%; background: var(--bg-panel); }
  .jm-ring b { position: relative; font: 700 12px var(--font-mono); color: var(--ink); }
</style>
