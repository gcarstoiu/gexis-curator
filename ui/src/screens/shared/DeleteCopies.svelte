<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Before copies are deleted from the disk, the one act the curator can't undo (decision
     0087; design/screens/Dupes3.dc.html, Delete: the warnings): each folder that goes, with
     its files and size as they are on the disk now, what it has that the kept copy lacks, the
     warnings, and a box to tick before Delete works. The service refuses it without. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { current } from '../../lib/library.svelte.js';
  import { size } from '../../lib/applying.svelte.js';
  import { andList } from '../../lib/players.svelte.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import { copies, count, deleteCopies, flagsOf, loadDuplicates, moving, named, planDeletion, silentLine, unsureLine } from '../../lib/duplicates.svelte.js';
  import { onTop } from '../../lib/onTop.js';

  /** @typedef {import('../../lib/duplicates.svelte.js').Planned} Planned */
  /** @type {{ items: import('../../lib/duplicates.svelte.js').Item[], close: () => void, started: () => void }} */
  let { items, close, started } = $props();

  let plans = $state(/** @type {Planned[] | null} */ (null));
  let fault = $state('');
  let ticked = $state(false);
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => {
    dialog?.focus();
    look();
  });

  async function look() {
    ticked = false;
    const result = await planDeletion(items);
    if (isOk(result.status)) plans = result.data.items;
    else {
      plans = [];
      fault = sentence(result, 'What deleting them takes couldn’t be read. Close this and try again.');
    }
  }

  const going = $derived((plans ?? []).filter((p) => !p.why));
  const kept = $derived((plans ?? []).filter((p) => p.why));
  const files = $derived(going.reduce((n, p) => n + p.files, 0));
  const bytes = $derived(going.reduce((n, p) => n + p.bytes, 0));
  const every = $derived(copies.releases.flatMap((r) => r.copies));
  const names = $derived(current()?.player_names ?? []);
  const locked = $derived(going.reduce((n, p) => n + p.locked.length, 0));
  const several = $derived(names.length !== 1);
  // The copies kept that have tracks which don't play, each once: said before the others go.
  const faulty = $derived([...new Map(going.filter((p) => p.keep_silent?.length).map((p) => [p.keep, p.keep_silent ?? []]))]);

  // Those with files that couldn't be read when last looked at, likewise.
  const unsure = $derived([...new Map(going.filter((p) => p.keep_unsure?.length).map((p) => [p.keep, p.keep_unsure ?? []]))]);

  /** What goes with a folder, and what of it doesn't. @param {Planned} p */
  function flags(p) {
    const mine = every.find((c) => c.folder === p.folder);
    const other = every.find((c) => c.folder === p.keep);
    const moves = p.moves.length > 0 || p.cover;
    const out = mine && other ? flagsOf(mine, other, p.lost).filter((f) => !(moves && f.cls === 'is-warn')) : [];
    if (moves) {
      const what = moving(p.moves, p.cover);
      out.push({ cls: '', text: `${p.moves.length ? what : 'Its cover'} ${p.moves.length + (p.cover ? 1 : 0) === 1 ? 'moves' : 'move'} into ${p.keep} first${p.aside.length ? `; the smaller cover there stays beside it, as ${andList(p.aside)}` : ''}` });
    }
    const own = p.own.filter((f) => !p.locked.includes(f));
    if (own.length) out.push({ cls: '', text: `${named(own)} ${own.length === 1 ? 'goes' : 'go'} with it: ${own.length === 1 ? 'it is' : 'they are'} about this copy’s own files` });
    if (p.locked.length) out.push({ cls: 'is-warn', text: `${named(p.locked)} ${p.locked.length === 1 ? 'is' : 'are'} marked read-only, so ${p.locked.length === 1 ? 'it stays' : 'they stay'}` });
    if (p.silent?.length) out.push({ cls: '', text: silentLine(p.silent) });
    if (p.unsure?.length) out.push({ cls: 'is-warn', text: unsureLine(p.unsure) });
    const broken = p.broken.filter((f) => !p.unsure?.includes(f));
    if (broken.length) out.push({ cls: 'is-warn', text: `${named(broken)} can’t be read` });
    if (p.leave.length) out.push({ cls: '', text: `${andList(p.leave)}, inside it, ${p.leave.length === 1 ? 'holds' : 'hold'} other music and ${p.leave.length === 1 ? 'stays' : 'stay'}` });
    if (p.links) out.push({ cls: '', text: `${count(p.links, 'link')} in it ${p.links === 1 ? 'goes' : 'go'}; what ${p.links === 1 ? 'it points' : 'they point'} at stays` });
    return out;
  }

  async function go() {
    if (busy || !ticked || !going.length) return;
    busy = true;
    const asked = going.map((p) => ({ folder: p.folder, keep: p.keep, move: !!items.find((i) => i.folder === p.folder)?.move, mark: p.mark }));
    const result = await deleteCopies(asked, ticked);
    busy = false;
    if (isOk(result.status)) {
      started();
      return;
    }
    fault = sentence(result, 'Nothing was deleted. Close this and look at them again.');
    await loadDuplicates(true);
    await look();
  }

  const ICONS = {
    player: '<rect x="3.5" y="5" width="17" height="12" rx="2"/><path d="M8 20.5h8M12 17v3.5"/>',
    history: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
  };
  const who = $derived(names.length ? andList(names) : 'The library’s players');
  // The kept copy has the same tracks, unless the user keeps one with fewer.
  const same = $derived(going.every((p) => !p.lost.tracks));
  const warnings = $derived([
    {
      icon: ICONS.player,
      text: `${who} no longer ${several ? 'find' : 'finds'} these files after ${several ? 'their' : 'its'} next scan. A playlist that holds one of these tracks points at a file that is gone${same ? ', though the copy kept has the same track' : ''}.`,
    },
    ...(going.some((p) => p.written) ? [{ icon: ICONS.history, text: 'Their Changes go with them: nothing written to these files can be undone afterwards.' }] : []),
    { icon: ICONS.lock, text: 'A file the curator can’t delete, read-only or in use, stays where it is, and a message names it.' },
  ]);
</script>

<button type="button" class="cq-scrim" style="z-index: 29;" aria-label="Cancel" onclick={close}></button>
<div class="cq-modal dl-modal" role="alertdialog" aria-modal="true" aria-labelledby="dl-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !busy && close()}>
  {#if plans === null}
    <h2 class="cq-h2" id="dl-title">Delete from disk?</h2>
    <p class="cq-sub" style="margin: 0;">Looking at each folder on the disk…</p>
    <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button></div>
  {:else if !going.length}
    <h2 class="cq-h2" id="dl-title">Nothing can be deleted</h2>
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    {#each kept as p (p.folder)}
      <div class="cp-gone"><span class="cq-path cp-name">{p.folder}</span><span class="cp-flags"><span class="is-warn">This copy {p.why}</span></span></div>
    {/each}
    <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button></div>
  {:else}
    <h2 class="cq-h2" id="dl-title">Delete {going.length === 1 ? 'this folder' : count(going.length, 'folder')} from disk?</h2>
    <p class="cq-sub" style="margin: -6px 0 0;">{count(files, 'file')} · {size(bytes)}. Every file in {going.length === 1 ? 'it' : 'them'} goes, not only the music{locked ? `, apart from the read-only ${locked === 1 ? 'one' : 'ones'} named below` : ''}.</p>
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cp-warnbox">
      <strong>This can’t be undone.</strong>
      <span>The curator keeps no copy of what it deletes, and an album’s Changes can’t bring it back. Only a backup can.</span>
    </div>
    {#each going as p (p.folder)}
      {@const said = flags(p)}
      <div class="cp-gone">
        <span class="cq-path cp-name">{p.folder}</span>
        <span class="cq-hint">{count(p.files, 'file')} · {size(p.bytes)} · {p.place === 'library' ? 'In Library' : 'In Identify'} · same release as {p.keep}</span>
        {#if said.length}<span class="cp-flags">{#each said as f, i (i)}<span class={f.cls}>{f.text}</span>{/each}</span>{/if}
      </div>
    {/each}
    {#each kept as p (p.folder)}
      <div class="cp-gone"><span class="cq-path cp-name">{p.folder}</span><span class="cp-flags"><span class="is-warn">Stays: this copy {p.why}</span></span></div>
    {/each}
    {#each faulty as [folder, silent] (folder)}
      <p class="dl-faulty"><strong>The copy you keep has {count(silent.length, 'track')} that {silent.length === 1 ? 'doesn’t' : 'don’t'} play:</strong> {named(silent)}{#if going.length > 1}, in <span class="cq-path">{folder}</span>{/if}.</p>
    {/each}
    {#each unsure as [folder, files] (folder)}
      <p class="dl-faulty"><strong>The copy you keep may not be whole{#if going.length > 1}, <span class="cq-path">{folder}</span>{/if}:</strong> {unsureLine(files)}.</p>
    {/each}
    <ul class="dl-list">
      {#each warnings as w, i (i)}
        <li><svg viewBox="0 0 24 24" aria-hidden="true">{@html w.icon}</svg><span>{w.text}</span></li>
      {/each}
    </ul>
    <button type="button" class="cq-checkrow dl-tick {ticked ? 'is-on' : ''}" role="checkbox" aria-checked={ticked ? 'true' : 'false'} onclick={() => (ticked = !ticked)}
      ><span class="cq-check__box"></span><span style="text-align: left;">I understand these files can’t be brought back</span></button
    >
    <div class="cq-row">
      <button type="button" class="cq-btn cp-delete" disabled={!ticked || busy} onclick={go}>Delete {count(files, 'file')}</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
    </div>
  {/if}
</div>

<style>
  .dl-modal { width: min(600px, calc(100% - 32px)); }
  .cp-warnbox { display: flex; flex-direction: column; gap: 10px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(240, 138, 126, 0.55); background: rgba(232, 120, 107, 0.08); }
  .cp-warnbox strong { color: #f08a7e; }
  .cp-gone { display: flex; flex-direction: column; gap: 2px; padding: 10px 12px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.35); }
  .cp-name { font-size: 13px; color: var(--ink); overflow-wrap: anywhere; }
  .cp-gone .cp-flags { margin-top: 4px; }
  .dl-faulty { margin: 0; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); font-size: 15px; color: var(--ink-body); overflow-wrap: anywhere; }
  .dl-faulty strong { color: var(--ink); }
  .dl-list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
  .dl-list li { display: grid; grid-template-columns: 22px minmax(0, 1fr); gap: 8px; color: var(--ink-body); font-size: 15px; }
  .dl-list svg { width: 18px; height: 18px; margin-top: 2px; fill: none; stroke: #b8c4cf; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  .dl-tick { padding-block: 8px; flex: none; }
  @media (max-width: 640px) {
    .dl-modal { top: 16px; transform: translateX(-50%); }
  }
</style>
