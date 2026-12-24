<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What the jobs button opens (rc.10 findings, option D): what runs with Pause, what waits
     with Cancel, the watched folder, and All jobs. Finished jobs aren't listed (decision
     0081). It stands at the end of the page, not in the bar its button is in: a phone's top
     bar is blurred, so what was fixed in it filled the bar alone, and a tap anywhere else
     didn't close the panel (rc.25 findings). -->
<script>
  import { onMount } from 'svelte';
  import { go, route } from '../../lib/router.svelte.js';
  import { jobsMenu, jobLists, jobName, jobsSaid, liveLine, canCancel, act, pct, watchLine, laterRows, forgetLater } from '../../lib/jobs.svelte.js';

  const lists = $derived(jobLists());
  // Albums asked for that wait for something to be written first: listed, not counted as jobs.
  const later = $derived(laterRows());
  const watching = $derived(watchLine());
  const close = () => (jobsMenu.open = false);
  // Another page shown, or the window another size: the panel closes.
  $effect(() => {
    void route.page;
    close();
  });
  onMount(() => close);
  let width = window.innerWidth;
  /** A phone's own bars coming and going change only the height. */
  function resized() {
    if (window.innerWidth !== width) close();
    width = window.innerWidth;
  }

  function all() {
    close();
    go('jobs');
  }
  /** @param {HTMLElement} node */
  const focused = (node) => node.focus({ preventScroll: true });
</script>

<svelte:window onkeydown={(event) => jobsMenu.open && event.key === 'Escape' && close()} onresize={resized} />

{#if jobsMenu.open}
  <button type="button" class="cq-scrim" aria-label="Close the jobs" onclick={close}></button>
  <div class="jm-drop jm-drop--{jobsMenu.place}" role="dialog" aria-modal="true" aria-label="Jobs" tabindex="-1" style="--top: {jobsMenu.top}px; --right: {jobsMenu.right}px;" use:focused>
    <div class="jm-head"><strong>Jobs</strong><span class="cq-hint">{jobsSaid()}</span></div>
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
    {#each later as r (r.key)}
      <div class="jm-row">
        <div class="jm-main"><strong>{r.title}</strong><span>{r.line}</span></div>
        <button type="button" class="cq-btn cq-btn--ghost jm-small" onclick={() => forgetLater(r.later)}>Cancel</button>
      </div>
    {/each}
    {#if watching}
      <p class="jm-watch"><span class="jm-dot"></span><span>Watching <span class="cq-path">{watching.folder}</span> {watching.every}</span></p>
    {/if}
    <button type="button" class="cq-btn cq-btn--quiet" onclick={all}>All jobs</button>
  </div>
{/if}

<style>
  .jm-drop { position: fixed; z-index: 21; top: calc(var(--top) + 10px); right: var(--right); width: min(440px, calc(100vw - 32px)); max-height: calc(100dvh - var(--top) - 26px); box-sizing: border-box; overflow-y: auto; padding: 16px 18px; border-radius: var(--r-xl); background: var(--bg-panel); box-shadow: var(--lift-modal), var(--ring-strong); display: flex; flex-direction: column; gap: 10px; text-align: left; outline: none; }
  /* On a phone, from under the top bar at full width. */
  .jm-drop--top { left: 0; right: 0; width: auto; border-radius: 0 0 var(--r-xl) var(--r-xl); padding: 14px 16px 16px; }
  .jm-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
  .jm-head strong { font-size: 18px; }
  .jm-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 10px; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--line); font-size: 14px; }
  .jm-row:last-child { border-bottom: 0; }
  .jm-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .jm-main strong { font-size: 15px; overflow-wrap: anywhere; }
  .jm-main span { color: var(--ink-muted); overflow-wrap: anywhere; }
  .jm-row .cq-bar { grid-column: 1 / -1; height: 6px; }
  .jm-small { min-height: 36px; padding: 0 12px; font-size: 14px; }
  .jm-watch { display: flex; gap: 10px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--fill); font-size: 14px; color: var(--ink-body); overflow-wrap: anywhere; }
  .jm-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--accent-lms); box-shadow: 0 0 0 4px rgba(126, 214, 188, 0.18); }
</style>
