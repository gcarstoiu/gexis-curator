<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The sources a profile asks for each kind of picture and text, in order, those skipped for
     want of a key among them (rc.31 findings, decision 0123; canvas page "First setup"). One
     that is switched off isn't shown. Change opens its sheet, which is whoever shows this. -->
<script>
  import { SOURCE_NAMES } from '../settings/mock.js';
  import { ready } from '../../lib/keys.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, topics: string[][], change: (topic: string) => void }} */
  let { profile, topics, change } = $props();

  const rows = $derived(
    topics.map(([topic, label]) => {
      let n = 0;
      const sources = (profile.sources[topic] ?? []).filter((s) => s.on).map((s) => ({ name: SOURCE_NAMES[s.id], n: ready(s.id) ? (n += 1) : 0 }));
      return { topic, label, sources, none: n > 0 ? '' : sources.length ? 'None are found until one of them has its key.' : 'None are looked up: every source is switched off.' };
    }),
  );
</script>

<div class="cq-box">
  {#each rows as row (row.topic)}
    <div class="so-row">
      <strong>{row.label}</strong>
      <ol>
        {#each row.sources as s (s.name)}
          <li class={s.n ? '' : 'is-off'}>{#if s.n}<i>{s.n}</i>{s.name}{:else}{s.name} <em>no key</em>{/if}</li>
        {/each}
      </ol>
      <button type="button" class="cq-btn cq-btn--ghost" aria-label="Change the sources for {row.label.toLowerCase()}" onclick={() => change(row.topic)}>Change</button>
      {#if row.none}<p>{row.none}</p>{/if}
    </div>
  {/each}
</div>

<style>
  .so-row { display: grid; grid-template-columns: 148px minmax(0, 1fr) auto; align-items: center; gap: 8px 14px; padding: 11px 8px 11px 16px; border-bottom: 1px solid var(--line); }
  .so-row:last-child { border-bottom: 0; }
  strong { font-size: 15px; font-weight: 600; }
  ol { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
  li { display: inline-flex; align-items: center; gap: 7px; min-height: 30px; padding: 0 11px 0 8px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-raised); font-size: 14px; }
  li i { font: 600 12px var(--font-mono); color: var(--ink-muted); }
  li.is-off { padding-left: 11px; border-style: dashed; background: transparent; color: var(--ink-quiet); }
  li em { font-style: normal; color: var(--accent-warn); }
  p { grid-column: 2 / -1; margin: -2px 0 0; font-size: 14px; color: var(--accent-warn); }
  @media (max-width: 640px) {
    .so-row { grid-template-columns: minmax(0, 1fr) auto; padding-right: 6px; }
    ol { grid-column: 1 / -1; grid-row: 2; padding-right: 10px; }
    p { grid-column: 1 / -1; }
  }
</style>
