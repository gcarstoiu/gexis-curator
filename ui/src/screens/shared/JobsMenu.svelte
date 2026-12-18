<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The jobs button in the header and its drop-down (rc.10 findings, option D on the canvas
     page "rc.10 findings", version 147): a ring of how far the running jobs have got and how
     many run or wait; open, what runs with Pause, what waits with Cancel, the watched folder,
     the last five finished with their reports, and All jobs. On a phone it drops from the top
     bar at full width. What finished comes in the Jobs page's groups (rc.11 findings). -->
<script>
  import { go, route } from '../../lib/router.svelte.js';
  import { jobsView, jobLists, jobGroups, groupTitle, groupLine, groupStamp, jobName, liveLine, canCancel, act, day, pct, watchLine } from '../../lib/jobs.svelte.js';

  /** @type {{ place: 'top' | 'desk' }} */
  let { place } = $props();

  let open = $state(false);
  const lists = $derived(jobLists());
  const count = $derived(lists.live.length + lists.waiting.length);
  const running = $derived(lists.live.filter((j) => j.state === 'running'));
  // How far the running jobs have got together, for the ring.
  const ring = $derived(running.length ? Math.round(running.reduce((n, j) => n + pct(j), 0) / running.length) : 0);
  const finished = $derived(jobGroups().done.slice(0, 5));
  const watching = $derived(watchLine());
  const said = $derived(
    [lists.live.length ? `${lists.live.length} running` : '', lists.waiting.length ? `${lists.waiting.length} waiting` : ''].filter(Boolean).join(' · ') || 'Nothing runs or waits',
  );
  // Another page shown: the drop-down closes.
  $effect(() => {
    void route.page;
    open = false;
  });

  /** Open the Jobs page at a group's report. @param {number} id */
  function report(id) {
    jobsView.focus = id;
    open = false;
    go('jobs');
  }
  function all() {
    open = false;
    go('jobs');
  }
  /** @param {KeyboardEvent} e */
  function key(e) {
    if (open && e.key === 'Escape') open = false;
  }
</script>

<svelte:window onkeydown={key} />

<div class="jm jm--{place}">
  <button
    type="button"
    class="jm-btn {count ? '' : 'is-idle'} {open ? 'is-open' : ''}"
    aria-expanded={open ? 'true' : 'false'}
    aria-label={count ? `Jobs: ${said}` : 'Jobs'}
    onclick={() => (open = !open)}
  >
    {#if count}
      <span class="jm-ring" style="background: conic-gradient(var(--accent-lms) 0 {ring}%, var(--track) {ring}% 100%);"><b>{count}</b></span>
      {#if place === 'desk'}<span>{count === 1 ? '1 job' : `${count} jobs`}</span>{/if}
    {:else}
      <span>Jobs</span>
    {/if}
  </button>

  {#if open}
    <button type="button" class="jm-scrim" aria-label="Close the jobs" onclick={() => (open = false)}></button>
    <div class="jm-drop" role="dialog" aria-label="Jobs">
      <div class="jm-head"><strong>Jobs</strong><span class="cq-hint">{said}</span></div>
      {#each lists.live as j (j.id)}
        <div class="jm-row">
          <div class="jm-main"><strong>{jobName(j)}</strong><span>{liveLine(j)}</span></div>
          <button type="button" class="cq-btn cq-btn--ghost jm-small" onclick={() => act(j, j.state === 'paused' ? 'resume' : 'pause')}>{j.state === 'paused' ? 'Resume' : 'Pause'}</button>
          <div class="cq-bar {j.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {pct(j)}%;"></span></div>
        </div>
      {/each}
      {#each lists.waiting as j (j.id)}
        <div class="jm-row">
          <div class="jm-main"><strong>{jobName(j)}</strong><span>{liveLine(j)}</span></div>
          {#if canCancel(j)}<button type="button" class="cq-btn cq-btn--ghost jm-small" onclick={() => act(j, 'cancel')}>Cancel</button>{/if}
        </div>
      {/each}
      {#if watching}
        <p class="jm-watch"><span class="jm-dot"></span><span>Watching <span class="cq-path">{watching.folder}</span> {watching.every}</span></p>
      {/if}
      {#if finished.length}
        <p class="jm-label">Finished</p>
        <div>
          {#each finished as g (g.id)}
            <div class="jm-row">
              <div class="jm-main"><strong>{groupTitle(g)} <small>{day(g.end) === 'yesterday' ? `yesterday ${groupStamp(g)}` : groupStamp(g)}</small></strong><span>{groupLine(g)}</span></div>
              <button type="button" class="jm-link" onclick={() => report(g.id)}>Report</button>
            </div>
          {/each}
        </div>
      {/if}
      <button type="button" class="cq-btn cq-btn--quiet" onclick={all}>All jobs</button>
    </div>
  {/if}
</div>

<style>
  .jm { position: relative; }
  .jm-btn { position: relative; z-index: 22; display: inline-flex; align-items: center; gap: 10px; min-height: 44px; padding: 0 16px 0 7px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-weight: 700; cursor: pointer; }
  .jm-btn.is-idle { padding: 0 16px; color: var(--ink-muted); font-weight: 600; }
  .jm-btn.is-open { background: var(--fill-raised); box-shadow: var(--ring-ink); }
  .jm--top .jm-btn:not(.is-idle) { width: 44px; padding: 0; justify-content: center; border-radius: 50%; }
  .jm--top .jm-btn.is-idle { min-height: 40px; padding: 0 12px; font-size: 14px; }
  .jm-ring { position: relative; width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; flex: none; }
  .jm-ring::before { content: ''; position: absolute; inset: 4px; border-radius: 50%; background: var(--bg-panel); }
  .jm-ring b { position: relative; font: 700 12px var(--font-mono); color: var(--ink); }
  .jm-scrim { position: fixed; inset: 0; z-index: 20; border: 0; background: rgba(8, 12, 16, 0.6); cursor: pointer; }
  .jm-drop { position: absolute; z-index: 21; top: calc(100% + 10px); right: 0; width: min(440px, calc(100vw - 32px)); max-height: calc(100vh - 96px); overflow-y: auto; padding: 16px 18px; border-radius: var(--r-xl); background: var(--bg-panel); box-shadow: var(--lift-modal), var(--ring-strong); display: flex; flex-direction: column; gap: 10px; text-align: left; }
  /* On a phone, from under the top bar at full width. */
  .jm--top { position: static; }
  .jm--top .jm-drop { top: 100%; left: 0; right: 0; width: auto; max-height: calc(100vh - 80px); border-radius: 0 0 var(--r-xl) var(--r-xl); padding: 14px 16px 16px; }
  .jm-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
  .jm-head strong { font-size: 18px; }
  .jm-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 10px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 14px; }
  .jm-row:last-child { border-bottom: 0; }
  .jm-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .jm-main strong { font-size: 15px; overflow-wrap: anywhere; }
  .jm-main small { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .jm-main span { color: var(--ink-muted); overflow-wrap: anywhere; }
  .jm-row .cq-bar { grid-column: 1 / -1; height: 6px; }
  .jm-small { min-height: 36px; padding: 0 12px; font-size: 14px; }
  .jm-link { border: 0; background: transparent; padding: 6px 0; min-height: 32px; color: var(--accent-lms); font: inherit; font-size: 14px; font-weight: 700; cursor: pointer; }
  .jm-watch { display: flex; gap: 10px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--fill); font-size: 14px; color: var(--ink-body); overflow-wrap: anywhere; }
  .jm-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--accent-lms); box-shadow: 0 0 0 4px rgba(126, 214, 188, 0.18); }
  .jm-label { margin: 4px 0 0; font: 600 12px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
</style>
