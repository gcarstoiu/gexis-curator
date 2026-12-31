<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Something is being waited for: a spinner and what is being done, and after a few seconds why
     it can take longer. Under reduced motion the spinner doesn't turn but pulses slowly, as it
     is the only sign that something is going on. compact: one line in a button, with no second line. -->
<script>
  import { onMount } from 'svelte';
  import { lib } from '../../lib/library.svelte.js';

  /** @type {{ what: string, slow?: string, compact?: boolean }} */
  let { what, slow = undefined, compact = false } = $props();

  // A job that waits for a service that doesn't answer says so: then the wait is no slow answer
  // but none, and is said as that.
  const silent = $derived(lib.jobs.find((j) => j.unanswered && ['queued', 'running'].includes(j.state))?.unanswered?.match(/^(.+?) (isn’t answering|is busy)/)?.slice(1) ?? []);
  const why = $derived(slow !== undefined ? slow : silent[0] ? `${silent[0]} ${silent[1] === 'is busy' ? 'is busy' : 'isn’t answering'}. It is asked again.` : 'MusicBrainz takes its time with albums that came out many times. You can go on with another one meanwhile.');

  let late = $state(false);
  onMount(() => {
    if (compact) return;
    const timer = setTimeout(() => (late = true), 6000);
    return () => clearTimeout(timer);
  });
</script>

<span class="as {compact ? 'is-compact' : ''}" role="status">
  <span class="as-line"><span class="as-spin" aria-hidden="true"></span>{what}</span>
  {#if late && why}<small>{why}</small>{/if}
</span>

<style>
  .as { display: flex; flex-direction: column; gap: 4px; font-size: 15px; color: var(--ink-body); }
  .as.is-compact { display: inline-flex; color: inherit; font-size: inherit; }
  .is-compact .as-spin { border-color: currentColor; border-top-color: transparent; }
  .as-line { display: inline-flex; align-items: center; gap: 10px; }
  .as-spin { flex: none; width: 14px; height: 14px; box-sizing: border-box; border-radius: 50%; border: 2px solid var(--line-strong); border-top-color: var(--accent-lms); animation: as-turn 0.9s linear infinite; }
  @keyframes as-turn { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) {
    .as-spin { animation: as-pulse 2s ease-in-out infinite; }
  }
  @keyframes as-pulse { 0%, 100% { opacity: 0.45; } 50% { opacity: 1; } }
  small { font-size: 14px; color: var(--ink-quiet); }
</style>
