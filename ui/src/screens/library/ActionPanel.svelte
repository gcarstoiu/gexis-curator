<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One place to act on several albums (decision 0079; design/screens/IdentLibAC.dc.html,
     canvas version 212): what the albums shown could use, after search and filter, or, while
     albums are selected, the selected ones; its heading says which. Each action takes only the
     albums that need it, and its sheet says first what it does; what it finds waits in the
     sheet that started it (decision 0081). While selecting, the panel stays in view: under the bars on a computer, above
     Waiting for you on a phone, with a count on each action. -->
<script>
  import { ACTIONS, COLOR, icon, standing } from '../../lib/actions.js';
  import { runs } from '../../lib/runs.svelte.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ albums: Album[], selecting: boolean, filtered: boolean, shown: number, allShown: boolean,
   *   ctx: { template?: string | null, lyricsOn: boolean, picture: (name: string) => string },
   *   open: (id: string, albums: Album[], run: string) => void, toggleAll: () => void, together: () => void, done: () => void,
   *   duplicates: { says: string, off: boolean, n: number }, openDuplicates: () => void }} */
  let { albums, selecting, filtered, shown, allShown, ctx, open, toggleAll, together, done, duplicates, openDuplicates } = $props();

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
  const lead = $derived(
    selecting
      ? 'Each acts on the selected albums that need it. What it finds shows in its sheet, and nothing is written until you say Write.'
      : `Each acts on the albums ${filtered ? 'shown' : 'here'} that need it. What it finds shows in its sheet, and nothing is written until you say Write. To act on a few, select them; on one, open it.`,
  );
  const tiles = $derived(
    ACTIONS.map(([id, label]) => {
      // An action that runs, or whose finds wait to be written, opens that run (0081).
      // Albums it leaves out for now are said, with why (rc.21 findings).
      const { run, takes, k, says, more, on } = standing(id, albums, ctx, runs());
      const off = !run && (none || !on);
      return { id, label, says: !run && none ? 'Select albums first' : says, more: none ? '' : more, off, k: k || takes.length, takes, run: run?.key ?? '' };
    }),
  );
</script>

<section class="lp-panel {selecting ? 'is-sel' : ''}" aria-label={head}>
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
      <button type="button" class="lp-tile {t.run ? 'is-busy' : ''}" disabled={t.off} aria-label="{t.label}: {t.says}{t.more ? `, ${t.more}` : ''}" onclick={() => open(t.id, t.takes, t.run)}>
        <span class="lp-ico" style="background: {COLOR[t.id]}26;">{@html icon(t.id)}</span>
        <span class="lp-tt"><strong>{t.label}</strong><small>{t.says}</small>{#if t.more}<small class="lp-more">{t.more}</small>{/if}</span>
        {#if selecting && !t.off}<b class="lp-n" aria-hidden="true">{t.k}</b>{/if}
      </button>
    {/each}
    <!-- Releases Library holds more than once (decision 0087), beside the actions. -->
    <button type="button" class="lp-tile" disabled={duplicates.off || none} aria-label="Duplicates: {none ? 'Select albums first' : duplicates.says}" onclick={openDuplicates}>
      <span class="lp-ico" style="background: {COLOR.dupes}26;">{@html icon('dupes')}</span>
      <span class="lp-tt"><strong>Duplicates</strong><small>{none ? 'Select albums first' : duplicates.says}</small></span>
      {#if selecting && !none && duplicates.n}<b class="lp-n" aria-hidden="true">{duplicates.n}</b>{/if}
    </button>
  </div>
</section>

<style>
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
  .lp-tt small.lp-more { color: var(--accent-warn); }
  .lp-n { display: none; }
  .lp-panel.is-sel .lp-tiles { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; }
  .lp-panel.is-sel .lp-tile { flex-direction: row; align-items: center; gap: 8px; padding: 8px 10px; }
  .lp-panel.is-sel .lp-tt strong { font-size: 14px; }
  .lp-panel.is-sel .lp-tt small { font-size: 12px; }
  /* Seven beside each other leave no room for "Duplicates" on a narrower window. */
  @media (max-width: 1500px) {
    .lp-panel.is-sel .lp-tiles { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  }
  @media (max-width: 999px) {
    .lp-panel.is-sel { top: 136px; }
  }
  @media (max-width: 640px) {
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
