<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The songs of a mixed folder that go one by one (decision 0130): each beside its file, with
     where it goes, which can be another place for any of them; and those no one is sure of. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { failed, sentence } from '../../lib/toast.svelte.js';
  import { again, tell } from '../../lib/mixed.svelte.js';
  import { mmss } from '../../lib/tags.js';
  import Asking from '../shared/Asking.svelte';

  /** @typedef {import('../../lib/mixed.svelte.js').Song} Song */
  /** @typedef {import('../../lib/loose.svelte.js').Way} Way */
  /** A song MusicBrainz has by the names typed.
   * @typedef {{ recording: string, title: string, artist: string, says: string, length: number | null, album: string, year: number | null }} Hit */
  /** way: where they go but for those told another; collection: what one of the folder's is
   *  called; act: Copy, Move or Use; along: whether a file can go as it is; changed: something of
   *  them was said.
   *  @type {{ pid: number, songs: Song[], look: Song[], way: Way, collection: string, act: string, along: boolean, busy: boolean, press: (what: () => Promise<unknown>) => Promise<void>, changed: () => Promise<unknown> }} */
  let { pid, songs, look, way, collection, act, along, busy, press, changed } = $props();

  const STEP = 200;
  let cap = $state(STEP);
  /** The file a song is looked for, by what, and what came. @type {{ file: string, title: string, artist: string, busy: boolean, songs: Hit[] | null, fault: string } | null} */
  let finding = $state(null);
  /** The song being named, as the file and the recording, until the answer is there. */
  let naming = $state('');

  /** @param {Song} s @param {Way} to */
  function into(s, to) {
    if (to === 'together') return `Into “${collection}”`;
    if (to === 'artist') return `Into ${s.artist ?? 'its artist'}, loose tracks`;
    const first = s.albums?.[0];
    return `Into ${first?.title ?? 'its album'}${first?.year ? `, ${first.year}` : ''}`;
  }
  /** Where a song can go beside where the others do. @param {Song} s */
  function others(s) {
    const [first, ...more] = s.albums ?? [];
    if (!first) return [];
    return [
      ...(way === 'albums' ? more : [first, ...more]).map((a) => /** @type {const} */ ([`albums:${a.album}`, `Into ${a.title}${a.year ? `, ${a.year}` : ''}`])),
      ...(way === 'artist' ? [] : [/** @type {const} */ ([`artist:${first.album}`, into(s, 'artist')])]),
      ...(way === 'together' ? [] : [/** @type {const} */ ([`together:${first.album}`, 'Into one collection'])]),
    ];
  }
  /** @param {Song} s */
  const chosen = (s) => (!s.to || (s.to[0] === way && s.to[1] === s.albums?.[0]?.album) ? '' : s.to === 'stay' ? 'stay' : s.to.join(':'));
  /** @param {string[]} files @param {Record<string, any>} what @param {string} [says] @param {Record<string, any>} [back] */
  const told = (files, what, says, back) => press(async () => (await tell(pid, { files, ...what }, says, back)) && changed());
  /** @param {Song} s @param {string} value */
  function send(s, value) {
    const cut = value.indexOf(':');
    void told([s.file], { to: !value ? null : cut < 0 ? value : [value.slice(0, cut), value.slice(cut + 1)] });
  }

  /** A song to look for, by its own title, else by what the file's name says. @param {string} file @param {string} [own] */
  function find(file, own) {
    if (finding?.file === file) return void (finding = null);
    const words = (file.split('/').pop() ?? file).replace(/\.[^.]+$/, '').replace(/^\d{1,3}[\s._-]+/, '').replace(/_/g, ' ');
    const cut = words.indexOf(' - ');
    finding = { file, title: own ?? (cut < 0 ? words : words.slice(cut + 3)).trim(), artist: cut < 0 ? '' : words.slice(0, cut).trim(), busy: false, songs: null, fault: '' };
  }
  async function search() {
    if (!finding || finding.busy) return;
    const mine = finding;
    finding = { ...mine, busy: true, songs: null, fault: '' };
    const result = await api(`/api/proposals/${pid}/sort/songs`, { file: mine.file, title: mine.title, artist: mine.artist });
    if (finding?.file !== mine.file) return;
    finding = isOk(result.status) ? { ...finding, busy: false, songs: result.data.songs } : { ...finding, busy: false, fault: sentence(result, 'MusicBrainz couldn’t be asked. Try again.') };
  }
  /** Which song a file is; null takes that back. @param {string} file @param {string | null} recording */
  const nameSong = (file, recording) =>
    press(async () => {
      naming = `${file}:${recording ?? ''}`;
      try {
        await name_(file, recording);
      } finally {
        naming = '';
      }
    });
  /** @param {string} file @param {string | null} recording */
  async function name_(file, recording) {
    const result = await api(`/api/proposals/${pid}/sort/song`, { file, recording });
    if (!isOk(result.status)) {
      const why = sentence(result, 'That song couldn’t be read. Try again.');
      if (finding?.file === file) finding = { ...finding, fault: why };
      else failed(result, 'That wasn’t kept');
      return;
    }
    finding = null;
    await Promise.all([again(), changed()]);
  }
  /** @param {string} file */
  const parts = (file) => [file.slice(0, file.lastIndexOf('/') + 1), file.slice(file.lastIndexOf('/') + 1)];
  const all = $derived(songs.length + look.length);
</script>

{#snippet name(/** @type {string} */ file)}{@const [folder, leaf] = parts(file)}<code>{#if folder}<span>{folder}</span><wbr />{/if}{leaf}</code>{/snippet}

<div class="ms">
  {#each look.slice(0, cap) as s (s.file)}
    <div class="ms-song is-look">
      {@render name(s.file)}
      <div>
        {#if s.stray}{[s.title, s.artist].filter(Boolean).join(' · ')}<small>On no track of {s.album ?? 'its album'}</small>
        {:else if s.against}<b class="ms-ask">{s.against.sound} or {s.against.tags}?</b><small>{[s.artist, `its sound is the first by ${s.score}%, its own title says the second`].filter(Boolean).join(' · ')}</small>
        {:else if s.title}<b class="ms-ask">Is it {s.title}?</b><small>{[s.artist, `its sound fits by ${s.score}%`].filter(Boolean).join(' · ')}</small>
        {:else}<b class="ms-ask">Not recognised</b><small>Its sound isn’t known. Find looks for it by its name</small>{/if}
      </div>
      <div class="ms-acts">
        {#if s.title && !s.stray}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} aria-label="Yes, {s.file} is {s.title}" onclick={() => told([s.file], { as: 'right' })}>{s.against ? 'The first' : 'Yes'}</button>{/if}
        <button type="button" class="cq-btn cq-btn--quiet" aria-expanded={finding?.file === s.file} aria-label={s.against ? `The second: find ${s.against.tags}` : `Find the song ${s.file} is`} disabled={busy} onclick={() => find(s.file, s.against?.tags)}>{s.against ? 'The second…' : 'Find…'}</button>
        {#if along}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} aria-label="{act} {s.file} as it is" onclick={() => told([s.file], { as: 'asis' })}>{act} as it is</button>{/if}
        <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} aria-label="Leave {s.file} out" onclick={() => told([s.file], { as: 'left' }, `${parts(s.file)[1]} is left where it is`, { files: [s.file], as: null })}>Leave out</button>
      </div>
      {#if finding?.file === s.file}
        <form class="ms-find" onsubmit={(event) => (event.preventDefault(), search())}>
          <input class="cq-input" aria-label="Title" placeholder="Title" maxlength="300" bind:value={finding.title} />
          <input class="cq-input" aria-label="Artist" placeholder="Artist" maxlength="300" bind:value={finding.artist} />
          <button type="submit" class="cq-btn cq-btn--primary" disabled={finding.busy || busy || !finding.title.trim()}>{finding.busy ? 'Looking…' : 'Search'}</button>
          {#if finding.busy}<p><Asking what="Looking on MusicBrainz…" /></p>{/if}
          {#each finding.songs ?? [] as hit (hit.recording)}
            <div class="ms-hit">
              <div><b>{hit.title}</b> · {hit.artist}<small>{[`from ${hit.album}${hit.year ? ` (${hit.year})` : ''}`, mmss(hit.length), hit.says].filter(Boolean).join(' · ')}</small></div>
              <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} aria-label="It is {hit.title}, by {hit.artist}" onclick={() => nameSong(s.file, hit.recording)}>{#if naming === `${s.file}:${hit.recording}`}<Asking what="Looking it up…" compact />{:else}It is this one{/if}</button>
            </div>
          {/each}
          {#if finding.songs && !finding.songs.length}<p class="cq-hint" role="status">MusicBrainz has no song by that name. {finding.artist.trim() ? 'Check how both are spelled.' : 'Type the artist too.'}</p>{/if}
          {#if finding.fault}<p class="cq-fielderr" role="alert">{finding.fault}</p>{/if}
        </form>
      {/if}
    </div>
  {/each}
  {#each songs.slice(0, Math.max(0, cap - look.length)) as s (s.file)}
    <div class="ms-song">
      {@render name(s.file)}
      <div>{s.asis ? 'Not recognised' : (s.title ?? s.file)}<small>{s.asis ? 'Goes as it is, with the tags it has' : (s.artist ?? '')}</small>{#each s.twice ?? [] as f (f)}<small>Second copy, stays: {f}</small>{/each}</div>
      <div class="ms-acts">
        {#if s.asis}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} aria-label="Undo: {s.file} goes as it is" onclick={() => told([s.file], { as: null })}>Undo</button>
        {:else}
          <select class="cq-input" aria-label="Where {s.title ?? s.file} goes" disabled={busy} value={chosen(s)} onchange={(event) => send(s, event.currentTarget.value)}>
            <option value="">{into(s, way)}</option>
            {#each others(s) as [value, says] (value)}<option {value}>{says}</option>{/each}
            <option value="stay">Leave it here</option>
          </select>
          {#if s.found}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} aria-label="{s.file} isn’t {s.title}" onclick={() => nameSong(s.file, null)}>{#if naming === `${s.file}:`}<Asking what="Looking it up…" compact />{:else}Not this song{/if}</button>{/if}
        {/if}
      </div>
    </div>
  {/each}
</div>
{#if all > cap}<button type="button" class="cq-btn cq-btn--ghost ms-more" onclick={() => (cap += STEP)}>Show {Math.min(STEP, all - cap)} more of {all.toLocaleString('en-GB')}</button>{/if}

<style>
  .ms { container-type: inline-size; border-radius: var(--r-lg); background: rgba(8, 12, 16, 0.3); padding: 2px 16px; }
  .ms-song { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, 290px); gap: 6px 16px; align-items: center; min-height: 64px; padding: 9px 0; border-top: 1px solid var(--line-faint); font-size: 16px; }
  .ms-song:first-child { border-top: 0; }
  code { font: 14px/1.4 var(--font-mono); color: var(--ink-body); overflow-wrap: anywhere; }
  code span { color: var(--ink-quiet); }
  small { display: block; font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .ms-ask { color: var(--accent-warn); }
  .ms-acts { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
  .ms-acts select { flex: 1 1 100%; font-family: var(--font-ui); text-overflow: ellipsis; }
  .ms-acts .cq-btn { min-height: 44px; padding: 0 12px; font-size: 14px; }
  .ms-find { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; padding: 12px 14px; border-radius: var(--r-lg); background: var(--fill-card); }
  .ms-find .cq-input { flex: 1 1 160px; min-width: 0; width: auto; }
  .ms-find p, .ms-hit { flex: 1 1 100%; margin: 0; }
  .ms-hit { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; }
  .ms-more { align-self: flex-start; }
  /* Beside the list of groups, on a window that isn't wide: the song over its file. */
  @container (max-width: 720px) {
    .ms-song { grid-template-columns: minmax(0, 1fr) minmax(0, 250px); }
    .ms-song > div:nth-child(2) { grid-row: 1; }
    .ms-song > code { grid-row: 2; }
    .ms-song > .ms-acts { grid-column: 2; grid-row: 1 / span 2; }
    .ms-song.is-look > :nth-child(-n + 3) { grid-column: 1 / -1; }
    .ms-song.is-look > .ms-acts { grid-row: 3; justify-content: flex-start; }
  }
  @container (max-width: 520px) {
    .ms-song > :nth-child(-n + 3) { grid-column: 1 / -1; }
    .ms-song > .ms-acts { grid-row: 3; justify-content: flex-start; }
  }
</style>
