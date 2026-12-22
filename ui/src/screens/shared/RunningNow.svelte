<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Every job in progress, with how far it has got (Progress.dc.html, canvas version 125;
     George's rc.6 findings): what it does, a bar, its count, what it is on now, the time
     left at its recent pace, and when its schedule holds it. -->
<script>
  import { lib } from '../../lib/library.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';

  /** Compact: Home's rail (option C, canvas version 136; decision 0056), every job, no card.
   * @type {{ actions?: boolean, compact?: boolean }} */
  let { actions = false, compact = false } = $props();
  // Checking, matching, applying and putting back have their own cards on Home and Jobs,
  // with each service's pace: Running now shows every other job.
  const OWN_CARD = ['scan', 'report', 'match', 'apply', 'undo'];

  const TITLES = /** @type {Record<string, string>} */ ({
    scan: 'Checking the library',
    report: 'Writing the health report',
    match: 'Identifying folders',
    pick: 'Looking up a release',
    apply: 'Writing albums',
    undo: 'Putting albums back',
    edit: 'Working out an edit',
    artists: 'Looking up artists',
    'artist-files': 'Writing artist files',
    'album-artist': 'Writing artist files into albums',
    sound: 'Analysing the sound',
    models: 'Mood and style models',
    lyrics: 'Looking up lyrics',
  });
  const UNIT = /** @type {Record<string, [string, string]>} */ ({ artists: ['artist', 'artists'], 'artist-files': ['artist', 'artists'], 'album-artist': ['album', 'albums'], models: ['file', 'files'] });

  /** @param {number} seconds */
  function left(seconds) {
    if (seconds < 60) return 'less than a minute left';
    const minutes = Math.round(seconds / 60);
    if (minutes < 90) return `about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'} left`;
    const hours = Math.round(minutes / 60);
    return hours < 36 ? `about ${hours} hours left` : `about ${Math.round(hours / 24)} days left`;
  }
  /** @param {string} key */
  const libraryName = (key) => lib.libraries.find((l) => String(l.id) === String(key).split(':')[0])?.name ?? '';

  const runs = $derived(
    lib.jobs
      .filter((j) => ['running', 'queued', 'paused'].includes(j.state) && (compact || !OWN_CARD.includes(j.kind)))
      .map((j) => {
        const { done, total } = j.units;
        const [one, many] = UNIT[j.kind] ?? ['album', 'albums'];
        const name = j.kind === 'models' ? '' : libraryName(j.library);
        const held = j.waiting !== undefined;
        const meta = [];
        if (j.state === 'paused') meta.push(`Paused at ${done} of ${total}; it carries on from the next`);
        else if (held) meta.push(j.waiting ? `Waits until ${j.waiting}, as set in Settings → Sound` : 'Paused in Settings → Sound');
        else if (j.state === 'queued') meta.push('Starting');
        else {
          if (j.now?.length) meta.push(`Now: ${j.now.join(', ')}`);
          if (j.seconds_left != null && done < total) meta.push(left(j.seconds_left));
          const busy = (j.services ?? []).filter((s) => s.busy).map((s) => s.name);
          if (busy.length) meta.push(`waiting for ${busy.join(' and ')}`);
        }
        return {
          id: j.id,
          kind: j.kind,
          state: j.state,
          title: [j.kind === 'edit' && j.params?.rename ? 'Working out new names' : j.kind === 'edit' && j.params?.clean ? 'Working out old tags to clear' : TITLES[j.kind] ?? j.kind, name].filter(Boolean).join(' · '),
          num: `${done} of ${total} ${total === 1 ? one : many}`,
          pct: total ? Math.round((100 * done) / total) : 0,
          waiting: held || j.state === 'paused',
          meta: meta.join(' · '),
        };
      }),
  );

  /** @param {number} id @param {'pause' | 'resume' | 'cancel'} action */
  async function act(id, action) {
    const result = await api(`/api/jobs/${id}/${action}`, {});
    if (isOk(result.status)) say(action === 'cancel' ? 'Cancelled · what is in progress finishes first' : action === 'pause' ? 'Paused · what is in progress finishes first' : 'Resumed');
    else failed(result, `The job wasn’t ${action === 'cancel' ? 'cancelled' : action === 'pause' ? 'paused' : 'resumed'}`);
  }
</script>

{#if compact}
  {#each runs as r (r.id)}
    <button type="button" class="rn-mini" onclick={() => go('jobs')}>
      <span class="rn-title">{r.title}</span>
      <span class="rn-num">{r.pct}%</span>
      <span class="rn-bar {r.waiting ? 'is-wait' : ''}" role="progressbar" aria-label={r.title} aria-valuenow={r.pct} aria-valuemin="0" aria-valuemax="100"><i style="width: {r.pct}%"></i></span>
      <span class="rn-meta">{[r.num, r.meta].filter(Boolean).join(' · ')}</span>
    </button>
  {:else}
    <p class="cq-hint" style="margin: 0;">Nothing is running.</p>
  {/each}
{:else if runs.length}
  <section class="cq-card rn-card" aria-label="Running now">
    <SectionLabel count={runs.length}>Running now</SectionLabel>
    <div>
      {#each runs as r (r.id)}
        <div class="rn-run">
          {#if actions}
            <span class="rn-title">{r.title}</span>
          {:else}
            <button type="button" class="rn-title rn-link" onclick={() => go('jobs')}>{r.title}</button>
          {/if}
          <span class="rn-num">{r.num}</span>
          <div class="rn-bar {r.waiting ? 'is-wait' : ''}" role="progressbar" aria-label={r.title} aria-valuenow={r.pct} aria-valuemin="0" aria-valuemax="100"><i style="width: {r.pct}%"></i></div>
          {#if r.meta}<span class="rn-meta">{r.meta}</span>{/if}
          {#if actions}
            <span class="rn-acts">
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => act(r.id, r.state === 'paused' ? 'resume' : 'pause')}>{r.state === 'paused' ? 'Resume' : 'Pause'}</button>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => act(r.id, 'cancel')}>Cancel</button>
            </span>
          {/if}
        </div>
      {/each}
    </div>
  </section>
{/if}

<style>
  .rn-card { gap: 4px; }
  .rn-run { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 14px; align-items: center; padding: 12px 0; border-bottom: 1px solid var(--line); }
  .rn-run:last-child { border-bottom: 0; }
  .rn-title { font-weight: 700; color: var(--ink-body); min-width: 0; overflow-wrap: anywhere; text-align: left; }
  .rn-link { background: none; border: 0; padding: 0; font: inherit; font-weight: 700; cursor: pointer; }
  .rn-num { font: 600 13px var(--font-mono); color: var(--ink-body); white-space: nowrap; }
  .rn-bar { grid-column: 1 / -1; height: 8px; border-radius: 99px; background: rgba(255, 255, 255, 0.08); overflow: hidden; }
  .rn-bar > i { display: block; height: 100%; background: var(--accent-lms); border-radius: 99px; transition: width 0.4s ease; }
  .rn-bar.is-wait > i { background: var(--ink-quiet); }
  .rn-meta { grid-column: 1 / -1; font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rn-acts { grid-column: 1 / -1; display: flex; gap: 6px; }
  .rn-mini { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 10px; align-items: center; width: 100%; padding: 10px 0; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: inherit; font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
  .rn-mini:last-of-type { border-bottom: 0; }
  .rn-mini .rn-bar { display: block; height: 6px; }
</style>
