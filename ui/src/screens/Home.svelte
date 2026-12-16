<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Home.dc.html. -->
<script>
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { lib, current, latestCheck, progress, checkLibrary, changeCheck, describeLibrary, when } from '../lib/library.svelte.js';
  import { match, matching } from '../lib/matching.svelte.js';
  import { writingJob } from '../lib/applying.svelte.js';
  import MatchSheet from './shared/MatchSheet.svelte';
  import CheckSheet from './shared/CheckSheet.svelte';
  import AddLibrarySheet from './settings/AddLibrarySheet.svelte';

  // Nothing starts without saying first what it does (George, 16 December 2026).
  /** When a library's last check finished, each tile its own (ph-first-release). @param {number} id */
  const checkedAt = (id) => lib.jobs.find((j) => j.library === String(id) && j.kind === 'scan' && j.state === 'finished')?.finished ?? null;

  let sheet = $state(/** @type {'' | 'match' | 'check' | 'add'} */ (''));

  // The library and its check (Phase 4); matching's parts stay the design's, marked for Phase 5.
  const library = $derived(current());
  const described = $derived(library ? describeLibrary(library) : null);
  const now = $derived(progress());
  const check = $derived(latestCheck());
  const checks = $derived(lib.jobs.filter((j) => j.kind === 'scan' && j.state === 'finished').slice(0, 3));
  const gb = $derived(library ? (library.counts.bytes / 1e9).toFixed(1) : '0');

  async function checkNow() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }

  const running = $derived(matching() ?? writingJob());
  const TITLES = /** @type {Record<string, string>} */ ({ match: 'Matching new music', apply: 'Applying the preview', undo: 'Putting albums back' });
  // An apply started by a match whose sure matches are applied when it ends (decision 0041).
  /** @param {{ kind: string, params?: Record<string, any> }} j */
  const title = (j) => (j.kind === 'apply' && j.params?.after ? 'Applying sure matches' : TITLES[j.kind]);
  const waiting = $derived((match.counts.review ?? 0) + (match.counts.working ?? 0) + (match.counts.failed ?? 0));
  const ready = $derived((match.counts.sure ?? 0) + (match.counts.picked ?? 0) + (match.counts.edited ?? 0));


  async function toggle() {
    const paused = now?.state === 'paused';
    await changeCheck(paused ? 'resume' : 'pause');
    say(paused ? 'Resumed from the next album' : 'Paused · the current album finishes first');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <span class="gx-label">Library</span>
      <h1 class="cq-h1">{library?.name ?? ''}</h1>
      {#if library && described}
        <p class="cq-sub">{library.counts.albums} albums · {library.counts.files} tracks · {gb} GB · {described.mode} · read by {described.players}</p>
      {/if}
    </div>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--quiet" disabled={!!check?.active} onclick={() => (sheet = 'check')}>Check the library</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={!!matching()} onclick={() => (sheet = 'match')}>Match new music</button>
    </div>
  </div>

  <SectionLabel>Needs you</SectionLabel>
  <div class="cq-grid">
    <button type="button" class="cq-tile" onclick={() => go('review')}>
      <span class="cq-tile__num">{waiting}</span>
      <span class="cq-tile__label">albums wait for review</span>
      <span class="cq-hint">No candidate was sure enough to apply without asking.</span>
    </button>
    <button type="button" class="cq-tile" onclick={() => go('preview')}>
      <span class="cq-tile__num">{ready}</span>
      <span class="cq-tile__label">albums ready in the preview</span>
      <span class="cq-hint">Nothing is written to a file until applied.</span>
    </button>
    <button type="button" class="cq-tile" onclick={() => go('health')}>
      <span class="cq-tile__num">{lib.report ? lib.report.summary.untagged : '–'}</span>
      <span class="cq-tile__label">albums without any tags</span>
      <span class="cq-hint">From the health report.</span>
    </button>
  </div>

  <div class="cq-grid2">
    <section class="cq-card" aria-label="Current job">
      {#if running}
        <div class="cq-row" style="justify-content: space-between;">
          <h2 class="cq-h2">{title(running)}</h2>
          <span class="cq-chip {running.state === 'paused' ? '' : 'cq-chip--ok'}">{running.state}</span>
        </div>
        <p class="cq-sub" style="margin: 0;">{running.units.done} of {running.units.total} albums · {running.kind === 'match' ? 'nothing is written' : 'undo kept for every file'}</p>
        <div class="cq-bar {running.state === 'paused' ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {running.units.total ? Math.round((100 * running.units.done) / running.units.total) : 0}%;"></span></div>
        <div class="cq-actions">
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open the job</button>
        </div>
      {:else if now}
        <div class="cq-row" style="justify-content: space-between;">
          <h2 class="cq-h2">{now.state === 'finished' ? 'Library checked' : 'Checking the library'}</h2>
          <span class="cq-chip {now.chip}">{now.state}</span>
        </div>
        <p class="cq-sub" style="margin: 0;">{now.sub}</p>
        <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
        <div class="cq-actions">
          {#if now.state === 'finished'}
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('health')}>Open the report</button>
          {:else}
            <button type="button" class="cq-btn cq-btn--quiet" onclick={toggle}>{now.state === 'paused' ? 'Resume' : 'Pause'}</button>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('jobs')}>Open the job</button>
          {/if}
        </div>
      {:else}
        <h2 class="cq-h2">Not checked yet</h2>
        <p class="cq-sub" style="margin: 0;">A check reads every file’s tags and covers, and changes nothing.</p>
        <div class="cq-actions"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = 'check')}>Check the library</button></div>
      {/if}
    </section>

    <section class="cq-card" aria-label="Last runs">
      <h2 class="cq-h2">Last runs</h2>
      <div class="cq-list">
        {#each checks as run, n (run.id)}
          <div class="cq-li">
            <div class="cq-li__main">
              <span class="cq-li__title">{n === checks.length - 1 && lib.jobs.filter((j) => j.kind === 'scan').length === checks.length ? 'First check' : 'Check'} · {when(run.finished)}</span>
              <span class="cq-li__meta">{run.units.done} {run.units.done === 1 ? 'album' : 'albums'} read · nothing changed</span>
            </div>
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('health')}>Report</button>
          </div>
        {:else}
          <p class="cq-hint">Nothing has run yet.</p>
        {/each}
      </div>
    </section>
  </div>

  <SectionLabel count={lib.libraries.length}>Libraries</SectionLabel>
  <div class="cq-grid">
    {#each lib.libraries as each (each.id)}
      {@const d = describeLibrary(each)}
      <!-- Each library tile opens its settings; every tile in a group acts the same. -->
      <button type="button" class="cq-tile" onclick={() => go('settings')} aria-label={'Settings of ' + each.name}>
        <span class="cq-li__title">{each.name}</span>
        <span class="cq-path cq-quiet">{each.folder}{each.copy_to ? ' → ' + each.copy_to : ''}</span>
        <span class="cq-tile__label">{d.mode[0].toUpperCase() + d.mode.slice(1)} · {each.player_names.join(', ')} · {each.counts.albums} albums</span>
        {#if checkedAt(each.id)}
          <span class="cq-chip cq-chip--ok" style="align-self: flex-start;">checked {when(checkedAt(each.id) ?? '').split(',')[0]}</span>
        {:else}
          <span class="cq-chip" style="align-self: flex-start;">not checked yet</span>
        {/if}
      </button>
    {/each}
    <button type="button" class="cq-tile" style="border-style: dashed; align-items: flex-start; justify-content: center;" onclick={() => (sheet = 'add')}>
      <span class="cq-li__title">Add a library</span>
      <span class="cq-hint">A folder, what it does with the files, and the players that read it.</span>
    </button>
  </div>
</div>

{#if sheet === 'match' && library}
  <MatchSheet library={library.id} close={() => (sheet = '')} />
{:else if sheet === 'check'}
  <CheckSheet go={checkNow} close={() => (sheet = '')} />
{:else if sheet === 'add'}
  <AddLibrarySheet close={() => (sheet = '')} />
{/if}
