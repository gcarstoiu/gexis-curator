<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The health report inside Home (Phase 13, option A on the design canvas, version 98;
     decision 0042): one line per check with findings, folded, each opening on its albums
     and what can be done about each. What a finding offers is the health report's of
     Phase 12 (K-ByHand.dc.html, canvas version 77). -->
<script>
  import EditSheet from '../shared/EditSheet.svelte';
  import MatchSheet from '../shared/MatchSheet.svelte';
  import TogetherSheet from '../health/TogetherSheet.svelte';
  import UnreadableSheet from '../health/UnreadableSheet.svelte';
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';
  import { api, isOk } from '../../lib/api.js';
  import { untrack } from 'svelte';
  import { go } from '../../lib/router.svelte.js';
  import { match } from '../../lib/matching.svelte.js';
  import { albums, loadAlbums } from '../../lib/albums.svelte.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { lib, current, loadReport } from '../../lib/library.svelte.js';
  import { AREA } from './home.js';

  /** @type {{ open: Record<string, boolean> }} */
  let { open = $bindable() } = $props();

  const SHOWN = 5;
  const library = $derived(current());
  const report = $derived(lib.report);
  /** @type {Record<string, boolean>} */
  let all = $state({});
  const found = $derived((report?.sections ?? []).filter((s) => s.findings.length || s.error));
  const nothing = $derived(
    (report?.sections ?? [])
      .filter((s) => !s.findings.length && !s.error)
      .map((s) => s.title.toLowerCase())
      .join(', '),
  );
  const total = $derived(found.reduce((n, s) => n + s.findings.length, 0));

  // Each album finding opens it in Edit; one without MusicBrainz IDs is matched or opened in
  // Review first when that is what it waits for; one without a cover opens Edit at the
  // explorer. Albums moved since the check have no button until checked again.
  const EDITABLE = ['untagged', 'missing', 'inconsistent', 'tracks', 'unmatched', 'artwork'];
  // Again once the library is known (a page opened directly mounts before it), and after
  // each check, whose report names the albums.
  $effect(() => {
    void library?.id;
    void report?.id;
    untrack(loadAlbums);
  });
  const known = $derived(new Map(albums.list.map((a) => [a.folder, a])));
  /** @type {{ folder: string, browse: boolean } | null} */
  let editing = $state(null);
  /** @type {string[] | null} */
  let matching = $state(null);
  /** @type {{ title: string, folders: string[] } | null} */
  let together = $state(null);
  /** @type {{ folder: string, name: string, why: string } | null} */
  let unreadable = $state(null);

  /** @param {string} section @param {import('../../lib/library.svelte.js').Finding} f */
  function action(section, f) {
    if (section === 'ignored' && f.file) {
      const name = f.file;
      return { label: 'Flag it again', go: () => flagAgain(f.album, name) };
    }
    if (section === 'unreadable' && f.file) {
      const name = f.file;
      // The reader's own words, without its error's name and the file's path.
      const why = f.message.slice(f.message.lastIndexOf(': ') + 2).trim();
      return { label: 'Choose', go: () => (unreadable = { folder: f.album, name, why: `It couldn’t be read: ${why}.` }) };
    }
    if (section === 'split') {
      // A clean copy puts the parts together itself (the section says so); a part moved
      // since the check has no button until checked again.
      const folders = f.folders ?? [];
      if (library?.mode === 'copy' || folders.length < 2 || !folders.every((x) => known.has(x))) return null;
      const title = report?.albums[f.album]?.title ?? f.album;
      return { label: 'Put together', go: () => (together = { title, folders }) };
    }
    const a = known.get(f.album);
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

  /** @param {import('../../lib/library.svelte.js').Finding} f */
  function item(f) {
    const album = report?.albums[f.album];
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

<section class="cq-card" aria-label="The health report" id="report">
  <SectionLabel count={total}>The health report</SectionLabel>
  <p class="cq-hint">Every check of the last run, with what it found. Open one to see its albums and fix them.</p>
  <div>
    {#each found as section (section.section)}
      {@const isOpen = !!open[section.section]}
      {@const list = all[section.section] ? section.findings : section.findings.slice(0, SHOWN)}
      <button
        type="button"
        class="ho-fold {isOpen ? 'is-open' : ''}"
        id={'report-' + section.section}
        aria-expanded={isOpen ? 'true' : 'false'}
        onclick={() => (open = { ...open, [section.section]: !isOpen })}
      >
        <span class="ho-dot {AREA[section.section] ?? 'is-upkeep'}"></span>
        <span class="ho-fold__title">{section.title}</span>
        {#if section.error}<span class="cq-chip cq-chip--warn">couldn’t run</span>{:else}<span class="cq-count cq-count--quiet">{section.findings.length}</span>{/if}
        <span class="ho-fold__chev" aria-hidden="true"></span>
      </button>
      {#if isOpen}
        <div class="ho-foldbody">
          {#if section.about}<p class="cq-hint">{section.about}</p>{/if}
          {#if section.section === 'split' && library?.mode === 'copy'}<p class="cq-hint">This library builds a clean copy, whose originals are never moved: matched to the same release, the parts land in one folder of the copy.</p>{/if}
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
              <div class="cq-li"><button type="button" class="cq-linkbtn cq-quiet" onclick={() => (all = { ...all, [section.section]: true })}>{section.findings.length - list.length} more</button></div>
            {/if}
          </div>
        </div>
      {/if}
    {/each}
  </div>
  {#if nothing}<p class="cq-hint" style="margin: 0;">Nothing found: {nothing}.</p>{/if}
</section>

{#if together}
  <TogetherSheet title={together.title} folders={together.folders} close={() => (together = null)} />
{/if}
{#if unreadable}
  <UnreadableSheet folder={unreadable.folder} name={unreadable.name} why={unreadable.why} close={() => (unreadable = null)} />
{/if}
{#if editing}
  <EditSheet folder={editing.folder} browse={editing.browse} close={() => (editing = null)} />
{/if}
{#if matching && library}
  <MatchSheet library={library.id} folders={matching} close={() => (matching = null)} />
{/if}
