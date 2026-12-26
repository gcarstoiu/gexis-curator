<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An album credited to several artists (decision 0080; TwoArtists.dc.html, canvas version
     216): each artist as a chip, with their picture or initials, opening their page; the one
     shown with the album, the first credited until the user picks one; and the sheet picking
     it, whose picture and biography are then written into the album's folder. -->
<script>
  import { artists, creditsOf, artistPicture, initials, shade, pickAlbumArtist } from '../../lib/artists.svelte.js';
  import { albums } from '../../lib/albums.svelte.js';
  import { pokeJobs } from '../../lib/library.svelte.js';
  import { saidOf } from '../../lib/jobNames.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { isOk } from '../../lib/api.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ folder: string, title: string, part: 'credits' | 'shown', open: (name: string) => void }} */
  let { folder, title, part, open } = $props();

  const album = $derived(artists.albums[folder] ?? null);
  const credits = $derived(creditsOf(folder));
  const byMbid = $derived(new Map(artists.list.map((a) => [a.mbid, a])));
  /** @param {string} mbid */
  const nameOf = (mbid) => credits.find((c) => c.mbid === mbid)?.name || byMbid.get(mbid)?.name || 'An artist';
  // A picture that doesn't load shows the initials instead.
  /** @type {Record<string, boolean>} */
  let broken = $state({});
  /** @param {string} mbid */
  const face = (mbid) => {
    const who = byMbid.get(mbid);
    return { url: who && !broken[mbid] ? artistPicture(who, true) : null, ini: initials(nameOf(mbid)), bg: shade(nameOf(mbid)) };
  };
  /** @param {string} name */
  const possessive = (name) => (name.endsWith('s') ? `${name}’` : `${name}’s`);

  let picking = $state(false);
  let draft = $state('');
  let busy = $state(false);
  const now = $derived(album?.shown ?? '');
  // Its albums in Library, as its page counts them: those in Identify aren't yet.
  const elsewhere = $derived(new Set(albums.list.filter((a) => a.place === 'identify').map((a) => a.folder)));
  /** @param {string} mbid */
  const countOf = (mbid) => byMbid.get(mbid)?.albums.filter((f) => !elsewhere.has(f)).length ?? 0;
  /** @param {string} mbid */
  function sub(mbid) {
    const who = byMbid.get(mbid);
    const n = countOf(mbid);
    return `${who?.folder ? `Has its own folder, ${who.folder}` : 'No folder of its own'} · ${n} ${n === 1 ? 'album' : 'albums'} here`;
  }
  const then = $derived.by(() => {
    if (!draft) return '';
    if (draft === now) return `${nameOf(now)} is shown with ${title} now${album?.written.length ? `, and their picture and biography are in its folder, ${folder}` : ''}.`;
    const found = byMbid.get(draft)?.detail;
    if (!found?.picture && !found?.bio) return `Nothing is found for ${nameOf(draft)} yet: their picture and biography go into ${possessive(title)} folder once Artist pictures, in Library, finds them.`;
    return `${possessive(nameOf(draft))} picture and biography are then shown with ${title} and written into its folder, ${folder}, in place of ${possessive(nameOf(now))}. Put back, on the artist’s page, removes them.`;
  });

  async function save() {
    if (busy || !draft || draft === now) {
      picking = false;
      return;
    }
    busy = true;
    const result = await pickAlbumArtist(folder, draft);
    busy = false;
    if (!isOk(result.status)) {
      failed(result, `${nameOf(draft)} wasn’t picked`);
      return;
    }
    picking = false;
    await pokeJobs();
    say(result.data.job ? `${nameOf(draft)} shown with ${title} · started: ${saidOf(result.data.job)}` : `${nameOf(draft)} shown with ${title}`);
  }
</script>

{#if album && credits.length > 1}
  {#if part === 'credits'}
    <div class="ta-credits" role="group" aria-label="Artists">
      {#each credits as c, i (c.mbid)}
        {@const f = face(c.mbid)}
        {#if i > 0}<span class="ta-amp" aria-hidden="true">&amp;</span>{/if}
        <button type="button" class="ta-chip" aria-label="{nameOf(c.mbid)}: open the artist’s page" onclick={() => open(nameOf(c.mbid))}>
          {#if f.url}<img class="ta-face" src={f.url} alt="" onerror={() => (broken = { ...broken, [c.mbid]: true })} />{:else}<span class="ta-face" style="background: {f.bg};" aria-hidden="true">{f.ini}</span>{/if}
          {nameOf(c.mbid)}
        </button>
      {/each}
    </div>
  {:else}
    {@const f = face(now)}
    <div class="ta-shown">
      {#if f.url}<img class="ta-face" src={f.url} alt="" onerror={() => (broken = { ...broken, [now]: true })} />{:else}<span class="ta-face" style="background: {f.bg};" aria-hidden="true">{f.ini}</span>{/if}
      <span style="min-width: 0;"
        ><small class="ta-lbl">Shown with this album</small><strong>{nameOf(now)}</strong><small
          >{album.picked ? 'Picked by you' : 'The first credited artist, until you pick one'}{album.written.length ? ' · in the album’s folder' : ''}</small
        ></span
      >
      <button type="button" class="cq-btn cq-btn--quiet ta-small" disabled={!album.release} onclick={() => ((draft = now), (picking = true))}>Change</button>
    </div>
  {/if}
{/if}

{#if picking && album}
  <button type="button" class="cq-scrim" aria-label="Close" onclick={() => (picking = false)}></button>
  <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ta-pick-title" tabindex="-1" style="outline: none;" use:onTop={() => (picking = false)}>
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: center;">
      <h2 class="cq-h2" id="ta-pick-title" style="margin: 0;">Shown with {title}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (picking = false)}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">
      {title} is credited to {credits.map((c) => nameOf(c.mbid)).join(' & ')}. Pick the artist shown with it: their picture and biography go with the album. Until you pick, it is the first credited artist.
    </p>
    <div class="cq-stack" role="radiogroup" aria-label="Artists" style="gap: 8px;">
      {#each credits as c (c.mbid)}
        {@const f = face(c.mbid)}
        <button type="button" role="radio" aria-checked={draft === c.mbid ? 'true' : 'false'} class="cq-choice ta-opt {draft === c.mbid ? 'is-on' : ''}" onclick={() => (draft = c.mbid)}>
          <span class="cq-radio"></span>
          {#if f.url}<img class="ta-face" src={f.url} alt="" onerror={() => (broken = { ...broken, [c.mbid]: true })} />{:else}<span class="ta-face" style="background: {f.bg};" aria-hidden="true">{f.ini}</span>{/if}
          <span class="ta-text"><strong>{nameOf(c.mbid)}</strong><span>{sub(c.mbid)}</span></span>
          {#if c.mbid === now}<span class="cq-chip">now</span>{/if}
        </button>
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">{then}</p>
    <div class="cq-actions" style="justify-content: flex-end;">
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (picking = false)}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={save}>Save</button>
    </div>
  </div>
{/if}
