<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Identify's Duplicates (decision 0087; design/screens/Dupes3.dc.html, take A): a folder
     that is a release Library has already, compared with that copy; and two folders in
     Identify that are the same release, in one row, side by side as in Library's sheet. -->
<script>
  import { onMount } from 'svelte';
  import { go } from '../../lib/router.svelte.js';
  import { albums } from '../../lib/albums.svelte.js';
  import { size } from '../../lib/applying.svelte.js';
  import { besideLibrary, betterFor, chosen, copies, count, flagsOf, format, isUncompared, isUnsure, keepBoth, leaf, loadDuplicates, moving, named, pairsInIdentify, quality, trackLine, unsureLine, viewOf, writtenLine } from '../../lib/duplicates.svelte.js';
  import CopyCards from './CopyCards.svelte';
  import ListWait from './ListWait.svelte';
  import DeleteCopies from './DeleteCopies.svelte';

  /** @typedef {import('../../lib/duplicates.svelte.js').Copy} Copy */
  /** @typedef {import('../../lib/duplicates.svelte.js').Release} Release */

  let asking = $state(/** @type {import('../../lib/duplicates.svelte.js').Item[] | null} */ (null));
  let open = $state(/** @type {string | null} */ (null));
  // The first row starts open, as drawn, until the user opens or closes one.
  let touched = $state(false);
  onMount(() => {
    loadDuplicates(true);
  });

  const beside = $derived(copies.detail ? besideLibrary(copies.detail) : []);
  const pairs = $derived(copies.detail ? pairsInIdentify(copies.detail) : []);
  const first = $derived(beside.length ? beside[0].mine.folder : (pairs[0]?.release ?? null));
  const shown = $derived(touched ? open : first);
  /** @param {string} key */
  const toggle = (key) => {
    open = shown === key ? null : key;
    touched = true;
  };

  /** @param {Copy} c */
  const line = (c) => (c.disk ? `${size(c.disk.bytes)} · ${count(c.disk.files, 'file')}` : 'can’t be read now');
  /** The two copies, line by line, the better value marked. @param {Release} r @param {Copy} a @param {Copy} b */
  function compared(r, a, b) {
    const worth = (/** @type {Copy} */ x, /** @type {Copy} */ y) => x.tracks === y.tracks && !!betterFor(x, y);
    const cover = (/** @type {Copy} */ c) => c.disk?.cover ?? 0;
    const others = (/** @type {Copy} */ c) => named([...(c.disk?.extras ?? []), ...(c.disk?.own ?? [])]) || 'none';
    return [
      { label: 'Where', a: a.folder, b: b.folder, up: '' },
      { label: 'Format', a: [format(a), quality(a)].filter(Boolean).join(' · '), b: [format(b), quality(b)].filter(Boolean).join(' · '), up: worth(a, b) ? 'a' : worth(b, a) ? 'b' : '' },
      { label: 'Tracks', a: trackLine(r, a), b: trackLine(r, b), up: a.tracks > b.tracks ? 'a' : b.tracks > a.tracks ? 'b' : '' },
      ...(a.silent?.length || b.silent?.length ? [{ label: 'Don’t play', a: named(a.silent ?? []) || 'none', b: named(b.silent ?? []) || 'none', up: '' }] : []),
      { label: 'Size', a: line(a), b: line(b), up: '' },
      { label: 'Cover', a: cover(a) ? `${cover(a)} px` : 'none', b: cover(b) ? `${cover(b)} px` : 'none', up: cover(a) > cover(b) ? 'a' : cover(b) > cover(a) ? 'b' : '' },
      { label: 'Other files', a: others(a), b: others(b), up: '' },
      { label: 'Written', a: writtenLine(a), b: writtenLine(b), up: '' },
    ];
  }
  /** What a row says of the folder and the copy in Library. @param {Copy} mine @param {Copy} theirs */
  function besideNote(mine, theirs) {
    if (isUnsure([mine, theirs])) return `${theirs.folder}, in Library, is the same MusicBrainz release. Which of the two to keep isn’t suggested, as a file couldn’t be read.`;
    const lost = mine.against?.[theirs.folder];
    const nothing = !lost || (!lost.tracks && !lost.extras.length && !lost.cover);
    const better = betterFor(theirs, mine);
    const worse = betterFor(mine, theirs);
    if (worse) return `${theirs.folder}, in Library, is the same MusicBrainz release, and this folder is the better copy: ${worse}.`;
    return `${theirs.folder}, in Library, is the same MusicBrainz release, and ${better ? `the better copy: ${better}` : 'as good a copy'}.${!nothing ? '' : mine.disk?.own.length ? ` Apart from ${named(mine.disk.own)}, about this folder’s own files, it has nothing that one lacks.` : ' This folder has nothing that one lacks.'}`;
  }
  /** What a row warns of: files that couldn't be read, and what goes with the folder. @param {Copy} mine @param {Copy} theirs */
  const rowFlags = (mine, theirs) => [
    ...[mine, theirs].flatMap((c) => (c.unsure?.length ? [{ cls: 'is-warn', text: `${c === mine ? 'This folder' : 'The one in Library'}: ${unsureLine(c.unsure)}` }] : [])),
    ...(mine.against?.[theirs.folder] ? flagsOf(mine, theirs, mine.against[theirs.folder]) : []),
  ];
  /** @param {string} key */
  const moves = (key) => !chosen.stay[key];
  /** @param {Copy} mine @param {Copy} theirs */
  function movable(mine, theirs) {
    const lost = mine.against?.[theirs.folder];
    return moving(lost?.extras ?? [], !!lost?.cover);
  }
  /** Why a copy can't go in the other's favour now. @param {Copy} d @param {Copy} k */
  const held = (d, k) => (d.why ? `This copy ${d.why}` : k.unkeepable ? `This copy can’t go yet: the copy kept ${k.unkeepable}` : '');

  // Same new folder's choices (0075, 0122), as they are for two copies in Identify.
  const SAME = /** @type {Record<string, string>} */ ({
    leave: 'It is set to Leave one where it is: the better copy is the one to use, and the other stays where it is, unchanged.',
    apart: 'It is set to Keep them apart: each gets a folder of its own.',
    wait: 'It is set to Wait for you: you choose on their rows.',
  });
  /** @param {Release} r */
  function pairNote(r) {
    if (isUncompared(r.copies)) return 'These folders are the same MusicBrainz release, but the curator couldn’t compare them. Their files are as they were, and none can be deleted.';
    const view = viewOf(r);
    const keep = view.cards.find((c) => !c.instead)?.copy ?? r.copies[0];
    const best = r.copies[0];
    const others = r.copies.length > 2;
    const to = [...new Set(r.copies.map((c) => c.to?.[0] ?? ''))];
    const why = betterFor(best, r.copies[1]);
    const unsure = isUnsure(r.copies) && !view.going.length;
    const one = best.formats.join() !== r.copies[1].formats.join() ? `the ${format(best)} one` : leaf(best.folder);
    const where = to.length === 1 && to[0] ? `, so ${others ? 'all' : 'both'} would be renamed into one folder, ${to[0]}` : '';
    const choice = keep === best ? `The copy to keep is chosen for you: ${one}${why ? `, ${why}` : ''}.` : `You chose ${leaf(keep.folder)}; ${one} is the better copy${why ? `: ${why}` : ''}.`;
    if (unsure) return `${others ? 'These folders' : 'Both folders'} are identified as the same MusicBrainz release${where}. Which to keep isn’t suggested, as a file couldn’t be read. Tap the copy you want to keep.`;
    return `${others ? 'These folders' : 'Both folders'} are identified as the same MusicBrainz release${where}. ${choice} Tap ${others ? 'another' : 'the other'} copy to keep it instead.`;
  }
  /** @param {Release} r */
  function keepPair(r) {
    const how = r.copies.find((c) => c.pair?.how)?.pair?.how;
    const best = r.copies.find((c) => c.pair?.best);
    delete chosen.keep[r.release];
    keepBoth(r.release, true, how === 'leave' && best ? `${r.copies.length > 2 ? 'All' : 'Both'} stay. ${best.folder} is the one to use, and the other stays where it is, as Same new folder says.` : `${r.copies.length > 2 ? 'All' : 'Both'} stay, as Same new folder says.`);
  }
  /** @param {string} folder */
  function openInLibrary(folder) {
    albums.open = folder;
    go('library');
  }
</script>

{#if copies.detail === null && copies.failed}
  <ListWait line what="copies" path="/duplicates" failed again={() => loadDuplicates(true)} />
{:else if copies.detail === null}
  <p class="cq-hint">Looking at each folder on the disk…</p>
{:else if !beside.length && !pairs.length}
  <div class="cp-empty">No folder is a release that Library or another folder here already has.</div>
{:else}
  <div class="ic-rows">
    {#each beside as b (b.mine.folder)}
      {@const isOpen = shown === b.mine.folder}
      {@const flags = rowFlags(b.mine, b.theirs)}
      {@const why = held(b.mine, b.theirs)}
      {@const whyTheirs = held(b.theirs, b.mine)}
      {@const files = movable(b.mine, b.theirs)}
      {@const better = !isUnsure([b.mine, b.theirs]) && !!betterFor(b.mine, b.theirs)}
      <div class="ic-row {isOpen ? 'is-open' : ''}">
        <div class="ic-names">
          <span class="ic-name">{leaf(b.mine.folder)}</span>
          <span class="cq-path ic-path">{b.mine.folder}{b.mine.disk ? ` · ${count(b.mine.disk.files, 'file')}` : ''}</span>
          <span class="ic-state">Same release as an album in Library · {[b.release.title, b.release.artist, b.release.year].filter(Boolean).join(' · ')}</span>
        </div>
        <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(b.mine.folder)}>{isOpen ? 'Close' : 'Choose'}</button>
        {#if isOpen}
          <div class="ic-open">
            <p class="ic-note">{besideNote(b.mine, b.theirs)}</p>
            <div class="ic-cmp" role="table" aria-label="The two copies">
              <div class="ic-line is-head" role="row"><span role="columnheader"></span><span role="columnheader">This folder</span><span role="columnheader">In Library</span></div>
              {#each compared(b.release, b.mine, b.theirs) as l (l.label)}
                <div class="ic-line" role="row"><span role="rowheader">{l.label}</span><span role="cell" class={l.up === 'a' ? 'is-better' : ''}>{l.a}</span><span role="cell" class={l.up === 'b' ? 'is-better' : ''}>{l.b}</span></div>
              {/each}
            </div>
            {#if why}
              <span class="cp-flags"><span class="is-warn">{why}</span></span>
            {:else if flags.length}
              <span class="cp-flags">{#each flags as f, i (i)}<span class={f.cls}>{f.text}</span>{/each}</span>
            {/if}
            {#if files && !why}
              <button type="button" class="cq-checkrow cq-checkrow--plain {moves(b.mine.folder) ? 'is-on' : ''}" style="align-self: flex-start;" role="checkbox" aria-checked={moves(b.mine.folder) ? 'true' : 'false'} onclick={() => (chosen.stay[b.mine.folder] = moves(b.mine.folder))}
                ><span class="cq-check__box"></span><span style="text-align: left;">Move {files} into the copy kept first</span></button
              >
            {/if}
            <div class="cq-row">
              <button type="button" class="cq-btn cp-ask" disabled={!!why} onclick={() => (asking = [{ folder: b.mine.folder, keep: b.theirs.folder, move: moves(b.mine.folder) }])}>Delete this folder…</button>
              {#if better}
                <button type="button" class="cq-btn cp-ask" disabled={!!whyTheirs} onclick={() => (asking = [{ folder: b.theirs.folder, keep: b.mine.folder, move: true }])}>Delete the one in Library…</button>
              {/if}
              <button type="button" class="cq-btn cq-btn--quiet" onclick={() => keepBoth(b.release.release, true, 'Both stay. This folder no longer counts as to do.')}>Keep both</button>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => openInLibrary(b.theirs.folder)}>Open in Library</button>
            </div>
            <p class="cq-hint" style="margin: 0;">Keep both: this folder stays as it is and no longer counts as to do. Delete asks first, and says what goes.</p>
          </div>
        {/if}
      </div>
    {/each}
    {#each pairs as r (r.release)}
      {@const isOpen = shown === r.release}
      {@const view = viewOf(r)}
      <div class="ic-row {isOpen ? 'is-open' : ''}">
        <div class="ic-names">
          <span class="ic-name">{r.title} · {r.copies.length} folders</span>
          <span class="cq-path ic-path">{r.copies.map((c) => c.folder).join(' · ')}</span>
          <span class="ic-state">{r.copies.length === 2 ? 'Both' : 'All'} in Identify, the same release · {[r.artist, r.title, r.year].filter(Boolean).join(' · ')}</span>
        </div>
        <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(r.release)}>{isOpen ? 'Close' : 'Choose'}</button>
        {#if isOpen}
          <div class="ic-open">
            <p class="ic-note">{pairNote(r)}</p>
            <CopyCards release={r} places={true} />
            <div class="cq-row">
              <button type="button" class="cq-btn cp-ask" disabled={!view.items.length} onclick={() => (asking = view.items)}>Delete the {view.items.length > 1 ? 'copies' : 'copy'} not kept…</button>
              <button type="button" class="cq-btn cq-btn--quiet" onclick={() => keepPair(r)}>{r.copies.length === 2 ? 'Keep both' : `Keep all ${r.copies.length}`}</button>
            </div>
            <p class="cq-hint" style="margin: 0;">
              Delete asks first, and says what goes; the copy kept stays in Identify, ready for Use. {r.copies.length === 2 ? 'Keep both' : 'Keep all'}: Same new folder, in the library’s profile, says what happens to them.
              {SAME[r.copies.find((c) => c.pair?.how)?.pair?.how ?? ''] ?? ''}
            </p>
          </div>
        {/if}
      </div>
    {/each}
  </div>
{/if}
{#if asking}
  <DeleteCopies items={asking} close={() => (asking = null)} started={() => (asking = null)} />
{/if}

<style>
  .ic-rows { border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); overflow: hidden; }
  .ic-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px 16px; align-items: center; padding: 14px 16px; border-bottom: 1px solid var(--line); }
  .ic-row:last-child { border-bottom: 0; }
  .ic-row.is-open { background: var(--fill-raised); }
  .ic-names { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .ic-name { font-weight: 700; color: var(--ink); overflow-wrap: anywhere; }
  .ic-path { font-size: 13px; overflow-wrap: anywhere; }
  .ic-state { font-size: 14px; color: var(--accent-warn); overflow-wrap: anywhere; }
  .ic-open { grid-column: 1 / -1; min-width: 0; display: flex; flex-direction: column; gap: 14px; padding-top: 8px; }
  .ic-note { margin: 0; color: var(--ink-body); max-width: 70ch; overflow-wrap: anywhere; }
  .ic-cmp { display: flex; flex-direction: column; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); font-size: 14px; }
  .ic-line { display: grid; grid-template-columns: 9em minmax(0, 1fr) minmax(0, 1fr); gap: 12px; padding: 9px 12px; border-bottom: 1px solid var(--line); color: var(--ink-body); }
  .ic-line:last-child { border-bottom: 0; }
  .ic-line > span { min-width: 0; overflow-wrap: anywhere; }
  .ic-line > span:first-child { color: var(--ink-quiet); }
  .ic-line.is-head > span { font: 600 12px var(--font-mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--ink-quiet); }
  .ic-line .is-better { color: var(--accent-lms); font-weight: 600; }
  @media (max-width: 640px) {
    .ic-line { grid-template-columns: 5.5em minmax(0, 1fr) minmax(0, 1fr); gap: 8px; }
  }
</style>
