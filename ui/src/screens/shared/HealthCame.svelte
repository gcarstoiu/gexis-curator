<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a health check came to (decision 0113; R30-healthdone.dc.html on the canvas): how many
     albums play from beginning to end, and each file that doesn't, with why. In the action's
     sheet, on an album's own, and on Jobs. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import { marked } from '../../lib/paced.js';
  import { endedMark } from '../../lib/library.svelte.js';
  import QuarantineSheet from './QuarantineSheet.svelte';
  import SilentRows from './SilentRows.svelte';

  /** @typedef {import('../../lib/runs.svelte.js').Run} Run */
  /** @typedef {import('./SilentRows.svelte').Silent} Silent */
  /** one: a single album's, which needs no count. show: the albums, on Library.
   * @type {{ run: Run, library: number, one?: boolean, show?: ((folders: string[]) => void) | null }} */
  let { run, library, one = false, show = null } = $props();

  let found = $state.raw(/** @type {{ files: Silent[], small: number, few: Silent[], to: string, how: 'copy' | 'move', root: string } | null} */ (null));
  let fault = $state('');
  let putting = $state(false);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const count = (/** @type {number} */ x, /** @type {string} */ what) => `${n(x)} ${x === 1 ? what : what + 's'}`;

  // Read while it goes on, a few seconds apart, once something doesn't play, and as it ends;
  // and again once files were written, as those put in quarantine are.
  const written = $derived(endedMark((j) => ['apply', 'undo'].includes(j.kind)));
  const reading = marked(async (mark) => {
    const result = await api(`/api/libraries/${library}/unreadable?job=${mark.split('|')[0]}`);
    if (isOk(result.status)) found = /** @type {any} */ (result.data);
    fault = isOk(result.status) ? '' : sentence(result, 'The files that don’t play couldn’t be listed.');
    return isOk(result.status) || result.status === 404;
  });
  $effect(() => {
    if (run.failed || run.hurt || run.state === 'done') reading.to(`${run.job}|${run.state}|${run.failed}|${run.hurt}|${written}`, run.state === 'done');
  });
  $effect(() => reading.stop);
  const files = $derived((found?.files ?? []).filter((f) => !f.plays));
  // Those that play though they are damaged (decision 0124): how many, and the first of them,
  // as they can be thousands.
  const small = $derived(found?.small ?? 0);
  const folders = $derived([...new Set(files.map((f) => f.folder))]);
  const tiles = $derived([
    { n: run.written, label: run.written === 1 ? 'is whole' : 'are whole', hint: '' },
    ...(run.hurt ? [{ n: run.hurt, label: run.hurt === 1 ? 'is damaged, but plays' : 'are damaged, but play', hint: run.state === 'done' && small ? count(small, 'file') : '', warn: true }] : []),
    ...(run.failed ? [{ n: run.failed, label: run.failed === 1 ? 'has files that don’t play' : 'have files that don’t play', hint: run.state === 'done' && files.length ? count(files.length, 'file') : '', warn: true }] : []),
    ...(run.without ? [{ n: run.without, label: 'gone or renamed since', hint: '' }] : []),
    ...(run.state === 'going' ? [{ n: run.total - run.done, label: 'to come', hint: '' }] : []),
  ]);
</script>

{#if !one}
  <div class="hc-tiles">
    {#each tiles as t (t.label)}<div class="hc-tile {t.warn ? 'is-warn' : ''}"><b>{n(t.n)}</b><span>{t.label}</span>{#if t.hint}<small>{t.hint}</small>{/if}</div>{/each}
  </div>
{/if}
{#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
{#if files.length}
  <SilentRows {files} first={20} />
  <p class="cq-hint" style="margin: 0;">{files.length === 1 ? 'It stays on Home, under The health report, until it plays or you say to leave it.' : 'They stay on Home, under The health report, until they play or you say to leave them.'}</p>
  {#if run.state === 'done'}
    <div class="cq-row">
      {#if show && !one}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => show(folders)}>Show the {count(folders.length, 'album').replace(/^1 /, '')}</button>{/if}
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (putting = true)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button>
    </div>
  {/if}
{/if}
{#if found && small}
  <p class="cq-sub" style="margin: 0;"><strong>{small === 1 ? 'One file plays, but is damaged.' : `${n(small)} files play, but are damaged.`}</strong> That can’t be repaired; a new copy from the original source would be whole. {small === 1 ? 'It is' : 'They are'} listed in the health report.</p>
  <SilentRows files={found.few} first={10} />
{/if}
{#if putting && found}
  <QuarantineSheet {library} {files} to={found.to} how={found.how} root={found.root} close={() => (putting = false)} />
{/if}

<style>
  .hc-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }
  .hc-tile { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--r-md); background: var(--fill); }
  .hc-tile b { font: 700 22px var(--font-mono); }
  .hc-tile span { font-size: 14px; color: var(--ink-body); }
  .hc-tile small { font-size: 13px; color: var(--ink-quiet); }
  .hc-tile.is-warn b { color: var(--accent-warn); }
  @media (max-width: 640px) {
    .hc-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
</style>
