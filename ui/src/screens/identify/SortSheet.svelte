<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Sort out a folder of loose tracks (decisions 0097 and 0128), as drawn on the canvas page
     "Loose tracks: Sort out again" (DL-sort.dc.html): the albums among them, with their editions
     to choose from; the songs that are unsure, to be ticked; what becomes of the single ones, one
     way for all or another for some; and those not recognised, to be found or taken along.
     Nothing is written before its button; above it stands what goes and what stays. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { WAYS } from '../../lib/loose.svelte.js';
  import { region } from '../../lib/matching.svelte.js';
  import { brief, nothingYet, onIt, sortedOut, whose } from '../../lib/sortOut.js';
  import { onTop } from '../../lib/onTop.js';

  /** @typedef {import('../../lib/sortOut.js').Plan} Plan */
  /** @typedef {import('../../lib/sortOut.js').Song} Song */
  /** @typedef {import('../../lib/sortOut.js').Row} Row */
  /** @typedef {import('../../lib/sortOut.js').Edition} Edition */
  /** @typedef {import('../../lib/loose.svelte.js').Way} Way */
  /** A song MusicBrainz has by the names typed.
   * @typedef {{ recording: string, title: string, artist: string, says: string, length: number | null, album: string, year: number | null }} Hit */
  /** @type {{ proposal: number, folder: string, oneAlbum: () => void, again: () => void, done: () => void, close: () => void }} */
  let { proposal, folder, oneAlbum, again, done, close } = $props();
  // How many of each list show at first, and how many more each time.
  const FIRST = { songs: 6, unsure: 20, unknown: 20, editions: 4 };
  const STEP = 100;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let plan = $state.raw(/** @type {Plan | null} */ (null));
  let chosen = $state(nothingYet('together'));
  let name = $state('');
  let cap = $state({ songs: FIRST.songs, unsure: FIRST.unsure, unknown: FIRST.unknown });
  /** The albums whose every edition shows. @type {Record<string, boolean>} */
  let every = $state({});
  let busy = $state(false);
  let fault = $state('');
  /** Whether the folder is to be identified again first. */
  let stale = $state(false);
  /** The file a song is looked for, by what, and what came. @type {{ file: string, title: string, artist: string, busy: boolean, songs: Hit[] | null, fault: string } | null} */
  let finding = $state(null);

  const at = $derived(`/api/proposals/${proposal}/sort`);
  onMount(async () => {
    dialog?.focus();
    const result = await api(at);
    if (!isOk(result.status)) {
      stale = result.data?.error === 'sorted';
      fault = sentence(result, 'What the folder holds couldn’t be read. Close this and try again.');
      return;
    }
    plan = /** @type {Plan} */ (result.data);
    chosen = nothingYet(plan.way);
    name = plan.name;
  });

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  /** @param {number} x @param {string} one */
  const many = (x, one) => `${n(x)} ${x === 1 ? one : one + 's'}`;
  const leaf = $derived(folder.split('/').pop() || folder);
  const all = $derived(plan ? plan.songs.length + plan.unknown.length : 0);
  const now = $derived(plan ? sortedOut(plan, chosen) : null);
  const unsure = $derived(plan?.songs.filter((s) => s.unsure) ?? []);
  const lands = $derived(plan?.lands ?? null);
  const gone = $derived(lands === 'copy' ? 'copied' : lands === 'move' ? 'moved' : '');
  // Only what is kept together needs a name.
  const named = $derived(!!now?.going.some((s) => s.goes === 'together'));

  const WAY_SAYS = /** @type {[Way, string, string][]} */ ([
    ['together', 'Keep together', 'Keep together'],
    ['albums', 'Own albums', 'In its own album'],
    ['artist', 'By artist', 'By artist'],
  ]);
  const KIND = /** @type {Record<string, string>} */ ({ Compilation: 'compilation', Soundtrack: 'soundtrack', Live: 'live', Remix: 'remixes', 'DJ-mix': 'DJ mix', 'Mixtape/Street': 'mixtape' });
  /** @param {Row} r */
  const by = (r) => [r.album.artist, r.album.year, KIND[r.album.kinds[0]], many(r.songs.length, 'song')].filter(Boolean).join(' · ');
  /** @param {Row} r */
  const side = (r) => (!r.on || r.own ? 'among the single tracks' : r.edition ? `${n(r.has)} of ${many(r.of, 'track')}` : 'Choose the edition');
  /** An edition by where and when it came out. @param {Edition} e */
  const which = (e) => [[region(e.country), e.date === '9999' ? '' : e.date.slice(0, 4)].filter(Boolean).join(', ') || 'Release of an unknown date', e.media].filter(Boolean).join(' · ');
  /** @param {Edition} e */
  const about = (e) => [e.says ? e.says.charAt(0).toUpperCase() + e.says.slice(1) : '', e.tagged ? 'Named by their tags' : ''].filter(Boolean).join(' · ');
  /** How a song was recognised. @param {Song} s */
  const how = (s) => (s.how === 'sound' ? `by its sound${s.score === null ? '' : `, ${s.score}%`}` : s.how === 'found' ? 'found by you' : 'by its tags');
  /** @param {Song} s */
  const song = (s) => [s.title, s.artist].filter(Boolean).join(' · ') || s.file;
  /** Where a single song goes. @param {Song & { album: string, goes: Way | 'stay' }} s */
  function goes(s) {
    if (s.goes === 'stay') return 'stays where it is';
    if (now?.doubles.has(s.file)) return 'stays: another is the same track';
    if (s.goes === 'together') return `in the collection “${name.trim() || leaf}”`;
    const album = plan?.albums[s.album];
    if (!album) return '';
    // Of another album than it was found on, only the folder can be said beforehand.
    const to = s.album === s.of ? s.to[s.goes] : s.goes === 'artist' ? `${whose(s, album)}/Loose tracks` : `${album.artist} / ${album.title}`;
    return to ? `into ${to}` : 'where it is, with new tags';
  }
  const goRest = $derived.by(() => {
    if (!now || !plan) return '';
    const singles = now.going.length;
    const what = [
      now.inAlbums ? `${n(now.inAlbums)} in ${many(now.nAlbums, 'album')}` : '',
      now.homeFiles.size ? `${n(now.homeFiles.size)} to ${many(now.homes.length, 'album')} in Library` : '',
      singles ? `${n(singles)} as ${singles === 1 ? 'a single track' : 'single tracks'}` : '',
      now.along.length ? `${n(now.along.length)} as ${now.along.length === 1 ? 'it is' : 'they are'}` : '',
    ].filter(Boolean);
    const stay = [
      ...now.waiting.slice(0, 3).map((r) => `${n(r.songs.length)} of ${r.album.title}, until you choose its edition`),
      now.waiting.length > 3 ? `the songs of ${many(now.waiting.length - 3, 'more album')}, until you choose their editions` : '',
      now.unsure ? `${n(now.unsure)} unsure` : '',
      now.unknown ? `${n(now.unknown)} not recognised` : '',
      now.doubles.size + plan.same ? `${n(now.doubles.size + plan.same)} the same track as another` : '',
      now.left ? `${n(now.left)} you leave here` : '',
      plan.aside ? `${n(plan.aside)} set aside as damaged` : '',
    ].filter(Boolean);
    const stays = all + plan.aside + plan.same - now.goes;
    return `${what.length ? `${what.join(', ')}. ` : ''}${stay.length ? `${n(stays)} ${stays === 1 ? 'stays' : 'stay'}: ${stay.join(', ')}.` : ''}`;
  });
  const goHead = $derived(!now?.goes ? (gone ? `Nothing is ${gone}.` : 'Nothing is written.') : `${many(now.goes, 'song')} ${gone ? `${now.goes === 1 ? 'is' : 'are'} ${gone}` : now.goes === 1 ? 'gets new tags' : 'get new tags'}:`);
  // What is kept together where it is makes the folder a collection of the library's, which isn't
  // sorted out next: an album that waits for its edition would be a part of it.
  const first = $derived(!lands && named && now ? now.waiting : []);
  // Where the folder is the library itself, what is kept together isn't moved.
  const moved = $derived(!now || lands ? 0 : now.inAlbums + now.homeFiles.size + now.going.filter((s) => s.goes !== 'together').length);
  const button = $derived(busy ? 'Starting…' : !now?.goes ? (lands === 'copy' ? 'Copy' : lands === 'move' ? 'Move' : 'Write tags') : lands === 'copy' ? `Copy ${many(now.goes, 'song')}` : lands === 'move' ? `Move ${many(now.goes, 'song')}` : `Write tags to ${many(now.goes, 'song')}${!moved ? '' : moved === now.goes ? ` and move ${moved === 1 ? 'it' : 'them'}` : `, move ${n(moved)}`}`);

  /** @param {string} at */
  function flipHome(at) {
    chosen.without = chosen.without.includes(at) ? chosen.without.filter((f) => f !== at) : [...chosen.without, at];
  }
  /** Which tracks an album in Library misses. @param {import('../../lib/sortOut.js').Home} h */
  function lacks(h) {
    const discs = h.tracks.some((t) => t.disc > 1);
    const each = h.tracks.map((t) => (discs ? `${t.disc}-${t.track}` : String(t.track)));
    return `${each.length === 1 ? 'track' : 'tracks'} ${each.length === 1 ? each[0] : `${each.slice(0, -1).join(', ')} and ${each[each.length - 1]}`}, which it lacks`;
  }
  function startOver() {
    if (!plan) return;
    chosen = nothingYet(plan.way);
    name = plan.name;
    finding = null;
    fault = '';
  }

  /** A song to look for, by what the file's name says. @param {string} file */
  function look(file) {
    if (finding?.file === file) {
      finding = null;
      return;
    }
    const words = (file.split('/').pop() ?? file).replace(/\.[^.]+$/, '').replace(/^\d{1,3}[\s._-]+/, '').replace(/_/g, ' ');
    const [artist, title] = words.includes(' - ') ? [words.slice(0, words.indexOf(' - ')), words.slice(words.indexOf(' - ') + 3)] : ['', words];
    finding = { file, title: title.trim(), artist: artist.trim(), busy: false, songs: null, fault: '' };
  }
  async function search() {
    if (!finding || finding.busy) return;
    const mine = finding;
    finding = { ...mine, busy: true, songs: null, fault: '' };
    const result = await api(`${at}/songs`, { file: mine.file, title: mine.title, artist: mine.artist });
    if (finding?.file !== mine.file) return;
    finding = isOk(result.status) ? { ...finding, busy: false, songs: result.data.songs } : { ...finding, busy: false, fault: sentence(result, 'MusicBrainz couldn’t be asked. Try again.') };
  }
  /** Which song a file is; null takes that back. @param {string} file @param {string | null} recording */
  async function nameSong(file, recording) {
    if (busy) return;
    busy = true;
    fault = '';
    const result = await api(`${at}/song`, { file, recording });
    busy = false;
    if (!isOk(result.status)) {
      const why = sentence(result, 'That song couldn’t be read. Try again.');
      if (finding?.file === file) finding = { ...finding, fault: why };
      else fault = why;
      return;
    }
    plan = /** @type {Plan} */ (result.data);
    finding = null;
  }
  const found = $derived(plan?.songs.filter((s) => s.how === 'found') ?? []);

  async function write() {
    if (busy || !plan || !now) return;
    if (named && !name.trim()) {
      fault = 'Write a name for the collection.';
      return;
    }
    busy = true;
    fault = '';
    const result = await api(at, { ...(plan.ask ? { way: chosen.way } : {}), ...(named ? { name } : {}), ...now.body });
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'Nothing was written. Try again.');
      return;
    }
    // Worded before the sheet closes: once closed, it no longer has its folder.
    const said = startedOf(result.data.job, leaf);
    done();
    close();
    say(`${said} · progress in Jobs`);
  }
  async function leaveRest() {
    if (busy) return;
    busy = true;
    const result = await api(`${at}/rest`, {});
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The folder stays as it is. Try again.');
      return;
    }
    done();
    close();
    say(`${leaf} is done with · ${many(result.data.left, 'song')} left where ${result.data.left === 1 ? 'it is' : 'they are'}`);
  }
</script>

{#snippet box(/** @type {boolean} */ on, /** @type {string} */ label, /** @type {() => void} */ flip)}
  <button type="button" class="srt-ck" role="checkbox" aria-checked={on ? 'true' : 'false'} aria-label={label} disabled={busy} onclick={flip}><i class={on ? 'is-on' : ''} aria-hidden="true">{on ? '✓' : ''}</i></button>
{/snippet}
{#snippet more(/** @type {number} */ total, /** @type {'songs' | 'unsure' | 'unknown'} */ list)}
  {#if total > cap[list]}
    <button type="button" class="cq-btn cq-btn--quiet srt-more" onclick={() => (cap[list] = total - cap[list] > STEP + 20 ? cap[list] + STEP : total)}>{total - cap[list] > STEP + 20 ? `Show ${n(STEP)} more of ${n(total)}` : `Show all ${n(total)}`}</button>
  {/if}
{/snippet}

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--wide srt" role="dialog" aria-modal="true" aria-labelledby="srt-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !busy && close()}>
  <div class="srt-top">
    <div style="min-width: 0;">
      <h2 id="srt-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">Loose tracks in {leaf}</h2>
      {#if plan}<p class="cq-sub" style="margin: 4px 0 0;">{many(all, 'song')}, each looked at on its own.{plan.went ? ` ${n(plan.went)} went already.` : ''}</p>{/if}
    </div>
    <div class="cq-row" style="flex-wrap: nowrap;">
      {#if plan && !plan.went}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => (close(), oneAlbum())}>It is one album</button>{/if}
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Close</button>
    </div>
  </div>
  {#if plan && now}
    {#if now.rows.length}
      <section class="srt-sec">
        <h3>Albums among them</h3>
        <p>From {many(plan.limits.files, 'song')} on. A ticked one becomes an album of its own; the songs of the others are among the single tracks.</p>
        <div class="srt-card">
          {#each now.rows as r (r.key)}
            {@const shown = every[r.key] ? r.album.editions : brief(r.album.editions, FIRST.editions)}
            <div class="srt-row">
              <div class="srt-main">
                {@render box(r.on, `${r.album.title} becomes an album of its own`, () => (chosen.ticks[r.key] = !r.on))}
                <div class="srt-what"><strong>{r.album.title}</strong><small>{by(r)}</small></div>
                <span class={r.on && !r.own && !r.edition ? 'srt-ask' : 'srt-n'}>{side(r)}</span>
              </div>
              {#if r.on && r.switches}
                <div class="srt-in">
                  <small>{r.songs.length === 1 ? 'This song is' : `These ${n(r.songs.length)} songs are`} also on {r.songs.length === 1 ? 'its artist’s' : 'their artists’'} own albums.</small>
                  <div class="cq-seg srt-seg" role="group" aria-label="Which albums the songs of {r.album.title} are from">
                    <button type="button" class={r.own ? '' : 'is-on'} aria-pressed={!r.own} disabled={busy} onclick={() => (chosen.own[r.key] = false)}>This {KIND[r.album.kinds[0]] === 'compilation' || !r.album.kinds.length ? 'compilation' : 'album'}</button>
                    <button type="button" class={r.own ? 'is-on' : ''} aria-pressed={r.own} disabled={busy} onclick={() => (chosen.own[r.key] = true)}>Their own albums</button>
                  </div>
                </div>
              {/if}
              {#if r.on && !r.own && r.album.editions.length > 1}
                <div class="srt-in" role="radiogroup" aria-label="Which edition of {r.album.title}">
                  <small>Which edition do you have?</small>
                  {#each shown as e (e.release)}
                    {@const on = r.edition?.release === e.release}
                    <button type="button" class="srt-ed {on ? 'is-on' : ''}" role="radio" aria-checked={on ? 'true' : 'false'} disabled={busy} onclick={() => (chosen.edition[r.key] = e.release)}
                      ><i aria-hidden="true"></i><span>{which(e)}{#if about(e)}<small>{about(e)}</small>{/if}</span><span class="srt-n">{n(onIt(e, r.songs))} of {many(e.tracks, 'track')}</span></button
                    >
                  {/each}
                  {#if r.album.editions.length > shown.length}<button type="button" class="cq-btn cq-btn--quiet srt-more" onclick={() => (every[r.key] = true)}>Show all {n(r.album.editions.length)} editions</button>{/if}
                </div>
              {/if}
            </div>
          {/each}
        </div>
      </section>
    {/if}
    {#if plan.homes.length}
      <section class="srt-sec">
        <h3>Missing from albums in Library</h3>
        <p>Each goes into that album’s folder, with its tags. Unticked, it goes with the others.</p>
        <div class="srt-card">
          {#each plan.homes as h (h.folder)}
            <div class="srt-row">
              <div class="srt-main">
                {@render box(!chosen.without.includes(h.folder), `${h.title} gets what it lacks`, () => flipHome(h.folder))}
                <div class="srt-what"><strong>{h.title}</strong><small>{[h.artist, h.year, lacks(h)].filter(Boolean).join(' · ')}</small></div>
                <span class="srt-n">{many(h.tracks.length, 'song')}</span>
              </div>
            </div>
          {/each}
        </div>
      </section>
    {/if}
    {#if unsure.length}
      <section class="srt-sec">
        <h3>Not sure about these</h3>
        <p>Tick those that are right. The others stay where they are.</p>
        <div class="srt-card">
          {#each unsure.slice(0, cap.unsure) as s (s.file)}
            <div class="srt-row">
              <div class="srt-main">
                {@render box(!!chosen.sure[s.file], `${song(s)} is right`, () => (chosen.sure[s.file] = !chosen.sure[s.file]))}
                <div class="srt-what"><span>{song(s)} · from {plan.albums[s.of].title}</span><small class="cq-path">{s.file}</small></div>
                <span class="srt-how">{how(s)}</span>
              </div>
            </div>
          {/each}
        </div>
        {@render more(unsure.length, 'unsure')}
      </section>
    {/if}
    {#if now.singles.length}
      <section class="srt-sec">
        <h3>{now.singles.length === 1 ? 'The single track' : `The ${n(now.singles.length)} single tracks`}</h3>
        {#if plan.ask}
          <p>One way for all of them. Any song can go another way.</p>
          <div class="cq-seg srt-seg" role="group" aria-label="What becomes of the single tracks">
            {#each WAY_SAYS as [id, title] (id)}<button type="button" class={chosen.way === id ? 'is-on' : ''} aria-pressed={chosen.way === id} disabled={busy} onclick={() => (chosen.way = id)}>{title}</button>{/each}
          </div>
          <p>{WAYS.find(([id]) => id === chosen.way)?.[2]}{chosen.way === plan.way ? ' The library’s setting.' : ''}</p>
        {:else}
          <p><strong>{WAYS.find(([id]) => id === plan?.way)?.[1]}</strong>, as this library’s setting says. {WAYS.find(([id]) => id === plan?.way)?.[2]} Settings → Libraries can change it, or have it asked for each folder.</p>
        {/if}
        {#if named && plan.joins}
          <p>They join the collection “{name}”, which others of the folder went to.</p>
        {:else if named}
          <div class="cq-field"><label class="cq-label" for="srt-name">The collection’s name</label><input id="srt-name" class="cq-input" maxlength="200" disabled={busy} bind:value={name} /></div>
        {/if}
        <div class="srt-card">
          {#each now.singles.slice(0, cap.songs) as s (s.file)}
            <div class="srt-song">
              <div class="srt-what" title="{s.file} · {how(s)}"><span>{song(s)}</span><small>{goes(s)}</small></div>
              <select class="cq-input {chosen.each[s.file] ? 'is-own' : ''}" aria-label="What becomes of {song(s)}" disabled={busy} value={chosen.each[s.file] ?? ''} onchange={(event) => { const way = event.currentTarget.value; if (way) chosen.each[s.file] = /** @type {Way | 'stay'} */ (way); else delete chosen.each[s.file]; }}>
                <option value="">Like the others</option>
                {#if plan.ask}{#each WAY_SAYS as [id, , one] (id)}<option value={id}>{one}</option>{/each}{/if}
                <option value="stay">Leave it here</option>
              </select>
            </div>
          {/each}
        </div>
        {@render more(now.singles.length, 'songs')}
      </section>
    {/if}
    {#if plan.unknown.length || found.length}
      <section class="srt-sec">
        <h3>Not recognised</h3>
        <p>They stay where they are, unless you name them{lands ? ' or take them along' : ''}.</p>
        <div class="srt-card">
          {#each found as s (s.file)}
            <div class="srt-row">
              <div class="srt-one">
                <div class="srt-what"><span class="cq-path">{s.file}</span><small>{song(s)}: found by you</small></div>
                <div class="srt-acts"><button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => nameSong(s.file, null)}>Undo</button></div>
              </div>
            </div>
          {/each}
          {#each plan.unknown.slice(0, cap.unknown) as f (f)}
            {@const along = !!chosen.along[f]}
            <div class="srt-row">
              <div class="srt-one">
                <div class="srt-what"><span class="cq-path">{f}</span><small>{along ? 'goes along with the tags it has' : 'stays where it is'}</small></div>
                <div class="srt-acts">
                  {#if !along}<button type="button" class="cq-btn cq-btn--quiet" aria-expanded={finding?.file === f} disabled={busy} onclick={() => look(f)}>Find the song…</button>{/if}
                  {#if lands}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => { chosen.along[f] = !along; if (finding?.file === f) finding = null; }}>{along ? 'Undo' : 'Take it along as it is'}</button>{/if}
                </div>
              </div>
              {#if finding?.file === f}
                <form class="srt-find" onsubmit={(event) => (event.preventDefault(), search())}>
                  <input class="cq-input" aria-label="Title" placeholder="Title" maxlength="300" bind:value={finding.title} />
                  <input class="cq-input" aria-label="Artist" placeholder="Artist" maxlength="300" bind:value={finding.artist} />
                  <button type="submit" class="cq-btn cq-btn--primary" disabled={finding.busy || busy || !finding.title.trim()}>{finding.busy ? 'Looking…' : 'Find'}</button>
                  {#each finding.songs ?? [] as hit (hit.recording)}
                    <div class="srt-hit"><div class="srt-what"><span>{hit.title} · {hit.artist}</span><small>{[`from ${hit.album}${hit.year ? ` (${hit.year})` : ''}`, hit.length ? `${Math.floor(hit.length / 60)}:${String(hit.length % 60).padStart(2, '0')}` : '', hit.says].filter(Boolean).join(' · ')}</small></div><button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => nameSong(f, hit.recording)}>That’s it</button></div>
                  {/each}
                  {#if finding.songs && !finding.songs.length}<p class="srt-none" role="status">MusicBrainz has no song by that name. {finding.artist.trim() ? 'Check how both are spelled.' : 'Type the artist too.'}</p>{/if}
                  {#if finding.fault}<p class="cq-fielderr srt-none" role="alert">{finding.fault}</p>{/if}
                </form>
              {/if}
            </div>
          {/each}
        </div>
        {@render more(plan.unknown.length, 'unknown')}
        {#if lands && now.unknown > 1}<button type="button" class="cq-btn cq-btn--quiet srt-more" disabled={busy} onclick={() => { chosen.along = Object.fromEntries((plan?.unknown ?? []).map((f) => [f, true])); finding = null; }}>Take all {n(now.unknown)} along as they are</button>{/if}
      </section>
    {/if}
    <p class="cq-hint" style="margin: 0;">Undo puts all of it back: it is in the Changes of each album this makes, in Library.</p>
  {:else if !fault}
    <p class="cq-hint" role="status" style="margin: 0;">Working out what the folder holds…</p>
  {/if}
  <div class="srt-foot">
    {#if plan}<p aria-live="polite"><strong>{goHead}</strong> {goRest}</p>{/if}
    {#if first.length}<p><strong>Choose the edition of {first.length === 1 ? first[0].album.title : many(first.length, 'album')} first, or untick {first.length === 1 ? 'it' : 'them'}.</strong> What is kept together here is one collection from then on, with all that is left in the folder.</p>{/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="srt-acts">
      {#if stale}
        <button type="button" class="cq-btn cq-btn--primary" onclick={() => (close(), again())}>Identify again</button>
      {:else if plan}
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !now?.goes || first.length > 0} onclick={write}>{button}</button>
        <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={startOver}>Start over</button>
        {#if plan.ends}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={leaveRest}>Leave the rest here</button>{/if}
      {/if}
    </div>
  </div>
</div>

<style>
  .srt { width: min(860px, calc(100% - 32px)); gap: 22px; padding-bottom: 0; }
  .srt-top { display: flex; flex-wrap: wrap; gap: 6px 12px; justify-content: space-between; align-items: flex-start; }
  .srt-top > :first-child { flex: 1 1 240px; }
  .srt-sec { display: flex; flex-direction: column; gap: 10px; }
  .srt-sec h3 { margin: 0; font-size: 18px; }
  .srt-sec p, .srt-foot p { margin: 0; font-size: 15px; line-height: var(--lh-body); color: var(--ink-body); }
  .srt-sec strong, .srt-foot strong { color: var(--ink); }
  .srt-card { border: 1px solid var(--line-strong); border-radius: var(--r-lg); background: var(--fill-card); overflow: hidden; }
  .srt-row { display: flex; flex-direction: column; gap: 10px; padding: 12px 16px; border-top: 1px solid var(--line); }
  .srt-row:first-child, .srt-song:first-child { border-top: 0; }
  .srt-main { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 6px 14px; align-items: center; }
  .srt-ck { width: 44px; height: 44px; margin: -6px -8px; padding: 0; border: 0; background: none; display: grid; place-items: center; cursor: pointer; }
  .srt-ck i { width: 24px; height: 24px; box-sizing: border-box; border-radius: 7px; border: 2px solid var(--ink-quiet); display: grid; place-items: center; font: 700 15px var(--font-mono); color: #10201b; }
  .srt-ck .is-on { background: var(--accent-lms); border-color: var(--accent-lms); }
  .srt-what { display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: 15px; overflow-wrap: anywhere; }
  .srt-what strong { font-size: 16px; }
  .srt-what small, .srt-in > small, .srt-ed small { font-size: 14px; color: var(--ink-quiet); }
  .srt-n { font: 600 14px var(--font-mono); color: var(--ink-body); text-align: right; white-space: nowrap; }
  .srt-how, .srt-ask { font-size: 14px; font-weight: 700; padding: 5px 11px; border-radius: 99px; white-space: nowrap; border: 1px solid var(--line-strong); color: var(--ink-body); }
  .srt-ask { background: #e0a758; border-color: #e0a758; color: #1d1406; }
  .srt-in { display: flex; flex-direction: column; gap: 8px; margin-left: 38px; }
  .srt-seg { align-self: flex-start; }
  .srt-seg .is-on { background: var(--accent-lms); color: #10201b; }
  .srt-ed { display: grid; grid-template-columns: 22px minmax(0, 1fr) auto; gap: 10px; align-items: center; min-height: 48px; padding: 6px 14px; border-radius: var(--r-md); border: 1px solid var(--line-strong); background: none; color: var(--ink); font: inherit; font-size: 15px; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .srt-ed.is-on { border-color: var(--accent-lms); background: rgba(126, 214, 188, 0.08); }
  .srt-ed small { display: block; }
  .srt-ed i { width: 18px; height: 18px; box-sizing: border-box; border-radius: 50%; border: 2px solid var(--ink-quiet); }
  .srt-ed.is-on i { border: 6px solid var(--accent-lms); }
  .srt-song { display: grid; grid-template-columns: minmax(0, 1fr) 210px; gap: 6px 14px; align-items: center; padding: 9px 16px; border-top: 1px solid var(--line); }
  .srt-song select { min-height: 44px; font-family: inherit; font-size: 15px; }
  .srt-song select.is-own { border-color: #8fc4d8; color: #8fc4d8; }
  .srt-one { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; }
  .srt-one > .srt-what { flex: 1 1 240px; }
  .srt-acts { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; min-width: 0; }
  .srt-find { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.28); }
  .srt-find input { flex: 1 1 180px; min-width: 0; }
  .srt-hit { flex: 1 1 100%; display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; }
  .srt-hit .srt-what { flex: 1 1 240px; }
  .srt-none { flex: 1 1 100%; }
  .srt-more { align-self: flex-start; }
  .srt-foot { position: sticky; bottom: 0; display: flex; flex-direction: column; gap: 10px; margin: 0 -24px; padding: 14px 24px 18px; background: var(--bg-panel); border-top: 1px solid var(--line-strong); }
  @media (hover: hover) {
    .srt-ed:hover { background: var(--fill-raised); }
  }
  @media (max-width: 640px) {
    .srt { padding: 18px 16px 0; }
    .srt-foot { margin: 0 -16px; padding: 12px 16px; }
    .srt-foot p { font-size: 14px; }
    .srt-main { grid-template-columns: auto minmax(0, 1fr); }
    .srt-main > .srt-n, .srt-main > .srt-ask, .srt-main > .srt-how { grid-column: 2; justify-self: start; text-align: left; }
    .srt-row, .srt-song { padding-left: 12px; padding-right: 12px; }
    .srt-in { margin-left: 0; }
    .srt-seg { align-self: stretch; display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); }
    .srt-seg button { padding: 4px 6px; line-height: 1.2; min-height: 48px; }
    .srt-ed { grid-template-columns: 22px minmax(0, 1fr); }
    .srt-ed .srt-n { grid-column: 2; text-align: left; }
    .srt-song { grid-template-columns: minmax(0, 1fr); }
    .srt-one .srt-acts { flex: 1 1 100%; }
    .srt-one .cq-btn, .srt-foot .cq-btn--primary { flex: 1 1 auto; padding: 0 12px; }
    .srt-find button { flex: 1 1 100%; }
  }
</style>
