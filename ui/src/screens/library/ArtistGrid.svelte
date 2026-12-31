<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Library's Artists view (Filters.dc.html, canvas version 127; decision 0053): each album
     artist with its picture, else its initials, and how many albums it has here. With a
     filter on, only artists with an album it shows. An album credited to several artists
     counts under each (decision 0080). One MusicBrainz artist is one, whatever its albums' tags
     write; chips narrow it to those without a picture, or written in several ways (rc.30
     findings; R30-artists.dc.html). -->
<script>
  import { nameOrder, textOrder } from '../../lib/sorting.js';
  import { artists as artistInfo, artistPicture, initials, shade, creditedOf, keyOf, byVarious } from '../../lib/artists.svelte.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** @type {{ albums: Album[], whoOf: (c: import('../../lib/artists.svelte.js').Credited) => import('../../lib/artists.svelte.js').Artist | null, open: (name: string, id: string) => void }} */
  let { albums, whoOf, open } = $props();
  let sort = $state('name');
  let only = $state(/** @type {'all' | 'none' | 'ways'} */ ('all'));
  /** @type {Record<string, boolean>} */
  let broken = $state({});

  const NONE = 'No artist tag';
  const every = $derived.by(() => {
    /** @type {Map<string, { key: string, id: string, name: string, who: import('../../lib/artists.svelte.js').Artist | null, n: number, added: string, shared: number, with: Set<string>, pictured: boolean, own: boolean, error?: string }>} */
    const map = new Map();
    // Albums the curator couldn't read are no one's: they are counted in a tile of their own, which opens nothing.
    let unread = 0;
    for (const a of albums) {
      if (a.error) {
        unread += 1;
        continue;
      }
      const credited = creditedOf(a, NONE);
      for (const c of credited) {
        const key = keyOf(c, whoOf);
        let e = map.get(key);
        if (!e) {
          const who = c.name === NONE ? null : whoOf(c);
          e = { key, id: who?.mbid ?? c.id, name: (who?.error ? '' : who?.name) || c.name, who, error: who?.error, n: 0, added: '', shared: 0, with: new Set(), pictured: c.name === NONE || byVarious(a) || !!who?.error || (!!who && !!artistPicture(who)), own: c.name !== NONE && !byVarious(a) };
          map.set(key, e);
        }
        e.n += 1;
        if (credited.length > 1) {
          e.shared += 1;
          for (const other of credited) if (other !== c) e.with.add(whoOf(other)?.name || other.name);
        }
        if ((a.added ?? '') > e.added) e.added = a.added ?? '';
      }
    }
    // An artist the service couldn't read is there too, with its albums, and says so; it is no one's picture.
    const shown = new Set(albums.map((a) => a.folder));
    for (const who of artistInfo.list) {
      if (!who.error || !who.albums.some((f) => shown.has(f))) continue;
      if (!map.has(who.mbid)) map.set(who.mbid, { key: who.mbid, id: who.mbid, name: who.name, who, n: who.albums.filter((f) => shown.has(f)).length, added: '', shared: 0, with: new Set(), pictured: true, own: true, error: who.error });
    }
    if (unread) map.set('~unread', { key: '~unread', id: '', name: 'Not read', who: null, n: unread, added: '', shared: 0, with: new Set(), pictured: true, own: false, error: 'Couldn’t be read' });
    return [...map.values()];
  });
  const chips = $derived(
    [
      { id: /** @type {const} */ ('all'), label: 'All', n: every.length },
      { id: /** @type {const} */ ('none'), label: 'Without a picture', n: every.filter((e) => !e.pictured).length },
      { id: /** @type {const} */ ('ways'), label: 'Written in several ways', n: every.filter((e) => e.who?.ways).length },
    ].filter((c) => c.id === 'all' || c.n || only === c.id),
  );
  const list = $derived.by(() => {
    const all = every.filter((e) => only === 'all' || (only === 'none' ? !e.pictured : !!e.who?.ways));
    /** @param {{ name: string }} x @param {{ name: string }} y */
    const byText = (x, y) => (x.name === NONE ? 1 : y.name === NONE ? -1 : nameOrder(x.name, y.name));
    if (sort === 'most') return all.sort((x, y) => y.n - x.n || byText(x, y));
    if (sort === 'added') return all.sort((x, y) => textOrder(y.added, x.added) || byText(x, y));
    return all.sort(byText);
  });
  // As the page's head counts them: artists of their own, not the entries for albums with no artist tag or by Various Artists.
  const own = $derived(list.filter((e) => e.own).length);
</script>

<div class="ag-head">
  <span class="ag-count">{own} {own === 1 ? 'artist' : 'artists'}{list.length > own ? ', and albums with none of their own' : ''}</span>
  {#if chips.length > 1}
    <div class="ag-chips" role="group" aria-label="Which artists">
      {#each chips as c (c.id)}<button type="button" class="ag-chip {only === c.id ? 'is-on' : ''}" aria-pressed={only === c.id ? 'true' : 'false'} onclick={() => (only = c.id)}>{c.label} <b>{c.n.toLocaleString('en-GB')}</b></button>{/each}
    </div>
  {/if}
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
  {#each list as e (e.key)}
    {@const url = e.who && !broken[e.key] ? artistPicture(e.who, true) : null}
    {#snippet tile()}
      {#if url}
        <img class="ag-pic" src={url} alt="" loading="lazy" onerror={() => (broken = { ...broken, [e.key]: true })} />
      {:else}
        <span class="ag-pic is-none" style="background: radial-gradient(circle at 35% 30%, {shade(e.name)}, #14232c);" aria-hidden="true">{e.name === NONE ? '?' : initials(e.name)}</span>
      {/if}
      <span class="ag-name">{e.name}</span>
      <span class="ag-meta {e.error ? 'cq-warn' : ''}">{e.error ? 'Couldn’t be read · ' : ''}{e.n} {e.n === 1 ? 'album' : 'albums'}{e.shared && e.shared === e.n ? `, with ${[...e.with].join(' & ')}` : ''}{e.who?.ways ? ` · written ${e.who.ways.length} ways` : ''}</span>
    {/snippet}
    {#if e.key === '~unread'}<div class="ag-tile">{@render tile()}</div>{:else}<button type="button" class="ag-tile" onclick={() => open(e.name, e.id)}>{@render tile()}</button>{/if}
  {/each}
</div>
<p class="cq-hint" style="margin: 0;">An artist without a picture shows its initials until one is found: Find a picture… on its page finds one.</p>

<style>
  .ag-head { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; justify-content: space-between; }
  .ag-count { font: 600 14px var(--font-mono); color: var(--ink-body); }
  .ag-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-right: auto; }
  .ag-chip { display: inline-flex; align-items: center; gap: 6px; min-height: 38px; padding: 0 14px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: transparent; color: var(--ink-muted); font: inherit; font-size: 14px; cursor: pointer; }
  .ag-chip.is-on { background: var(--fill-raised); color: var(--ink); box-shadow: var(--ring-ink); }
  .ag-chip b { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .ag-sort { display: flex; align-items: center; gap: 8px; }
  .ag-select { min-height: 44px; padding: 0 12px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.45); color: var(--ink); font: inherit; font-size: 15px; }
  .ag-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 24px 16px; }
  .ag-tile { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: center; cursor: pointer; }
  .ag-pic { width: 100%; max-width: 132px; aspect-ratio: 1 / 1; border-radius: 50%; object-fit: cover; box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.08); }
  .ag-pic.is-none { display: grid; place-items: center; font: 700 22px var(--font-mono); color: rgba(255, 255, 255, 0.88); letter-spacing: 0.04em; }
  .ag-tile:focus-visible .ag-pic { outline: 2px solid var(--accent-lms); outline-offset: 3px; }
  .ag-name { font-weight: 700; font-size: 15px; color: var(--ink); overflow-wrap: anywhere; }
  .ag-meta { font-size: 13px; color: var(--ink-quiet); }
  .ag-meta.cq-warn { color: var(--accent-warn); }
  @media (max-width: 640px) {
    .ag-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px 10px; }
    .ag-pic.is-none { font-size: 18px; }
  }
</style>
