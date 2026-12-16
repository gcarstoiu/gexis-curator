<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Health.dc.html (canvas version 51): the page is built from
     the latest report, a tile per figure and a card per check with findings, a
     plugin's check included. Comparing with the state before an apply comes with
     applying (Phase 6); title tags that name another track, with fingerprints
     (Phase 5). -->
<script>
  import CheckSheet from './shared/CheckSheet.svelte';
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { say } from '../lib/toast.svelte.js';
  import { lib, latestCheck, progress, checkLibrary, when } from '../lib/library.svelte.js';

  const SHOWN = 3;
  const library = $derived(lib.libraries[0] ?? null);
  const report = $derived(lib.report);
  const previous = $derived(lib.previous);
  const check = $derived(latestCheck());
  const now = $derived(progress());
  /** @type {Record<string, boolean>} */
  let open = $state({});

  /** @param {string} key */
  function delta(key) {
    if (!previous) return 'first check';
    const change = (report?.summary[key] ?? 0) - (previous.summary[key] ?? 0);
    if (!change) return 'unchanged since the last check';
    return `${change > 0 ? '+' : '−'}${Math.abs(change)} since the last check`;
  }

  const tiles = $derived(
    report
      ? [
          { key: 'complete', of: `of ${report.summary.albums}`, label: 'albums with title, artist, album and track number on every file' },
          { key: 'matched', of: `of ${report.summary.albums}`, label: 'albums carrying MusicBrainz IDs' },
          { key: 'untagged', of: `of ${report.summary.albums}`, label: 'albums without any tags' },
          { key: 'no_cover', of: `of ${report.summary.albums}`, label: 'albums without a front cover' },
          { key: 'split', of: 'albums', label: 'split across folders' },
        ].map((t) => ({ ...t, num: report.summary[t.key], delta: delta(t.key) }))
      : [],
  );
  const found = $derived((report?.sections ?? []).filter((s) => s.findings.length || s.error));
  const nothing = $derived(
    (report?.sections ?? [])
      .filter((s) => !s.findings.length && !s.error)
      .map((s) => s.title.toLowerCase())
      .join(', '),
  );

  /** @param {import('../lib/library.svelte.js').Finding} f */
  function item(f) {
    const album = report?.albums[f.album];
    return {
      title: album?.title ?? f.album,
      meta: [album?.artist || 'no artist tag', f.message].join(' · '),
    };
  }

  let asking = $state(false);
  async function checkNow() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Library health</h1>
      <p class="cq-sub">
        {#if now?.running || now?.state === 'paused'}
          {library?.name} · checking now · nothing is changed
        {:else if report}
          {library?.name} · read from the files, nothing changed · checked {when(check?.finished ?? report.created)} · {report.summary.files} files
        {:else}
          {library?.name} · not checked yet
        {/if}
      </p>
    </div>
    <div class="cq-row">
      {#if report}
        <button type="button" class="cq-btn cq-btn--quiet" disabled={!!check?.active} onclick={() => (asking = true)}>Check again</button>
      {/if}
    </div>
  </div>

  {#if now && now.state !== 'finished'}
    <div class="cq-card" style="gap: 10px;">
      <div class="cq-row" style="justify-content: space-between;"><strong>Checking the library</strong><span class="cq-chip {now.chip}">{now.state}</span></div>
      <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
      <span class="cq-quiet">{now.sub}</span>
    </div>
  {:else if !report}
    <div class="cq-card" style="gap: 14px; align-items: flex-start;">
      <h2 class="cq-h2">Not checked yet</h2>
      <p class="cq-sub" style="margin: 0;">A check reads every file’s tags and covers, and changes nothing. The report shows what is missing, what disagrees and what is split.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (asking = true)}>Check the library</button>
    </div>
  {/if}

  {#if report}
    <div class="cq-grid">
      {#each tiles as t (t.key)}
        <div class="cq-tile">
          <span class="cq-tile__num">{t.num}<span class="cq-quiet" style="font-size: 16px;">{' ' + t.of}</span></span>
          <span class="cq-tile__label">{t.label}</span>
          <span class="cq-hint">{t.delta}</span>
        </div>
      {/each}
    </div>

    <div class="cq-grid2">
      {#each found as section (section.section)}
        {@const all = open[section.section]}
        {@const list = all ? section.findings : section.findings.slice(0, SHOWN)}
        <section class="cq-card" aria-label={section.title}>
          <SectionLabel count={section.findings.length}>{section.title}</SectionLabel>
          {#if section.about}<p class="cq-hint">{section.about}</p>{/if}
          {#if section.source !== 'built in'}<p class="cq-hint">From the plugin {section.source}.</p>{/if}
          {#if section.error}<p class="cq-hint cq-warn">Couldn’t run: {section.error}</p>{/if}
          <div class="cq-list">
            {#each list as f, n (n)}
              {@const shown = item(f)}
              <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">{shown.title}</span><span class="cq-li__meta">{shown.meta}</span></div></div>
            {/each}
            {#if section.findings.length > list.length}
              <div class="cq-li"><button type="button" class="cq-linkbtn cq-quiet" onclick={() => (open = { ...open, [section.section]: true })}>{section.findings.length - list.length} more</button></div>
            {/if}
          </div>
        </section>
      {/each}
    </div>
    {#if nothing}<p class="cq-hint" style="margin: 0;">Nothing found: {nothing}.</p>{/if}
  {/if}
</div>

{#if asking}
  <CheckSheet go={checkNow} close={() => (asking = false)} />
{/if}
