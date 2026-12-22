<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Library's Artists view (Filters.dc.html, canvas version 127; decision 0053): each album
     artist with its picture, else its initials, and how many albums it has here. With a
     filter on, only artists with an album it shows. -->
<script>
  import { artistPicture } from '../../lib/artists.svelte.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ albums: Album[], byName: Map<string, import('../../lib/artists.svelte.js').Artist>, open: (name: string) => void }} */
  let { albums, byName, open } = $props();
  let sort = $state('name');
  /** @type {Record<string, boolean>} */
  let broken = $state({});

  const NONE = 'No artist tag';
  const list = $derived.by(() => {
    /** @type {Map<string, { name: string, n: number, added: string }>} */
    const map = new Map();
    for (const a of albums) {
      const name = a.artist || NONE;
      const e = map.get(name) ?? { name, n: 0, added: '' };
      e.n += 1;
      if ((a.added ?? '') > e.added) e.added = a.added ?? '';
      map.set(name, e);
    }
    const all = [...map.values()];
    /** @param {{ name: string }} x @param {{ name: string }} y */
    const byText = (x, y) => (x.name === NONE ? 1 : y.name === NONE ? -1 : x.name.localeCompare(y.name, undefined, { sensitivity: 'base' }));
    if (sort === 'most') return all.sort((x, y) => y.n - x.n || byText(x, y));
    if (sort === 'added') return all.sort((x, y) => y.added.localeCompare(x.added) || byText(x, y));
    return all.sort(byText);
  });
  /** @param {string} name */
  const initials = (name) =>
    name
      .split(/\s+/)
      .filter((w) => w && !/^(the|a|an)$/i.test(w))
      .map((w) => w[0])
      .join('')
      .slice(0, 2)
      .toLocaleUpperCase() || '?';
  const SHADES = ['#2f5566', '#6b4a7a', '#7a6a3a', '#3a6b5a', '#7a3f3a', '#3d4f7d', '#5d6b3a', '#46607a'];
  /** @param {string} name */
  const shade = (name) => SHADES[[...name].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7) % SHADES.length];
</script>

<div class="ag-head">
  <span class="ag-count">{list.length} {list.length === 1 ? 'artist' : 'artists'} · album artists, as the tags name them</span>
  <label class="ag-sort"
    ><span class="cq-hint">Sort</span>
    <select class="ag-select" bind:value={sort}>
      <option value="name">Name</option>
      <option value="most">Most albums</option>
      <option value="added">Recently added</option>
    </select>
  </label>
</div>
<div class="ag-grid">
  {#each list as e (e.name)}
    {@const who = byName.get(e.name.toLocaleLowerCase())}
    {@const url = who && !broken[e.name] ? artistPicture(who) : null}
    <button type="button" class="ag-tile" onclick={() => open(e.name)}>
      {#if url}
        <img class="ag-pic" src={url} alt="" loading="lazy" onerror={() => (broken = { ...broken, [e.name]: true })} />
      {:else}
        <span class="ag-pic is-none" style="background: radial-gradient(circle at 35% 30%, {shade(e.name)}, #14232c);" aria-hidden="true">{e.name === NONE ? '?' : initials(e.name)}</span>
      {/if}
      <span class="ag-name">{e.name}</span>
      <span class="ag-meta">{e.n} {e.n === 1 ? 'album' : 'albums'}</span>
    </button>
  {/each}
</div>
<p class="cq-hint" style="margin: 0;">An artist without a picture shows its initials until one is found: Find a picture… on its page finds one.</p>

<style>
  .ag-head { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; justify-content: space-between; }
  .ag-count { font: 600 14px var(--font-mono); color: var(--ink-body); }
  .ag-sort { display: flex; align-items: center; gap: 8px; }
  .ag-select { min-height: 44px; padding: 0 12px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.45); color: var(--ink); font: inherit; font-size: 15px; }
  .ag-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 24px 16px; }
  .ag-tile { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: center; cursor: pointer; }
  .ag-pic { width: 100%; max-width: 132px; aspect-ratio: 1 / 1; border-radius: 50%; object-fit: cover; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08); }
  .ag-pic.is-none { display: grid; place-items: center; font: 700 22px var(--font-mono); color: rgba(255, 255, 255, 0.88); letter-spacing: 0.04em; }
  .ag-tile:focus-visible .ag-pic { outline: 2px solid var(--accent-lms); outline-offset: 3px; }
  .ag-name { font-weight: 700; font-size: 15px; color: var(--ink); overflow-wrap: anywhere; }
  .ag-meta { font-size: 13px; color: var(--ink-quiet); }
  @media (max-width: 640px) {
    .ag-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px 10px; }
    .ag-pic.is-none { font-size: 18px; }
  }
</style>
