<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The health report inside Home (Phase 13, option A on the design canvas, version 98;
     decision 0042): one line per check with findings, folded, each opening on its albums
     and what can be done about each. What a finding offers is the health report's of
     Phase 12 (K-ByHand.dc.html, canvas version 77). -->
<script>
  import EditSheet from '../shared/EditSheet.svelte';
  import Held from '../shared/Held.svelte';
  import MatchSheet from '../shared/MatchSheet.svelte';
  import TogetherSheet from '../health/TogetherSheet.svelte';
  import UnreadableSheet from '../health/UnreadableSheet.svelte';
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';
  import { api, isOk } from '../../lib/api.js';
  import { go } from '../../lib/router.svelte.js';
  import { match } from '../../lib/matching.svelte.js';
  import { albums } from '../../lib/albums.svelte.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { lib, current, loadReport } from '../../lib/library.svelte.js';
  import { AREA } from './home.js';
  import { artists } from '../../lib/artists.svelte.js';
  import OneNameSheet from '../library/OneNameSheet.svelte';

  /** @type {{ open: Record<string, boolean> }} */
  let { open = $bindable() } = $props();

  const SHOWN = 5;
  // Then so many at a time, as damaged files can be thousands.
  const STEP = 200;
  const library = $derived(current());
  const report = $derived(lib.report);
  /** How many of a section are shown, once more were asked for. @type {Record<string, number>} */
  let cap = $state({});
  /** @param {string} section */
  const more = (section) => (cap = { ...cap, [section]: (cap[section] ?? 0) + STEP });
  /** @param {number} left */
  const moreSays = (left) => (left > STEP ? `Show ${STEP} more · ${left.toLocaleString('en-GB')} not shown yet` : `${left} more`);
  const found = $derived((report?.sections ?? []).filter((s) => s.findings.length || s.error));
  const nothing = $derived(
    (report?.sections ?? [])
      .filter((s) => !s.findings.length && !s.error)
      .map((s) => s.title.toLowerCase())
      .join(', '),
  );
  const total = $derived(found.reduce((n, s) => n + s.findings.length, 0));
  // What the check had to leave out: no albums, so apart from the checks and their count.
  const outside = $derived(report?.outside ?? []);

  // Each album finding opens it in Edit; one without MusicBrainz IDs is matched or opened in
  // Review first when that is what it waits for; one without a cover opens Edit at the
  // explorer. Albums moved since the check have no button until checked again.
  const EDITABLE = ['untagged', 'missing', 'inconsistent', 'tracks', 'unmatched', 'artwork'];
  // Home, which shows it, reads the albums, and again once a job ends.
  const known = $derived(new Map(albums.list.map((a) => [a.folder, a])));
  /** @type {{ folder: string, browse: boolean } | null} */
  let editing = $state(null);
  /** @type {string[] | null} */
  let matching = $state(null);
  /** @type {{ title: string, folders: string[] } | null} */
  let together = $state(null);
  /** @type {{ folder: string, name: string } | null} */
  let unreadable = $state(null);
  let naming = $state(/** @type {import('../../lib/artists.svelte.js').Artist | null} */ (null));

  /** @param {string} section @param {import('../../lib/library.svelte.js').Finding} f */
  function action(section, f) {
    if (section === 'ignored' && f.file) {
      const name = f.file;
      return { label: 'Flag it again', go: () => flagAgain(f.album, name) };
    }
    if (section === 'unreadable' && f.file) {
      const name = f.file;
      return { label: 'Choose', go: () => (unreadable = { folder: f.album, name }) };
    }
    if (section === 'names') {
      // One written since the report has no button until it is made again.
      const who = artists.list.find((x) => x.mbid === f.artist && x.ways);
      return who ? { label: 'Use one name', go: () => (naming = who) } : null;
    }
    if (section === 'split') {
      // A part moved since the check has no button until checked again.
      const folders = f.folders ?? [];
      if (folders.length < 2 || !folders.every((x) => known.has(x))) return null;
      const title = report?.albums[f.album]?.title ?? f.album;
      return { label: 'Put together', go: () => (together = { title, folders }) };
    }
    const a = known.get(f.album);
    if (a && ['shorter', 'formats', 'parts', 'flaws'].includes(section)) return { label: 'Open the album', go: () => ((albums.open = a.folder), go('library')) };
    if (!a || !EDITABLE.includes(section) || ['working', 'editing', 'applying'].includes(a.state ?? '')) return null;
    if (section === 'artwork') return { label: 'Add a cover', go: () => (editing = { folder: a.folder, browse: true }) };
    if (section === 'unmatched' && !a.state) return { label: 'Identify', go: () => (matching = [a.folder]) };
    // What was found for it waits in Identify, a release to use or to pick (decision 0079).
    if (section === 'unmatched' && ['sure', 'picked', 'review'].includes(a.state ?? '')) {
      return { label: 'Open Identify', go: () => go('identify') };
    }
    if (section === 'unmatched' && a.state === 'edited') {
      // What an action found for it waits in that action's sheet, on Library (0081).
      return { label: 'Open Library', go: () => go('library') };
    }
    return { label: 'Edit', go: () => (editing = { folder: a.folder, browse: false }) };
  }

  /** How many a section is about: albums, as Home counts them, where its title says so. One with
   *  two odd track numbers counted as two. @param {{ title: string, findings: import('../../lib/library.svelte.js').Finding[] }} section */
  const countOf = (section) => (section.title.startsWith('Albums') ? new Set(section.findings.map((f) => f.album)).size : section.findings.length);

  /** @param {import('../../lib/library.svelte.js').Finding} f */
  function item(f) {
    const album = report?.albums[f.album];
    if (f.title) return { title: f.title, meta: f.message };
    return {
      title: album?.title ?? f.album,
      meta: [album?.artist || 'no artist tag', f.message].join(' · '),
    };
  }

  /** @param {string} folder @param {string} name */
  async function flagAgain(folder, name) {
    if (!library) return;
    const result = await api(`/api/libraries/${library.id}/leave`, { folder, name, ignore: false });
    await loadReport();
    if (isOk(result.status)) say(`${name} is flagged again`);
    else failed(result, `${name} wasn’t flagged again`);
  }
</script>

<!-- What the check had to leave out: what needs the user first, and the bins last. -->
{#snippet apart(/** @type {import('../../lib/library.svelte.js').Outside[]} */ parts)}
  {#each parts as part (part.section)}
    {@const isOpen = !!open[part.section]}
    {@const list = part.found.slice(0, cap[part.section] ?? SHOWN)}
    <div>
      <button type="button" class="ho-fold {isOpen ? 'is-open' : ''}" id={'report-' + part.section} aria-expanded={isOpen ? 'true' : 'false'} onclick={() => (open = { ...open, [part.section]: !isOpen })}>
        <span class="ho-dot {part.section === 'bins' ? '' : 'is-warn'}"></span>
        <span class="ho-fold__title">{part.title}</span>
        <span class="cq-count cq-count--quiet">{part.found.length}</span>
        <span class="ho-fold__chev" aria-hidden="true"></span>
      </button>
      {#if isOpen}
        <div class="ho-foldbody">
          <p class="cq-hint">{part.about}</p>
          <div class="cq-list">
            {#each list as f, n (n)}
              <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">{f.name}</span><span class="cq-li__meta">{f.why}</span></div></div>
            {/each}
            {#if part.found.length > list.length}
              <div class="cq-li"><button type="button" class="cq-linkbtn cq-quiet" onclick={() => more(part.section)}>{moreSays(part.found.length - list.length)}</button></div>
            {/if}
          </div>
        </div>
      {/if}
    </div>
  {/each}
{/snippet}

<section class="cq-card" aria-label="The health report" id="report">
  <SectionLabel count={total}>The health report</SectionLabel>
  <p class="cq-hint">Every check of the last run, with what it found. Open one to see its albums and fix them.</p>
  {@render apart(outside.filter((o) => o.section !== 'bins'))}
  <div>
    {#each found as section (section.section)}
      {@const isOpen = !!open[section.section]}
      {@const list = section.findings.slice(0, cap[section.section] ?? SHOWN)}
      <button
        type="button"
        class="ho-fold {isOpen ? 'is-open' : ''}"
        id={'report-' + section.section}
        aria-expanded={isOpen ? 'true' : 'false'}
        onclick={() => (open = { ...open, [section.section]: !isOpen })}
      >
        <span class="ho-dot {AREA[section.section] ?? 'is-upkeep'}"></span>
        <span class="ho-fold__title">{section.title}</span>
        {#if section.error}<span class="cq-chip cq-chip--warn">couldn’t run</span>{:else}<span class="cq-count cq-count--quiet">{countOf(section).toLocaleString('en-GB')}</span>{/if}
        <span class="ho-fold__chev" aria-hidden="true"></span>
      </button>
      {#if isOpen}
        <div class="ho-foldbody">
          {#if section.about}<p class="cq-hint">{section.about}</p>{/if}
          {#if section.source !== 'built in'}<p class="cq-hint">From the plugin {section.source}.</p>{/if}
          {#if section.error}<p class="cq-hint cq-warn">Couldn’t run: {section.error}</p>{/if}
          <div class="cq-list">
            {#each list as f, n (n)}
              {@const shown = item(f)}
              {@const act = action(section.section, f)}
              <div class="cq-li">
                <div class="cq-li__main"><span class="cq-li__title">{shown.title}</span><span class="cq-li__meta">{shown.meta}</span></div>
                {#if act}<button type="button" class="cq-btn cq-btn--quiet" onclick={act.go}>{act.label}</button>{/if}
              </div>
            {/each}
            {#if section.findings.length > list.length}
              <div class="cq-li"><button type="button" class="cq-linkbtn cq-quiet" onclick={() => more(section.section)}>{moreSays(section.findings.length - list.length)}</button></div>
            {/if}
          </div>
        </div>
      {/if}
    {/each}
  </div>
  {#if nothing}<p class="cq-hint" style="margin: 0;">Nothing found: {nothing}.</p>{/if}
  {@render apart(outside.filter((o) => o.section === 'bins'))}
</section>

<Held of={together}>
  {#snippet children(it)}
    <TogetherSheet title={it.title} folders={it.folders} close={() => (together = null)} />
  {/snippet}
</Held>
<Held of={naming}>
  {#snippet children(who)}
    <OneNameSheet {who} close={() => (naming = null)} />
  {/snippet}
</Held>
<Held of={unreadable}>
  {#snippet children(it)}
    <UnreadableSheet folder={it.folder} name={it.name} close={() => (unreadable = null)} />
  {/snippet}
</Held>
<Held of={editing}>
  {#snippet children(at)}
    <EditSheet folder={at.folder} browse={at.browse} close={() => (editing = null)} />
  {/snippet}
</Held>
{#if library}
  <Held of={matching}>
    {#snippet children(folders)}
      <MatchSheet library={library.id} folders={folders} close={() => (matching = null)} />
    {/snippet}
  </Held>
{/if}
