<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- At the top of Library, and on Home while nothing is in the library, where its music comes from another folder (decision 0092;
     Find24.dc.html): the albums ready to go into it, those going now, and those that stayed. -->
<script>
  import { sources } from '../../lib/moving.svelte.js';
  import { movingJob, loading } from '../../lib/library.svelte.js';
  import { left } from '../../lib/jobs.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import MoveSheet from '../shared/MoveSheet.svelte';
  import Held from '../shared/Held.svelte';
  import LeftSheet from './LeftSheet.svelte';

  /** The source whose albums are to go, and whether those that stayed are meant. @type {{ source: import('../../lib/moving.svelte.js').Source, stayed: boolean } | null} */
  let open = $state(null);
  /** The source whose left files are listed. @type {import('../../lib/moving.svelte.js').Source | null} */
  let listing = $state(null);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const albums = (/** @type {number} */ x) => `${n(x)} ${x === 1 ? 'album' : 'albums'}`;
  const folders = (/** @type {number} */ x) => `${n(x)} ${x === 1 ? 'folder there isn’t' : 'folders there aren’t'}`;

  const job = $derived(movingJob());
  // First each album's place is worked out, then it goes: one bar, its first quarter the first.
  const far = $derived.by(() => {
    if (!job) return null;
    const { done, failed, total } = job.units;
    const at = done + failed;
    const finding = job.kind === 'edit';
    const share = total ? at / total : 0;
    return {
      act: job.params?.place === 'copy' ? 'Copying' : 'Moving',
      line: job.state === 'paused' ? `paused at ${n(at)} of ${albums(total)}` : finding ? `working out where each goes · ${n(at)} of ${n(total)}` : [`${n(at)} of ${albums(total)}`, job.seconds_left != null ? left(job.seconds_left) : ''].filter(Boolean).join(' · '),
      pct: Math.round(100 * (finding ? share * 0.25 : 0.25 + share * 0.75)),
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
    <p>Each album shows in Library once it is there. You can go on using the curator, or close the page.</p>
  </section>
{:else if !loading()}
  {#each sources() as s (s.library)}
    {#if s.ready}
      <section class="mv" aria-label="Ready to go into the library">
        <h2>{albums(s.ready)} {s.ready === 1 ? 'is' : 'are'} ready to {s.mode}</h2>
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => (open = { source: s, stayed: false })}>{s.mode === 'copy' ? 'Copy' : 'Move'} {albums(s.ready)}…</button>
        <p>
          {s.ready === 1 ? 'It is' : 'They are'} identified{s.mode === 'copy' ? ', in' : ' and still in'} <span class="cq-path">{s.folder}</span>. {s.mode === 'copy' ? 'Copied' : 'Moved'} into <span class="cq-path">{s.copy_to}</span>, {s.ready === 1 ? 'it shows' : 'they show'} in Library, and every action works on {s.ready === 1 ? 'it' : 'them'}.{#if s.identify}{` ${folders(s.identify)} identified yet: ${s.identify === 1 ? 'it waits' : 'they wait'} in Identify.`}{/if}
        </p>
      </section>
    {/if}
    {#if s.stayed}
      <section class="mv is-few" aria-label="Left in the old folder">
        <h2>{albums(s.stayed)} stayed in the old folder</h2>
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (open = { source: s, stayed: true })}>See which…</button>
        <p>{s.stayed === 1 ? 'It wasn’t' : 'They weren’t'} {s.mode === 'copy' ? 'copied' : 'moved'} out of <span class="cq-path">{s.folder}</span>, and nothing of {s.stayed === 1 ? 'it' : 'them'} was changed.</p>
      </section>
    {/if}
    {#if s.behind}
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
<Held of={open}>
  {#snippet children(it)}
    <MoveSheet source={it.source} stayed={it.stayed} close={() => (open = null)} />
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
