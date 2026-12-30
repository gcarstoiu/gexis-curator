<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One place to act on several albums (decision 0079; design/screens/IdentLibAC.dc.html,
     canvas version 212): what the albums shown could use, after search and filter, or, while
     albums are selected, the selected ones; its heading says which. Each action takes only the
     albums that need it, and its sheet says first what it does; what it finds is written album
     by album (decision 0107). Until albums are selected it is one row, each action
     with how many albums need it; its sheet says the rest (0095). While selecting, the panel stays
     in view: under the bars on a computer, above Waiting for you on a phone. Refresh (decision
     0131) is for the whole library, or for all of the selected albums, whatever they lack. -->
<script>
  import { ACTIONS, COLOR, icon, standing } from '../../lib/actions.js';
  import { runs } from '../../lib/runs.svelte.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ albums: Album[], selecting: boolean, filtered: boolean, shown: number, allShown: boolean,
   *   ctx: import('../../lib/actions.js').Need,
   *   open: (id: string, albums: Album[], run: string) => void, toggleAll: () => void, together: () => void, done: () => void,
   *   duplicates: { says: string, short: string, off: boolean, n: number }, openDuplicates: () => void, refresh: () => void }} */
  let { albums, selecting, filtered, shown, allShown, ctx, open, toggleAll, together, done, duplicates, openDuplicates, refresh } = $props();

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n} ${n === 1 ? one : (many ?? one + 's')}`;
  const none = $derived(selecting && albums.length === 0);
  const head = $derived(
    selecting
      ? albums.length
        ? `What the ${count(albums.length, 'selected album')} could use`
        : 'Tap albums to select them'
      : `What the ${count(albums.length, 'album')}${filtered ? ' shown' : ''} could use`,
  );
  const lead = 'Each acts on the selected albums that need it. Its sheet says what it does first; from Start on, each album is written as soon as something is found for it.';
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  /** An action in a word or two, for the row: its whole sentence is its title. @param {import('../../lib/runs.svelte.js').Run | null} run @param {number} k @param {boolean} silent @param {string} wait */
  const inShort = (run, k, silent, wait) => (run ? `${run.paused ? 'paused ' : ''}${n(run.done)} of ${n(run.total)}` : wait ? (wait.startsWith('Reading') ? '…' : 'not read') : silent ? 'off' : k ? n(k) : 'done');
  const tiles = $derived(
    ACTIONS.map(([id, label]) => {
      // An action under way opens its run.
      const { run, takes, k, wait, silent, says, on } = standing(id, albums, ctx, runs());
      const off = !run && (none || !on);
      return { id, label, says: !run && none ? 'Select albums first' : says, off, k, takes, run: run?.key ?? '', short: inShort(run, k, silent, wait) };
    }),
  );
  // Those with something to do first.
  const row = $derived([...tiles.filter((t) => !t.off), ...tiles.filter((t) => t.off)]);
</script>

{#if !selecting}
  <div class="lp-row" role="group" aria-label={head}>
    <span class="lp-say">Could use</span>
    {#each row as t (t.id)}
      <button type="button" class="lp-chip {t.run ? 'is-busy' : ''}" disabled={t.off} title={t.says} aria-label="{t.label}: {t.says}" onclick={() => open(t.id, t.takes, t.run)}>
        <span class="lp-ico" style="background: {COLOR[t.id]}26;">{@html icon(t.id)}</span>{t.label}{#if t.short}<b>{t.short}</b>{/if}
      </button>
    {/each}
    <!-- Releases Library holds more than once (decision 0087), beside the actions. -->
    <button type="button" class="lp-chip" disabled={duplicates.off} title={duplicates.says} aria-label="Duplicates: {duplicates.says}" onclick={openDuplicates}>
      <span class="lp-ico" style="background: {COLOR.dupes}26;">{@html icon('dupes')}</span>Duplicates<b>{duplicates.n ? n(duplicates.n) : duplicates.short}</b>
    </button>
    <button type="button" class="lp-chip" title="Asks your sources again for what is already there" onclick={refresh}>
      <span class="lp-ico" style="background: {COLOR.refresh}26;">{@html icon('refresh')}</span>Refresh all
    </button>
  </div>
{:else}
<section class="lp-panel is-sel" aria-label={head}>
  <div class="lp-head">
    <h2 class="lp-title">{head}</h2>
    {#if selecting}
      <button type="button" class="cq-btn cq-btn--quiet" onclick={toggleAll}>{allShown ? 'Select none' : `Select all ${shown} shown`}</button>
      <button type="button" class="cq-btn cq-btn--quiet" disabled={none} onclick={together}>Edit together</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={done}>Done</button>
    {/if}
  </div>
  <p class="lp-lead">{lead}</p>
  <div class="lp-tiles">
    {#each tiles as t (t.id)}
      <button type="button" class="lp-tile {t.run ? 'is-busy' : ''}" disabled={t.off} aria-label="{t.label}: {t.says}" onclick={() => open(t.id, t.takes, t.run)}>
        <span class="lp-ico" style="background: {COLOR[t.id]}26;">{@html icon(t.id)}</span>
        <span class="lp-tt"><strong>{t.label}</strong><small>{t.says}</small></span>
        {#if selecting && !t.off && t.k}<b class="lp-n" aria-hidden="true">{t.k}</b>{/if}
      </button>
    {/each}
    <!-- Releases Library holds more than once (decision 0087), beside the actions. -->
    <button type="button" class="lp-tile" disabled={duplicates.off || none} aria-label="Duplicates: {none ? 'Select albums first' : duplicates.says}" onclick={openDuplicates}>
      <span class="lp-ico" style="background: {COLOR.dupes}26;">{@html icon('dupes')}</span>
      <span class="lp-tt"><strong>Duplicates</strong><small>{none ? 'Select albums first' : duplicates.says}</small></span>
      {#if selecting && !none && duplicates.n}<b class="lp-n" aria-hidden="true">{duplicates.n}</b>{/if}
    </button>
    <button type="button" class="lp-tile" disabled={none} aria-label="Refresh: {none ? 'Select albums first' : 'asks again for what is already there'}" onclick={refresh}>
      <span class="lp-ico" style="background: {COLOR.refresh}26;">{@html icon('refresh')}</span>
      <span class="lp-tt"><strong>Refresh</strong><small>{none ? 'Select albums first' : 'Asks again for what is there'}</small></span>
    </button>
  </div>
</section>
{/if}

<style>
  .lp-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .lp-say { margin-right: 4px; font-size: 14px; color: var(--ink-quiet); }
  .lp-chip { flex: none; display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 14px 0 7px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-size: 15px; font-weight: 700; white-space: nowrap; cursor: pointer; }
  .lp-chip b { font: 700 14px var(--font-mono); color: var(--ink-muted); }
  .lp-chip.is-busy { border-color: rgba(126, 214, 188, 0.55); }
  .lp-chip.is-busy b { color: var(--accent-lms); }
  .lp-chip:disabled { border-style: dashed; background: transparent; color: var(--ink-quiet); font-weight: 600; cursor: default; }
  .lp-chip:disabled .lp-ico { opacity: 0.5; }
  .lp-chip:disabled b { color: var(--ink-quiet); font-weight: 600; }
  .lp-chip .lp-ico { width: 30px; height: 30px; border-radius: 50%; }
  @media (hover: hover) {
    .lp-chip:not(:disabled):hover { background: var(--fill-raised); }
  }
  .lp-panel { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: var(--r-xl); border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.28); }
  .lp-panel.is-sel { position: sticky; top: 72px; z-index: 7; background: var(--bg-panel); border-color: rgba(126, 214, 188, 0.55); box-shadow: var(--lift-modal); }
  .lp-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; }
  .lp-title { margin: 0 auto 0 0; font-size: 17px; font-weight: 700; }
  .lp-head .cq-btn { min-height: 38px; padding: 0 12px; font-size: 14px; }
  .lp-lead { margin: -4px 0 0; font-size: 13px; color: var(--ink-quiet); }
  .lp-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .lp-tile { position: relative; display: flex; flex-direction: column; align-items: flex-start; gap: 8px; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; min-width: 0; }
  .lp-tile:disabled { background: transparent; border-style: dashed; cursor: default; }
  .lp-tile.is-busy { border-color: rgba(126, 214, 188, 0.45); }
  .lp-tile.is-busy small { color: var(--accent-lms); }
  .lp-tile:disabled .lp-ico { opacity: 0.5; }
  .lp-ico { flex: none; display: grid; place-items: center; width: 32px; height: 32px; border-radius: 10px; }
  .lp-ico :global(svg) { width: 18px; height: 18px; display: block; }
  .lp-tt { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .lp-tt strong { font-size: 15px; }
  .lp-tt small { font-size: 13px; color: var(--ink-quiet); }
  .lp-n { display: none; }
  .lp-panel.is-sel .lp-tiles { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; }
  .lp-panel.is-sel .lp-tile { flex-direction: row; align-items: center; gap: 8px; padding: 8px 10px; }
  .lp-panel.is-sel .lp-tt strong { font-size: 14px; }
  .lp-panel.is-sel .lp-tt small { font-size: 12px; }
  /* Five beside each other leave no room for "Duplicates" on a narrower window. */
  @media (max-width: 820px) {
    .lp-panel.is-sel .lp-tiles { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
  @media (max-width: 999px) {
    .lp-panel.is-sel { top: 136px; }
  }
  @media (max-width: 640px) {
    /* One row, read along with a finger, to the screen's edges. */
    .lp-row { flex-wrap: nowrap; overflow-x: auto; margin: 0 -16px; padding: 0 16px; scrollbar-width: none; }
    .lp-say { display: none; }
    .lp-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
    .lp-tile { padding: 12px; gap: 6px; }
    .lp-panel.is-sel { top: auto; bottom: 80px; order: 9; padding: 12px; }
    .lp-panel.is-sel .lp-lead { display: none; }
    .lp-panel.is-sel .lp-tiles { gap: 6px; }
    .lp-panel.is-sel .lp-tile { flex-direction: column; align-items: center; text-align: center; gap: 4px; padding: 6px 4px; }
    .lp-panel.is-sel .lp-tt { align-items: center; }
    .lp-panel.is-sel .lp-tt small { display: none; }
    .lp-panel.is-sel .lp-tt strong { font-size: 13px; line-height: 1.2; }
    .lp-panel.is-sel .lp-n { display: grid; place-items: center; position: absolute; top: 4px; right: 4px; min-width: 20px; height: 20px; padding: 0 5px; box-sizing: border-box; border-radius: var(--r-pill); background: var(--accent-lms); color: var(--ink-on-accent); font: 700 11px var(--font-mono); }
    .lp-head .cq-btn { min-height: 36px; padding: 0 10px; font-size: 13px; }
  }
</style>
