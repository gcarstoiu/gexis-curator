<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- At the top of Library, and on Home while nothing is in the library, where its music comes from another folder (decision 0092;
     Find24.dc.html, Copying.dc.html): the albums on their way, and that others can go, couldn't, or left something behind. They
     are sent on their way in Identify alone (0105). -->
<script>
  import { sources } from '../../lib/moving.svelte.js';
  import { movingJobs, loading, identifyIn } from '../../lib/library.svelte.js';
  import { left } from '../../lib/jobs.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import Held from '../shared/Held.svelte';
  import LeftSheet from './LeftSheet.svelte';

  /** The source whose left files are listed. @type {import('../../lib/moving.svelte.js').Source | null} */
  let listing = $state(null);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const albums = (/** @type {number} */ x) => `${n(x)} ${x === 1 ? 'album' : 'albums'}`;

  /** Identify, on some of a source's folders. @param {number} library @param {string} show */
  function identify(library, show) {
    identifyIn.id = library;
    identifyIn.show = show;
    go('identify');
  }

  // Every album on its way, in one bar: those of the job that runs, and of those after it. A
  // job that works out where its albums go is followed by the one that takes them there.
  const jobs = $derived(movingJobs());
  const far = $derived.by(() => {
    const job = jobs[0];
    if (!job) return null;
    const finding = (/** @type {typeof job} */ j) => j.kind === 'edit';
    const done = jobs.reduce((sum, j) => sum + (finding(j) ? 0 : j.units.done + j.units.failed), 0);
    const total = jobs.reduce((sum, j) => sum + j.units.total, 0);
    const mine = job.units.total - job.units.done - job.units.failed;
    const all = total - done;
    // The others at the pace of the one that runs.
    const seconds = finding(job) || job.seconds_left == null || !mine ? null : (job.seconds_left * all) / mine;
    return {
      act: job.params?.place === 'move' || job.params?.moves ? 'Moving' : 'Copying',
      line: [
        job.state === 'paused' ? `paused at ${n(done)} of ${albums(total)}` : finding(job) ? `working out where ${albums(job.units.total)} ${job.units.total === 1 ? 'goes' : 'go'} · ${n(job.units.done)} done` : `${n(done)} of ${albums(total)}`,
        job.state !== 'paused' && seconds != null ? left(seconds) : '',
      ].filter(Boolean).join(' · '),
      pct: total ? Math.round((100 * done) / total) : 0,
      paused: job.state === 'paused',
      to: sources().find((s) => String(s.library) === job.library.split(':')[0])?.copy_to ?? '',
    };
  });
</script>

{#if far}
  <section class="mv-go" role="status">
    <div class="mv-head"><strong>{far.act} into <span class="cq-path">{far.to}</span></strong><span>{far.line}</span></div>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open Jobs</button>
    <div class="cq-bar {far.paused ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {far.pct}%;"></span></div>
    <p>Each album shows here once it is there. You can go on using the curator, or close the page.</p>
  </section>
{/if}
{#if !loading()}
  {#each sources() as s (s.library)}
    {#if s.error}
      <section class="mv is-few" aria-label="A folder that couldn’t be worked out">
        <h2>What is left in <span class="cq-path">{s.folder}</span> couldn’t be worked out</h2>
        <p class="cq-hint cq-warn" role="alert" style="margin: 0;">{s.error}</p>
      </section>
    {/if}
    {#if s.ready + s.sure}
      <section class="mv" aria-label="Ready to go into the library">
        <h2>{albums(s.ready + s.sure)} {far ? 'more ' : ''}{s.ready + s.sure === 1 ? 'is' : 'are'} ready to {s.mode}</h2>
        <button type="button" class="cq-btn {far ? 'cq-btn--quiet' : 'cq-btn--primary'}" onclick={() => identify(s.library, 'todo')}>Open Identify</button>
        <p>{s.ready + s.sure === 1 ? 'It is' : 'They are'} {s.mode === 'copy' ? 'only' : 'still'} in <span class="cq-path">{s.folder}</span>. {s.mode === 'copy' ? 'Copied' : 'Moved'} into <span class="cq-path">{s.copy_to}</span>, {s.ready + s.sure === 1 ? 'it shows' : 'they show'} in Library, and every action works on {s.ready + s.sure === 1 ? 'it' : 'them'}.</p>
      </section>
    {/if}
    {#if s.stuck}
      <section class="mv is-few" aria-label="Albums that couldn’t go">
        <h2>{albums(s.stuck)} {s.stuck === 1 ? 'wasn’t' : 'weren’t'} {s.mode === 'copy' ? 'copied' : 'moved'}</h2>
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => identify(s.library, 'stuck')}>See why, in Identify</button>
        <p>{s.stuck === 1 ? 'It is' : 'They are'} still only in <span class="cq-path">{s.folder}</span>, and nothing of {s.stuck === 1 ? 'it' : 'them'} was changed.</p>
      </section>
    {/if}
    {#if s.behind && !far}
      <section class="mv is-few" aria-label="Music files left in the old folder">
        <h2>{n(s.behind)} music {s.behind === 1 ? 'file was' : 'files were'} left in the old folder</h2>
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (listing = s)}>See which…</button>
        <p>Of the {albums(s.copied)} copied out of <span class="cq-path">{s.folder}</span>, every other music file is in the library.</p>
      </section>
    {/if}
  {/each}
{/if}

<Held of={listing}>
  {#snippet children(it)}
    <LeftSheet source={it} close={() => (listing = null)} />
  {/snippet}
</Held>

<style>
  .mv,
  .mv-go {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 18px;
    align-items: center;
    padding: 16px 18px;
    border-radius: var(--r-lg);
    border: 1px solid rgba(143, 196, 216, 0.5);
    background: rgba(143, 196, 216, 0.08);
  }
  .mv p.cq-warn {
    color: var(--accent-warn);
  }
  .mv.is-few {
    border-color: var(--line-strong);
    background: var(--fill-card);
  }
  .mv h2 {
    margin: 0;
    font-size: 18px;
    font-weight: 700;
  }
  .mv p,
  .mv-go p {
    grid-column: 1 / -1;
    margin: 0;
    font-size: 15px;
    color: var(--ink-body);
    overflow-wrap: anywhere;
  }
  .mv-go {
    gap: 10px 18px;
    border-color: rgba(126, 214, 188, 0.45);
    background: rgba(126, 214, 188, 0.07);
  }
  .mv-go .cq-bar {
    grid-column: 1 / -1;
  }
  .mv-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 12px;
    min-width: 0;
  }
  .mv-head strong {
    font-size: 17px;
    overflow-wrap: anywhere;
  }
  .mv-head > span {
    font: 14px var(--font-mono);
    color: var(--ink-muted);
  }
  @media (max-width: 640px) {
    .mv {
      grid-template-columns: minmax(0, 1fr);
    }
    .mv p {
      order: 1;
    }
    .mv .cq-btn {
      order: 2;
    }
  }
</style>
