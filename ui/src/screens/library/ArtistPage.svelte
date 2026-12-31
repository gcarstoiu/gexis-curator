<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An artist opened from the Library's Artists view (Filters.dc.html, canvas version 127;
     decision 0053): its picture, facts and biography, how far its albums have got, its
     albums here and the compilations it is on, then the rest of its discography from
     MusicBrainz, of the release types chosen (Findings8.dc.html, canvas version 133; decision
     0055). Select albums selects its albums for Library's panel to act on (0079). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { lib } from '../../lib/library.svelte.js';
  import ConfirmSheet from '../shared/ConfirmSheet.svelte';
  import ReleaseTypesSheet from '../shared/ReleaseTypesSheet.svelte';
  import ListWait from '../shared/ListWait.svelte';
  import FindArtSheet from '../shared/FindArtSheet.svelte';
  import OneNameSheet from './OneNameSheet.svelte';
  import { go } from '../../lib/router.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { icon } from '../../lib/actions.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { coverShown, coverMissed } from '../../lib/albums.svelte.js';
  import { artistPicture, credits, factsLine, putBackArtists, discography, releaseTypes, loadReleaseTypes, listed, loadArtists, loadArtist, artists, creditedOf, initials, shade } from '../../lib/artists.svelte.js';

  /** @typedef {import('../../lib/albums.svelte.js').Album} Album */
  /** id: its MusicBrainz artist, where its albums name one.
   * @type {{ name: string, id?: string, albums: Album[], who?: import('../../lib/artists.svelte.js').Artist, from: string,
   *   back: () => void, openAlbum: (folder: string) => void, select: (folders: string[]) => void, refresh: (mbid: string) => void }} */
  let { name, id = '', albums, who, from, back, openAlbum, select, refresh } = $props();
  let asking = $state(false);
  let singles = $state(false);
  let typesOpen = $state(false);
  let finding = $state(false);
  // Change: the picture and biography shown for the artist, among those found (decision 0080).
  let changing = $state(false);
  onMount(() => {
    if (!releaseTypes.loaded) loadReleaseTypes();
  });
  // A picture written, or put back, shows here once its job ends (decision 0064).
  const filesEnded = $derived(lib.facts.ended.artists);
  let seenEnded = -1;
  $effect(() => {
    const ended = filesEnded;
    if (seenEnded >= 0 && ended !== seenEnded) untrack(loadArtists);
    seenEnded = ended;
  });
  // The picture that didn't come, by its address: a new one is tried.
  let broken = $state('');
  // Its biographies' text, and the user's own pictures in its folder: read as it opens, and
  // again as the list comes anew.
  let whole = $state.raw(/** @type {import('../../lib/artists.svelte.js').Artist | null} */ (null));
  $effect(() => {
    const of = who?.mbid;
    if (of) loadArtist(of).then((a) => a && of === who?.mbid && (whole = a));
  });
  const it = $derived(whole && whole.mbid === who?.mbid ? whole : who);
  const mine = $derived(it?.own ?? []);

  // One name for it, where its albums write it in several ways (rc.30 findings).
  let naming = $state(false);
  const spelt = $derived(new Set([name, ...(who?.ways ?? []).map((w) => w.name)].map((n) => n.toLocaleLowerCase())));
  /** Whether a credited artist is this one: by its MusicBrainz artist, else by name. @param {import('../../lib/artists.svelte.js').Credited} c */
  const isIt = (c) => (c.id && (who?.mbid || id) ? c.id === (who?.mbid || id) : spelt.has(c.name.toLocaleLowerCase()));
  // Its albums, and those credited to it with other artists (decision 0080).
  const own = $derived(albums.filter((a) => creditedOf(a, 'No artist tag').some(isIt)).sort((x, y) => (x.year ?? 9999) - (y.year ?? 9999) || x.title.localeCompare(y.title)));
  const on = $derived(albums.filter((a) => !creditedOf(a).some(isIt) && (a.artists ?? []).some((n) => spelt.has(n.toLocaleLowerCase()))));
  /** The other artists an album is credited to. @param {Album} a */
  const withOthers = (a) => creditedOf(a).filter((c) => !isIt(c)).map((c) => c.name);
  /** @param {string[]} items */
  const andList = (items) => (items.length > 1 ? `${items.slice(0, -1).join(', ')} and ${items.at(-1)}` : (items[0] ?? ''));
  // The albums shown with it, into whose folders its picture and biography go (0080).
  const shownWith = $derived((who?.shown ?? []).map((f) => albums.find((a) => a.folder === f)?.title ?? f));
  const picSays = $derived.by(() => {
    const p = who?.detail?.picture;
    if (!p) return 'none found yet';
    return ['from ' + p.source, p.width && p.height ? `${p.width} × ${p.height}` : '', p.licence].filter(Boolean).join(' · ');
  });
  const bioSays = $derived(who?.detail?.bio ? ['from ' + who.detail.bio.source, who.detail.bio.licence].filter(Boolean).join(' · ') : 'none found yet');
  // Whether the picture shown is the one in its folder: beside the user's own, it is only kept.
  const pictured = $derived((who?.detail?.written ?? []).some((f) => f.name !== 'artist.nfo' && who?.detail?.picture?.staged?.startsWith(f.sha256)));
  const described = $derived((who?.detail?.written ?? []).some((f) => f.name === 'artist.nfo'));
  const kept = $derived(
    who?.folder && mine.length && !pictured
      ? `Kept in the curator${described ? `, the biography written into ${name}’s own folder, ${who.folder}` : ''}${shownWith.length ? `. Both are written into the folder of ${andList(shownWith)}, shown with ${name}` : ''}.${described || shownWith.length ? ' Put back removes what was written.' : ''}`
      : who?.folder
      ? `Kept in the curator, and written into ${name}’s own folder, ${who.folder}${shownWith.length ? `, and into the folder of ${andList(shownWith)}, shown with ${name}` : ''}. Put back removes what was written.`
      : `Kept in the curator: ${name} has no folder of its own. ${shownWith.length ? `Its picture and biography are also written into the folder of ${andList(shownWith)}, shown with ${name}. Put back removes them.` : `Its picture and biography go into an album’s folder only when the album is shown with ${name}; none is yet.`}`,
  );
  const foot = $derived(
    who?.folder
      ? `Kept in the curator, and written into ${name}’s own folder${shownWith.length ? ` and the folder of ${andList(shownWith)}` : ''}. Put back, on this page, removes it.`
      : `Kept in the curator: ${name} has no folder of its own.${shownWith.length ? ` Also written into the folder of ${andList(shownWith)}, shown with ${name}. Put back, on this page, removes it.` : ` Written into an album’s folder only when the album is shown with ${name}.`}`,
  );
  const mbid = $derived(who?.error ? '' : who?.mbid || id || own.map((a) => a.mbartist).find((m) => m) || '');
  const picUrl = $derived(who ? artistPicture(who) : null);
  const pic = $derived(picUrl === broken ? null : picUrl);

  /** @param {Album} a */
  const readable = (a) => a.files - a.unreadable;
  const stats = $derived([
    ['Identified', own.filter((a) => a.matched).length],
    ['Covers', own.filter((a) => a.cover_file || a.embedded).length],
    ['Lyrics', own.filter((a) => a.read && (a.lyrics?.synced ?? 0) + (a.lyrics?.plain ?? 0) === readable(a)).length],
    ['Sound analysed', own.filter((a) => a.analysed != null).length],
  ].map(([label, n]) => ({ label: String(label), n: Number(n), pct: own.length ? Math.round((100 * Number(n)) / own.length) : 0 })));
  const facts = $derived.by(() => {
    const tracks = own.reduce((n, a) => n + a.files, 0);
    const seconds = own.reduce((n, a) => n + a.seconds, 0);
    const hours = Math.floor(seconds / 3600);
    const length = hours ? `${hours} h ${Math.round((seconds % 3600) / 60)} min` : seconds < 60 ? 'under a minute' : `${Math.round(seconds / 60)} min`;
    const years = own.map((a) => a.year).filter((y) => y != null);
    const span = years.length ? (Math.min(...years) === Math.max(...years) ? String(years[0]) : `${Math.min(...years)} to ${Math.max(...years)}`) : '';
    const genres = [...new Set(own.map((a) => a.genre).filter(Boolean))].slice(0, 3).join(', ');
    /** @type {Record<string, number>} */
    const formats = {};
    for (const a of own) for (const f of a.formats) formats[f] = (formats[f] ?? 0) + 1;
    const fmt = Object.entries(formats).map(([f, n]) => `${f} ${n}`).join(', ');
    return [`${own.length} ${own.length === 1 ? 'album' : 'albums'}, ${tracks} tracks, ${length}`, span, genres, fmt].filter(Boolean).join(' · ');
  });

  // The rest of its discography, asked when the page opens (one request, kept an hour).
  /** @type {{ state: 'idle' | 'asking' | 'done' | 'failed', groups: { id: string, title: string, year: string, type: string, secondary: string[] }[], total: number, error: string }} */
  let disc = $state({ state: 'idle', groups: [], total: 0, error: '' });
  // Asked again when unofficial releases are taken or left, which MusicBrainz filters.
  $effect(() => {
    const id = mbid;
    if (!id || !releaseTypes.loaded) return;
    void releaseTypes.chosen.unofficial;
    disc = { state: 'asking', groups: [], total: 0, error: '' };
    discography(id).then((found) => {
      if (id !== mbid) return;
      disc = found.groups ? { state: 'done', groups: found.groups, total: found.total ?? found.groups.length, error: '' } : { state: 'failed', groups: [], total: 0, error: found.error ?? '' };
    });
  });
  const have = $derived(new Set(own.map((a) => a.releasegroup).filter(Boolean)));
  const others = $derived(disc.groups.filter((g) => !have.has(g.id)));
  const hidden = $derived(others.filter((g) => !listed(g, releaseTypes.chosen)).length);
  const kinds = $derived.by(() => {
    const rest = others.filter((g) => listed(g, releaseTypes.chosen));
    /** @param {{ type: string, secondary: string[] }} g */
    const kind = (g) => (g.secondary.includes('Live') ? 'Live' : g.secondary.includes('Compilation') ? 'Compilations' : g.secondary.length ? 'Other' : ({ Album: 'Albums', EP: 'EPs', Single: 'Singles' })[g.type] ?? 'Other');
    return ['Albums', 'EPs', 'Singles', 'Live', 'Compilations', 'Other']
      .map((head) => ({ head, rows: rest.filter((g) => kind(g) === head).sort((x, y) => (x.year || '9999').localeCompare(y.year || '9999') || x.title.localeCompare(y.title)) }))
      .filter((k) => k.rows.length);
  });

  const chip = $derived.by(() => {
    if (!who) return null;
    if (who.error) return { text: 'couldn’t be read', cls: 'cq-chip--warn' };
    if (who.has.some((f) => f === 'folder.jpg' || f === 'artist.jpg')) return { text: 'picture in its folder', cls: 'cq-chip--ok' };
    if (who.state === 'writing') return { text: 'being written', cls: 'cq-chip--ok' };
    if (who.state === 'nothing') return { text: 'no picture found', cls: '' };
    if (who.state === 'failed') return { text: 'look-up failed', cls: 'cq-chip--warn' };
    if (who.detail?.picture) return { text: 'picture kept in the curator', cls: '' };
    return { text: 'no picture yet', cls: '' };
  });
  async function putBack() {
    if (!who?.id) return;
    const result = await putBackArtists([who.id]);
    if (isOk(result.status)) say(`${startedOf(result.data.job, `the files of ${name}`)} · a file changed since is kept`);
    else failed(result, `${name}’s files weren’t put back`);
  }
  // What Put back removes, and where: its folder, one it had before, and each album's folder
  // its files were written into.
  const goes = $derived.by(() => {
    const d = who?.detail;
    const albumsOf = (who?.wrote ?? []).map((f) => ({ folder: f, names: (artists.albums[f]?.written ?? []).filter((w) => w.mbid === who?.mbid).map((w) => w.name) }));
    const former = d?.former ?? [];
    const own = (d?.written ?? []).map((w) => w.name);
    const gone = new Set([...own, ...former.map((w) => w.name), ...albumsOf.flatMap((a) => a.names)]);
    const names = ['folder.jpg', 'artist.jpg', 'fanart.jpg', 'artist.nfo'].filter((n) => gone.has(n));
    const folders = [...new Set([...(own.length ? [d?.written_in || who?.folder || ''] : []), ...former.map((w) => w.folder), ...albumsOf.map((a) => a.folder)])].filter(Boolean);
    return names.length === 0 ? '' : `Removes ${andList(names)} from ${andList(folders.length > 6 ? [...folders.slice(0, 5), `${folders.length - 5} more folders`] : folders)}.`;
  });
  // The user's own that gave way: back with it, but for one whose name another of theirs has by now.
  const gave = $derived((who?.detail?.replaced ?? []).map((f) => ({ name: f.name, taken: f.folder === who?.folder && mine.includes(f.name) })));
  const comes = $derived(gave.filter((f) => !f.taken).map((f) => f.name));
  const taken = $derived(gave.filter((f) => f.taken).map((f) => f.name));

  /** @param {string} title */
  const code = (title) =>
    title
      .split(/\s+/)
      .map((w) => w[0] ?? '')
      .join('')
      .slice(0, 3)
      .toLocaleUpperCase();
</script>

<div class="ap-page">
  <button type="button" class="lb-goback" onclick={back}>‹ {from}</button>
  <div class="ap-head">
    {#if pic}<img class="ap-big" src={pic} alt={'Picture of ' + name} onerror={() => (broken = pic)} />{:else}<div class="ap-big is-none" aria-hidden="true">No picture</div>{/if}
    <div class="cq-stack" style="gap: 10px; min-width: 0;">
      <div class="cq-row" style="justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 10px;">
        <h2 class="cq-h1" style="margin: 0; overflow-wrap: anywhere;">{name}</h2>
        {#if chip}<span class="cq-chip {chip.cls}">{chip.text}</span>{/if}
      </div>
      {#if who?.error}<p class="cq-hint cq-warn" style="margin: 0;" role="alert">{who.error}</p>{/if}
      {#if who}<p class="ap-facts">{factsLine(who, own.length)}</p>{/if}
      {#if mine.length && it?.first && !it.first.own}<p class="cq-hint" style="margin: 0;">Players look for {it.first.name} in its folder first, which the curator wrote. {andList(mine)} beside it {mine.length === 1 ? 'is' : 'are'} yours.</p>
      {:else if mine.length}<p class="cq-hint" style="margin: 0;">Players show {mine[0]} from its folder, which is yours.</p>{/if}
      {#if who?.ways}
        <div class="ap-ways">
          <p>Its albums write the name in {who.ways.length} ways, so players show {who.ways.length === 2 ? 'two' : 'several'} artists: {#each who.ways as w, i (w.name)}{i ? ', ' : ''}<strong>{w.name}</strong> on {w.albums}{w.apart ? ` (it differs in ${w.apart})` : ''}{/each}.</p>
          <button type="button" class="cq-btn cq-btn--primary" onclick={() => (naming = true)}>Use one name…</button>
        </div>
      {/if}
      {#if mbid || who?.detail?.bio?.page}
        <div class="ap-links">
          {#if mbid}<a href={`https://musicbrainz.org/artist/${mbid}`} target="_blank" rel="noopener noreferrer">MusicBrainz ↗</a>{/if}
          {#if who?.detail?.bio?.page}<a href={who.detail.bio.page} target="_blank" rel="noopener noreferrer">{who.detail.bio.source} ↗</a>{/if}
        </div>
      {/if}
      {#if it?.detail?.bio?.text}<p class="ap-bio">{it.detail.bio.text}</p>{/if}
      {#if who?.detail}<p class="ap-credit">{credits(who)}</p>{/if}
      {#if mbid && who}
        <div class="ta-defaults" role="group" aria-label="Shown for {name}">
          <div class="ta-def">
            {#if pic}<img class="ta-face" src={pic} alt="" onerror={() => (broken = pic)} />{:else}<span class="ta-face" style="background: {shade(name)};" aria-hidden="true">{initials(name)}</span>{/if}
            <span><strong>Picture</strong><span class="ta-src">{picSays}</span></span>
            <button type="button" class="cq-btn cq-btn--quiet ta-small" disabled={who?.state === 'writing'} onclick={() => (changing = true)}>Change</button>
          </div>
          <div class="ta-def">
            <span class="ta-doc" aria-hidden="true">Bio</span>
            <span><strong>Biography</strong><span class="ta-src">{bioSays}</span></span>
            <button type="button" class="cq-btn cq-btn--quiet ta-small" disabled={who?.state === 'writing'} onclick={() => (changing = true)}>Change</button>
          </div>
          <p class="ta-hint">{kept}</p>
        </div>
      {/if}
      <div class="cq-row" style="gap: 10px; flex-wrap: wrap;">
        <button type="button" class="cq-btn cq-btn--primary" disabled={!own.length} onclick={() => select(own.map((a) => a.folder))}>Select albums</button>
        {#if mbid}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (finding = true)}>Find a picture…</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => refresh(mbid)}><span class="cq-btnico">{@html icon('refresh')}</span>Refresh</button>{/if}
        {#if who && who.state !== 'writing' && ((who.detail?.written ?? []).length || (who.wrote ?? []).length || comes.length)}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => (asking = true)}>Put back</button>{/if}
      </div>
      {#if !mbid && !who?.error}<p class="cq-hint" style="margin: 0;">Its facts, picture and the rest of its discography need its MusicBrainz artist, which none of its albums’ files name yet: Identify again on one of them finds it.</p>{/if}
    </div>
  </div>

  {#if own.length}
    <section class="cq-stack" style="gap: 10px;" aria-label="How far its albums have got">
      <h3 class="cq-h2" style="margin: 0;">How far its albums have got</h3>
      <div class="ap-stats">
        {#each stats as s (s.label)}
          <div class="ap-stat"><span>{s.label}</span><b>{s.n} of {own.length}</b><div class="ap-bar" role="progressbar" aria-label={s.label} aria-valuenow={s.pct} aria-valuemin="0" aria-valuemax="100"><i style="width: {s.pct}%"></i></div></div>
        {/each}
      </div>
      <p class="cq-hint" style="margin: 0;">{facts}</p>
    </section>

    <section class="cq-stack" style="gap: 12px;" aria-label="In your library">
      <h3 class="cq-h2" style="margin: 0;">In your library · {own.length} {own.length === 1 ? 'album' : 'albums'}</h3>
      <div class="ap-grid">
        {#each own as a (a.folder)}
          {@const url = coverShown(a, true)}
          <button type="button" class="ap-card" onclick={() => openAlbum(a.folder)}>
            {#if url}<img class="ap-cover" src={url} alt="" loading="lazy" onerror={() => coverMissed(a, true)} />{:else}<span class="ap-cover is-none">{code(a.title) || 'No cover'}</span>{/if}
            <span class="ap-t">{a.title}</span>
            <span class="ap-m">{a.year ?? 'No year'}{withOthers(a).length ? ` · with ${withOthers(a).join(' & ')}` : ''}</span>
          </button>
        {/each}
      </div>
      {#if on.length}
        <p class="cq-hint" style="margin: 0;">
          Also on {on.length} {on.length === 1 ? 'album' : 'albums'} in your library, as a track artist:
          {#each on as a, i (a.folder)}<button type="button" class="ap-inline" onclick={() => openAlbum(a.folder)}>{a.title}</button>{i < on.length - 1 ? ', ' : '.'}{/each}
        </p>
      {/if}
    </section>
  {/if}

  {#if mbid}
    <section class="cq-stack" style="gap: 12px;" aria-label="Not in your library">
      <div class="ap-dischead">
        <h3 class="cq-h2" style="margin: 0;">Not in your library · from MusicBrainz</h3>
        <button type="button" class="cq-btn cq-btn--quiet" disabled={!releaseTypes.loaded} onclick={() => (typesOpen = true)}>Release types…</button>
      </div>
      {#if !releaseTypes.loaded}
        <ListWait line what="release types" path="/release-types" failed={releaseTypes.failed} again={loadReleaseTypes} />
      {:else if disc.state === 'asking' || disc.state === 'idle'}
        <p class="cq-hint" style="margin: 0;">Asking MusicBrainz…</p>
      {:else if disc.state === 'failed'}
        <p class="cq-hint" style="margin: 0;">{disc.error || 'MusicBrainz couldn’t be asked'}. Open the artist again to try once more.</p>
      {:else if disc.state === 'done' && !others.length}
        <p class="cq-hint" style="margin: 0;">Everything MusicBrainz lists for {name} is in your library.</p>
      {:else if disc.state === 'done' && !kinds.length}
        <p class="cq-hint" style="margin: 0;">None of the {others.length} other releases MusicBrainz lists is of the release types you chose.</p>
      {:else}
        <div class="ap-disc">
          {#each kinds as k (k.head)}
            {@const folded = k.head === 'Singles' && !singles}
            <div class="ap-kind">
              <h4>{k.head} <small>{k.rows.length}</small></h4>
              {#if !folded}
                {#each k.rows as r (r.id)}
                  <div class="ap-rel"><span>{r.year || '—'}</span><span>{r.title}</span><a href={`https://musicbrainz.org/release-group/${r.id}`} target="_blank" rel="noopener noreferrer">MusicBrainz ↗</a></div>
                {/each}
              {/if}
              {#if k.head === 'Singles'}<button type="button" class="ap-more" onclick={() => (singles = !singles)}>{folded ? `Show ${k.rows.length} ${k.rows.length === 1 ? 'single' : 'singles'}` : 'Hide the singles'}</button>{/if}
            </div>
          {/each}
        </div>
        {#if hidden}<p class="cq-hint" style="margin: 0;">{others.length - hidden} shown · {hidden} more hidden by the release types you chose.</p>{/if}
        {#if disc.total > disc.groups.length}<p class="cq-hint" style="margin: 0;">From the first {disc.groups.length} of {disc.total} release groups MusicBrainz lists.</p>{/if}
      {/if}
    </section>
  {/if}
</div>

{#if naming && who?.ways}
  <OneNameSheet {who} close={() => (naming = false)} />
{/if}

{#if typesOpen}
  <ReleaseTypesSheet groups={others} close={() => (typesOpen = false)} />
{/if}

{#if changing}
  <FindArtSheet
    kind="artist"
    {mbid}
    {name}
    heading="Picture and biography of {name}"
    sub="Every service asked at once · the ones ticked are shown for {name} everywhere"
    now={pic}
    bios={it?.detail?.bios ?? (it?.detail?.bio ? [it.detail.bio] : [])}
    bioNow={who?.detail?.bio?.source ?? ''}
    pickNote={foot}
    close={() => (changing = false)}
    done={loadArtists}
  />
{/if}
{#if finding}
  <!-- Every service's pictures and backgrounds (decision 0063). -->
  <FindArtSheet kind="artist" {mbid} {name} sub={`Every service asked at once${mine.length || !who?.folder ? '' : ' · it is written into the artist’s folder'}`} now={pic} pickNote={who && !who.folder ? foot : ''} close={() => (finding = false)} done={loadArtists} />
{/if}

{#if asking && who}
  <ConfirmSheet
    title={`Put back ${name}’s files?`}
    lines={[...(goes ? [goes] : []), ...(comes.length ? [`Your own ${andList(comes)} ${comes.length === 1 ? 'comes' : 'come'} back.`] : []), ...(taken.length ? [`The ${andList(taken)} you had there before stays in the curator: another has that name now.`] : []), 'A file changed since it was written is kept. Nothing found waits to be written again: Artist pictures looks the artist up again when it next runs.']}
    confirm="Put back"
    go={putBack}
    close={() => (asking = false)}
  />
{/if}

<style>
  .ap-page { display: flex; flex-direction: column; gap: 24px; min-width: 0; }
  .ap-head { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 24px; align-items: start; }
  .ap-big { width: 100%; max-width: 200px; aspect-ratio: 1 / 1; border-radius: 50%; object-fit: cover; }
  .ap-big.is-none { display: grid; place-items: center; border: 1px dashed var(--line-strong); color: var(--ink-quiet); font-weight: 600; box-sizing: border-box; }
  .ap-facts { margin: 0; font-size: 14px; color: var(--ink-muted); }
  .ap-ways { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; padding: 12px 14px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); font-size: 15px; }
  .ap-ways p { flex: 1 1 320px; margin: 0; overflow-wrap: anywhere; }
  .ap-links { display: flex; flex-wrap: wrap; gap: 14px; }
  .ap-links a { color: var(--accent-lms); font-weight: 600; font-size: 14px; }
  .ap-bio { margin: 0; color: var(--ink-body); line-height: 1.5; max-width: 70ch; }
  .ap-credit { margin: 0; font-size: 13px; color: var(--ink-quiet); }
  .ap-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
  .ap-stat { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .ap-stat span { font-size: 13px; color: var(--ink-quiet); }
  .ap-stat b { font: 600 15px var(--font-mono); color: var(--ink); }
  .ap-bar { height: 6px; border-radius: 99px; background: rgba(255, 255, 255, 0.08); overflow: hidden; }
  .ap-bar > i { display: block; height: 100%; border-radius: 99px; background: var(--accent-lms); }
  .ap-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 22px 16px; }
  .ap-card { display: flex; flex-direction: column; gap: 5px; min-width: 0; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
  .ap-cover { width: 100%; max-width: 100%; aspect-ratio: 1 / 1; border-radius: 12px; object-fit: cover; }
  .ap-cover.is-none { display: flex; align-items: center; justify-content: center; border: 1px dashed var(--line-strong); color: var(--ink-quiet); font: 700 13px var(--font-mono); box-sizing: border-box; }
  .ap-t { font-weight: 600; font-size: 15px; line-height: 1.3; color: var(--ink); overflow-wrap: anywhere; }
  .ap-m { font-size: 13px; color: var(--ink-quiet); }
  .ap-inline { padding: 0; border: 0; background: none; color: var(--accent-lms); font: inherit; font-weight: 600; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
  .ap-disc { display: flex; flex-direction: column; gap: 16px; }
  .ap-dischead { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; }
  .ap-kind { display: flex; flex-direction: column; gap: 2px; }
  .ap-kind h4 { margin: 0 0 4px; display: flex; gap: 10px; align-items: baseline; font-size: 15px; color: var(--ink); }
  .ap-kind h4 small { font: 600 12px var(--font-mono); color: var(--ink-quiet); }
  .ap-rel { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; gap: 12px; align-items: center; min-height: 44px; border-bottom: 1px solid var(--line); font-size: 15px; color: var(--ink-body); }
  .ap-rel span:first-child { font: 600 13px var(--font-mono); color: var(--ink-quiet); }
  .ap-rel span:nth-child(2) { overflow-wrap: anywhere; }
  .ap-rel a { color: var(--ink-muted); font-size: 13px; }
  .ap-more { align-self: flex-start; min-height: 44px; padding: 0; border: 0; background: none; color: var(--accent-lms); font: inherit; font-size: 14px; font-weight: 700; cursor: pointer; }
  @media (max-width: 999px) { .ap-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 640px) {
    .ap-head { grid-template-columns: minmax(0, 1fr); }
    .ap-big { max-width: 160px; }
    .ap-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 12px; }
  }
</style>
