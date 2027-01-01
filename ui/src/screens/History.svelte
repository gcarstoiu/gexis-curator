<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- History (the drawing of 1 January 2027): every action taken on the library shown, by day,
     newest first, each with its Undo for all of it or for one album, or why there is none.
     An Undo asks first (history/UndoSheet.svelte). It is read again as jobs end. -->
<script>
  import { tick, untrack } from 'svelte';
  import ListWait from './shared/ListWait.svelte';
  import EmptyNotice from './shared/EmptyNotice.svelte';
  import UndoSheet from './history/UndoSheet.svelte';
  import Artwork from '../lib/ds/Artwork.svelte';
  import { lib, shownLibrary } from '../lib/library.svelte.js';
  import { down } from '../lib/live.svelte.js';
  import { icon, PATHS } from '../lib/actions.js';
  import {
    history, readHistory, readOlder, openRow, closeRow, moreItems, undoAction, pressKey, progressOf,
    clockOf, dayName, whenSaid,
  } from '../lib/history.svelte.js';

  /** @typedef {import('../lib/history.svelte.js').Action} Action */
  /** @typedef {import('../lib/history.svelte.js').Item} Item */

  const lid = $derived(shownLibrary()?.id ?? null);
  // What is shown is of the library shown: another one's answer, or what was read before it, is not.
  const mine = $derived(history.library === lid);
  const actions = $derived(mine ? history.actions : []);
  const phase = $derived(mine ? history.phase : 'reading');

  // Read again whenever a job ends or an Undo starts, as the library shown changes, and once the curator is back.
  const ended = $derived(lib.facts.ended.finished + lib.facts.ended.cancelled);
  const undoing = $derived(
    lib.jobs
      .filter((j) => j.kind === 'undo' && ['queued', 'running', 'paused'].includes(j.state))
      .map((j) => j.id)
      .join(),
  );
  $effect(() => {
    void [ended, undoing, down.back];
    const id = lid;
    if (id !== null) untrack(() => readHistory(id));
  });

  /** The heading of each day, and its rows. */
  const days = $derived.by(() => {
    const out = /** @type {{ name: string, list: Action[] }[]} */ ([]);
    for (const a of actions) {
      const name = dayName(a.at);
      if (out.at(-1)?.name === name) out.at(-1)?.list.push(a);
      else out.push({ name, list: [a] });
    }
    return out;
  });

  /** The icon the service names, as the app draws it. */
  const ICONS = /** @type {Record<string, string>} */ ({ names: 'artists', aside: 'clean', tags: 'identify', sort: 'identify', changes: 'apply', models: 'sound' });
  /** @param {string} id */
  const iconOf = (id) => icon(id in PATHS ? id : (ICONS[id] ?? 'apply'));

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');

  /** What asks, and of what: a whole row or one of its albums. @type {{ job: number, title: string, path: string, key?: string, what: string } | null} */
  let asking = $state(null);
  /** @param {Action} a @param {Item} [item] */
  function ask(a, item) {
    const path = `/api/history/${a.id}/undo${item ? `?${new URLSearchParams({ key: item.key })}` : ''}`;
    asking = { job: a.id, key: item?.key, path, what: item ? `${a.act}, for ${item.title}` : a.title, title: item ? `Undo “${a.act}” for ${item.title}?` : `Undo “${a.title}”?` };
  }

  /** Whether an Undo of this row is under way, or was pressed and isn't yet seen to be. @param {Action} a */
  const busy = (a) => a.undoing.length > 0 || history.pressed.includes(pressKey(a.id));
  /** @param {Action} a @param {Item} item */
  const itemBusy = (a, item) => item.undoing || history.pressed.some((p) => p === pressKey(a.id) || p === pressKey(a.id, item.key));

  /** @param {Action} a */
  async function toggle(a) {
    if (history.items[a.id]) closeRow(a.id);
    else await openRow(a.id);
  }

  async function older() {
    const had = history.actions.length;
    await readOlder();
    await tick();
    const first = history.actions[had];
    if (first) document.getElementById(`h-${first.id}`)?.focus({ preventScroll: true });
  }
</script>

<div class="cq-page" style="max-width: 1040px;">
  <h1 class="cq-h1">History</h1>
  <EmptyNotice />

  {#if phase !== 'read' && !actions.length}
    <ListWait what="history" path="/api/history" failed={phase === 'failed'} again={() => lid !== null && readHistory(lid)} />
  {:else if !actions.length}
    <section class="cq-card">
      <h2 class="cq-h2">Nothing has been done here yet.</h2>
      <p class="cq-hint" style="margin: 0;">What is written, copied, moved or looked up shows here, with its Undo.</p>
    </section>
  {:else}
    {#each days as day (day.name)}
      <section class="hs-day" aria-label={day.name}>
        <h2 class="hs-h">{day.name}</h2>
        <div class="hs-list">
          {#each day.list as a (a.id)}
            {@const items = history.items[a.id]}
            {@const on = !!items}
            {@const gone = a.can === 0 && a.undone > 0}
            {@const going = busy(a)}
            {@const progress = progressOf(a.undoing)}
            <div class="hs-act {gone ? 'is-gone' : ''}" id="h-{a.id}" tabindex="-1">
              <div class="hs-row">
                {#snippet text()}
                  <time datetime={a.at}>{clockOf(a.at)}</time>
                  <span class="hs-ic">{@html iconOf(a.icon)}</span>
                  <span>
                    <b>{a.title}</b>
                    <small><span class="hs-at">{clockOf(a.at)} ·{' '}</span>{going ? (progress.total && progress.albums ? `Undoing, ${n(progress.done)} of ${n(progress.total)}` : 'Undoing…') : a.line}</small>
                    {#if going && progress.total}<span class="hs-bar" aria-hidden="true"><i style="width: {(100 * progress.done) / progress.total}%;"></i></span>{/if}
                  </span>
                {/snippet}
                {#if a.opens}
                  <button type="button" class="hs-sum" aria-expanded={on ? 'true' : 'false'} onclick={() => toggle(a)}>{@render text()}<i class="hs-chev"></i></button>
                {:else}
                  <div class="hs-sum">{@render text()}<i></i></div>
                {/if}
                {#if going}
                  <!-- Its progress is in the line beside. -->
                {:else if a.why}
                  <span class="hs-state">{a.why}</span>
                {:else if gone}
                  <span class="hs-state">Undone {a.undone_at ? whenSaid(a.undone_at) : ''}</span>
                {:else if a.can > 0}
                  <button type="button" class="cq-btn cq-btn--quiet" aria-label="Undo: {a.title}" onclick={() => ask(a)}>Undo</button>
                {/if}
              </div>
              {#if on && items}
                <ul class="hs-in" aria-label="{a.title}, one by one">
                  {#each items.items as item (item.key)}
                    {@const off = !!item.undone_at || (!item.can && !!item.why)}
                    <li>
                      <span class={off ? 'is-off' : ''}><Artwork src={item.cover} size="44px" radius="8px" note={null} lift={false} /></span>
                      <span class={off ? 'is-off' : ''}><b>{item.title}</b>{#if item.artist}<small>{item.artist}</small>{/if}{#if item.note}<small class="hs-note">Not undone: {item.note}</small>{/if}</span>
                      {#if item.can}
                        <button type="button" class="cq-btn cq-btn--quiet" aria-label="Undo for {item.title}" disabled={itemBusy(a, item)} onclick={() => ask(a, item)}>Undo</button>
                      {:else if item.undone_at}
                        <span class="hs-state">Undone {whenSaid(item.undone_at)}</span>
                      {:else if item.why}
                        <span class="hs-state">{item.why}</span>
                      {/if}
                    </li>
                  {/each}
                </ul>
                {#if items.phase === 'reading'}
                  <div class="hs-more"><ListWait what="albums" line /></div>
                {:else if items.phase === 'failed'}
                  <div class="hs-more"><ListWait what="albums" line failed again={() => openRow(a.id)} path="/api/history/{a.id}" /></div>
                {:else if items.items.length < items.total}
                  <div class="hs-more"><button type="button" class="cq-btn cq-btn--ghost" disabled={items.more} onclick={() => moreItems(a.id)}>{items.more ? 'Reading…' : `Show more · ${n(items.total - items.items.length)} left`}</button></div>
                {/if}
              {/if}
            </div>
          {/each}
        </div>
      </section>
    {/each}
    {#if history.older === 'failed'}
      <ListWait what="older history" line failed again={older} path="/api/history" />
    {:else if history.next}
      <div><button type="button" class="cq-btn cq-btn--quiet" disabled={history.older === 'reading'} onclick={older}>{history.older === 'reading' ? 'Reading…' : 'Show older'}</button></div>
    {/if}
  {/if}
</div>

{#if asking}
  {@const a = asking}
  <UndoSheet question={a.path} title={a.title} go={(along) => undoAction(a.job, a.key, along, a.what)} close={() => (asking = null)} />
{/if}

<style>
  .hs-day { display: flex; flex-direction: column; gap: 10px; min-width: 0; margin: 0; }
  .hs-h { margin: 0; font-size: 16px; font-weight: 700; color: var(--ink-muted); }
  .hs-list { border: 1px solid var(--line-strong); border-radius: 18px; background: var(--fill-card); overflow: hidden; }
  .hs-act { outline: none; }
  .hs-act + .hs-act { border-top: 1px solid var(--line); }
  .hs-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 14px; align-items: center; padding-right: 16px; }
  .hs-sum { display: grid; grid-template-columns: 48px 38px minmax(0, 1fr) 20px; gap: 4px 14px; align-items: center; width: 100%; min-height: 72px; padding: 12px 4px 12px 18px; border: 0; background: none; color: inherit; font: inherit; text-align: left; }
  button.hs-sum { cursor: pointer; }
  button.hs-sum:focus-visible { outline-offset: -3px; border-radius: 16px; }
  .hs-sum time { color: var(--ink-quiet); font-variant-numeric: tabular-nums; font-size: 15px; }
  .hs-ic { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 11px; background: var(--fill); }
  .hs-ic :global(svg) { width: 21px; height: 21px; }
  .hs-sum b { display: block; font-weight: 700; line-height: 1.3; overflow-wrap: anywhere; }
  .hs-sum small { display: block; color: var(--ink-muted); font-size: 15px; line-height: 1.35; overflow-wrap: anywhere; }
  .hs-at { display: none; }
  .hs-chev { width: 9px; height: 9px; margin: 0 auto; border: solid var(--ink-quiet); border-width: 0 2px 2px 0; transform: translateY(-3px) rotate(45deg); transition: transform 0.15s; }
  [aria-expanded='true'] .hs-chev { transform: translateY(2px) rotate(225deg); }
  .hs-state { max-width: 190px; color: var(--ink-quiet); font-size: 15px; text-align: right; overflow-wrap: anywhere; }
  .is-gone .hs-sum b, .is-gone .hs-ic { opacity: 0.58; }
  .hs-bar { display: block; height: 6px; margin: 7px 0 0; max-width: 320px; border-radius: 3px; background: var(--track); overflow: hidden; }
  .hs-bar i { display: block; height: 100%; background: var(--accent-lms); border-radius: 3px; transition: width 0.3s; }
  .hs-in { margin: 0; padding: 0 16px 12px 118px; list-style: none; }
  .hs-in li { display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; gap: 14px; align-items: center; min-height: 60px; padding: 8px 0; border-top: 1px solid var(--line); }
  .hs-in b { display: block; font-weight: 600; line-height: 1.3; overflow-wrap: anywhere; }
  .hs-in small { color: var(--ink-muted); font-size: 14px; overflow-wrap: anywhere; }
  .hs-in .is-off { opacity: 0.58; }
  .hs-note { display: block; }
  .hs-more { padding: 0 16px 12px 118px; }
  @media (max-width: 600px) {
    .hs-sum { grid-template-columns: 38px minmax(0, 1fr) 14px; gap: 4px 12px; padding: 12px 0 12px 12px; }
    .hs-sum time { display: none; }
    .hs-at { display: inline; }
    .hs-row { gap: 0 10px; padding-right: 12px; }
    .hs-row > :global(.cq-btn) { padding: 0 14px; }
    .hs-row:has(.hs-state) { grid-template-columns: minmax(0, 1fr); padding-bottom: 12px; }
    .hs-row:has(.hs-state) .hs-sum { padding-bottom: 0; min-height: 0; }
    .hs-state { max-width: none; padding-left: 62px; text-align: left; }
    .hs-in { padding: 0 12px 8px; }
    .hs-in li { gap: 12px; }
    .hs-in .hs-state { max-width: 130px; }
    .hs-more { padding: 0 12px 12px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .hs-bar i, .hs-chev { transition: none; }
  }
</style>
