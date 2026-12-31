<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What one of Library's actions came to (decision 0107; design/screens/OneGo.dc.html): how
     many were written, how many it found nothing for, how many it couldn't write, and why, by
     reason. In the action's sheet, and on Jobs. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { OWNER, stayedTiles } from '../../lib/applying.svelte.js';
  import { marked } from '../../lib/paced.js';

  /** @typedef {import('../../lib/runs.svelte.js').Run} Run */
  /** @typedef {{ kind: 'failed' | 'kept' | 'without' | 'part' | 'none', why: string, n: number, subjects: string[], names: string[] }} Why */
  /** @typedef {{ written: number, without: number, kept: number, failed: number, changed: number, left: number, part?: number, songs?: number, owners?: number, stayed?: { files: number, artists: number }, unread_lists?: string[], whys: Why[] }} Came */
  /** @type {{ run: Run, busy?: boolean, again?: ((w: Why) => void) | null, show?: ((w: Why) => void) | null, came?: (found: Came) => void }} */
  let { run, busy = false, again = null, show = null, came = () => {} } = $props();

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const unit = $derived(run.action === 'artists' ? 'artist' : 'album');
  /** @param {string[]} names @param {number} of */
  const listed = (names, of) => (of <= 3 ? names.slice(0, 3).join(', ').replace(/, ([^,]*)$/, ' and $1') : `${names.slice(0, 2).join(', ')} and ${n(of - 2)} more`);

  // Read while it goes on, a few seconds apart, and once it ends.
  let found = $state(/** @type {Came | null} */ (null));
  const reading = marked(async (mark) => {
    const [id] = mark.split('|');
    const { status, data } = await api(`/api/jobs/${id}/came`);
    if (isOk(status) && String(run.job) === id) came((found = /** @type {any} */ (data)));
    return isOk(status) || status === 404;
  });
  $effect(() => reading.to(`${run.job}|${run.state}|${run.done}`, run.state === 'done'));
  $effect(() => reading.stop);
  /** What became of the files of those not written. @param {{ failed: number, changed: number | null }} f */
  const notWritten = ({ failed, changed }) => {
    if (changed == null) return '';
    if (!changed) return 'nothing of them was changed';
    return `${changed === failed ? '' : 'nothing of the others was changed; '}${n(changed)} couldn’t be put back whole`;
  };
  const tiles = $derived.by(() => {
    // Until it is read, the run's own figures; not yet what became of those not written.
    const f = found ?? { ...run, kept: 0, changed: null, left: run.total - run.done, owners: 0 };
    if (run.action === 'sort') {
      // Mixed folders: what came of each album asked for.
      const did = run.did ?? 'written';
      return [
        { n: f.written, label: f.written === 1 ? 'album' : 'albums', hint: did },
        ...(f.part ? [{ n: f.part, label: 'not whole', hint: 'some of their files stayed', warn: true }] : []),
        ...(f.failed ? [{ n: f.failed, label: f.failed === 1 ? 'album not ' + did : 'albums not ' + did, hint: '', warn: true }] : []),
        ...(f.songs ? [{ n: f.songs, label: f.songs === 1 ? 'single song' : 'single songs', hint: did }] : []),
        ...(run.state === 'going' ? [{ n: f.left, label: 'folders to come', hint: '' }] : []),
      ];
    }
    const into = /** @type {Record<string, string>} */ ({ covers: 'embedded, and cover.jpg in the folder', artists: 'into the artist’s folder', lyrics: 'in the files, and beside them', rename: 'folders and files', tags: 'in the files' });
    const none = /** @type {Record<string, string>} */ ({ covers: 'without one', lyrics: 'without new lyrics', rename: 'named so already', clean: 'without those tags', sound: 'with nothing to add', artists: 'nothing found' });
    return [
      { n: f.written, label: run.action === 'rename' ? 'renamed' : 'written', hint: into[run.action] ?? '' },
      ...(f.without ? [{ n: f.without, label: run.refresh ? 'with nothing new' : (none[run.action] ?? 'with nothing to write'), hint: '' }] : []),
      ...(f.kept ? [{ n: f.kept, label: 'kept in the curator', hint: '' }] : []),
      ...(f.failed ? [{ n: f.failed, label: 'not written', hint: notWritten(f), warn: true }] : []),
      ...(run.state === 'going' ? [{ n: f.left, label: 'to come', hint: '' }] : []),
      ...stayedTiles(found).map(({ num, label, hint }) => ({ n: num, label, hint })),
      ...(f.owners ? [{ n: f.owners, label: f.owners === 1 ? 'file changed owner' : 'files changed owner', hint: OWNER }] : []),
    ];
  });
  // Already right is nothing to list: those with a reason to act on, or to know.
  const whys = $derived((found?.whys ?? []).filter((w) => !(w.kind === 'without' && ['rename', 'clean', 'sound'].includes(run.action))));
</script>

<div class="rs-tiles">
  {#each tiles as t (t.label)}<div class="rs-tile {t.warn ? 'is-warn' : ''}"><b>{n(t.n)}</b><span>{t.label}</span>{#if t.hint}<small>{t.hint}</small>{/if}</div>{/each}
</div>
{#if whys.length}
  <div class="rs-whys">
    {#each whys as w (w.kind + w.why)}
      <div class="rs-why"><div><strong>{n(w.n)} {w.n === 1 ? unit : `${unit}s`}</strong><small>{listed(w.names, w.n)}</small></div><span>{w.why}</span>
        {#if w.kind === 'failed' && run.state === 'done' && again && run.action !== 'sort'}<button type="button" class="cq-btn cq-btn--ghost rs-small" disabled={busy} onclick={() => again(w)}>Try again</button>
        {:else if run.action !== 'artists' && run.action !== 'sort' && show}<button type="button" class="cq-btn cq-btn--ghost rs-small" onclick={() => show(w)}>Show {w.n === 1 ? 'it' : 'them'}</button>{/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .rs-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
  .rs-tile { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--r-md); background: var(--fill); }
  .rs-tile b { font: 700 22px var(--font-mono); }
  .rs-tile span { font-size: 14px; color: var(--ink-body); }
  .rs-tile small { font-size: 13px; color: var(--ink-quiet); }
  .rs-tile.is-warn b { color: var(--accent-warn); }
  .rs-whys { display: flex; flex-direction: column; border: 1px solid var(--line-strong); border-radius: var(--r-md); overflow: hidden; }
  .rs-why { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr) auto; gap: 4px 16px; align-items: center; padding: 10px 14px; border-top: 1px solid var(--line-strong); font-size: 15px; }
  .rs-why:first-child { border-top: 0; }
  .rs-why div { display: flex; flex-direction: column; min-width: 0; }
  .rs-why small { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rs-why span { overflow-wrap: anywhere; }
  .rs-small { min-height: 38px; padding: 0 12px; font-size: 14px; justify-self: end; }
  @media (max-width: 640px) {
    .rs-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .rs-why { grid-template-columns: minmax(0, 1fr); }
    .rs-small { justify-self: start; }
  }
</style>
