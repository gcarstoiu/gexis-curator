<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Where folders wait for a release MusicBrainz isn't sure of, that a plugin such as Discogs
     may know them (rc.30 findings; R30-discogs.dc.html): what it is for was said nowhere near
     where it helps. Not shown while one is on, nor once put away. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { go, pluginsAt } from '../../lib/router.svelte.js';

  const AWAY = 'curator.discogs.away';
  let away = $state(localStorage.getItem(AWAY) === '1');
  /** The first source of releases that isn't on: here already, or in the catalogue. @type {{ name: string, here: boolean } | null} */
  let source = $state(null);
  onMount(async () => {
    if (away) return;
    const [mine, listed] = await Promise.all([api('/api/plugins'), api('/api/catalogue')]);
    if (!isOk(mine.status)) return;
    const of = (/** @type {any[]} */ list) => list.filter((p) => !p.builtin && !p.blocked && p.kinds.includes('metadata_source'));
    const here = of(mine.data.plugins);
    if (here.some((p) => p.enabled)) return;
    const found = here[0] ?? of(isOk(listed.status) ? listed.data.plugins : [])[0];
    if (found) source = { name: found.name, here: !!here[0] };
  });
  function see() {
    pluginsAt.tab = source?.here ? 'installed' : 'catalogue';
    go('plugins');
  }
  function put() {
    away = true;
    localStorage.setItem(AWAY, '1');
  }
</script>

{#if source && !away}
  <div class="os">
    <p><strong>{source.name} may know some of these.</strong> It is a plugin{source.here ? ', installed and switched off' : ''}: asked about the folders MusicBrainz has no sure release for, it adds its own to those you pick from.</p>
    <button type="button" class="cq-btn cq-btn--quiet" onclick={see}>See it in Plugins</button>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={put}>Don’t show this again</button>
  </div>
{/if}

<style>
  .os { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); font-size: 15px; }
  .os p { flex: 1 1 320px; margin: 0; color: var(--ink-body); }
  .os strong { color: var(--ink); }
</style>
