<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The question before any Undo of the albums' changes (History, and an album's own Changes):
     the service says what an Undo would do, what is undone with it and what stays, and nothing
     starts until it has answered. A sheet that scrolls keeps its buttons in sight. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { onTop } from '../../lib/onTop.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import { whenSaid } from '../../lib/history.svelte.js';

  /**
   * @typedef {{ how: string, albums: number, songs?: number, title?: string | null, files?: number | null, from?: string | null, what?: string[], typed?: boolean, when?: string,
   *   later?: { title: string, artist?: string, writes: { job: number, act: string, when: string }[] }[], more?: number,
   *   stays?: { title: string, why: string }[], seen?: number }} Question
   */

  /** question: the path that asks. go: sends it with what was asked (`seen`); gives the service's words where it was refused, and the sheet stays.
   * @type {{ question: string, title: string, go: (along: number) => Promise<string | void>, close: () => void }} */
  let { question, title, go, close } = $props();

  let q = $state(/** @type {Question | null} */ (null));
  /** 'reading' until answered; 'failed' where the curator gave none; 'refused' where it said why it can't be done. */
  let phase = $state(/** @type {'reading' | 'read' | 'failed' | 'refused'} */ ('reading'));
  let said = $state('');
  let refused = $state('');
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function ask() {
    phase = 'reading';
    const { status, data } = await api(question);
    if (isOk(status)) [q, phase] = [/** @type {Question} */ (data), 'read'];
    else if (status >= 400 && status < 500 && typeof data?.message === 'string') [said, phase] = [sentence({ status, data }, ''), 'refused'];
    else [said, phase] = [sentence({ status, data }, status === 0 ? '' : 'The curator answered with an error.'), 'failed'];
  }
  onMount(() => void ask());

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const many = (/** @type {number} */ x, /** @type {string} */ one) => `${n(x)} ${x === 1 ? one : `${one}s`}`;

  /** What a write was, in a sentence about what goes back; the keys are the service's. */
  const WORDS = /** @type {Record<string, string>} */ ({
    identify: 'release tags', tags: 'release tags', sort: 'tags and names', edit: 'tags', names: 'artists’ names', rename: 'names', clean: 'tags',
    covers: 'covers', lyrics: 'lyrics', sound: 'tempo, key and moods', together: 'tags and names', changes: 'changes', move: 'tags and names', copy: 'tags and names',
  });
  /** @param {string[]} words */
  const listed = (words) => (words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`);

  const one = $derived(!!q && q.albums === 1 && !(q.songs && q.songs > 1));
  /** The albums it is of: "Corner Shop", or "4 albums". */
  const who = $derived(q ? q.songs ? many(q.songs, 'single song') : (one ? (q.title ?? 'the album') : many(q.albums, 'album')) : '');
  /** What an Undo does, in a sentence. */
  const does = $derived.by(() => {
    if (!q) return '';
    const from = q.from ?? (one ? 'the folder it came from' : 'the folders they came from');
    const files = q.files ?? 0;
    if (q.how === 'copy') return `The ${one ? 'copy' : 'copies'} of ${who} ${one ? 'is' : 'are'} deleted from the library: ${many(files, 'file')}, and what was added to ${one ? 'it' : 'them'} since. The ${one ? 'original stays' : 'originals stay'} in ${from}, unchanged.${q.typed ? ` The tags you typed into ${one ? 'it' : 'them'} go too.` : ''}`;
    if (q.how === 'move') return `${who} ${one ? 'leaves' : 'leave'} the library and ${one ? 'goes' : 'go'} back to ${from}, with the tags and names ${one ? 'it' : 'they'} had there.`;
    if (q.how === 'sort') return `${many(files, 'file')} ${files === 1 ? 'goes' : 'go'} back to ${q.from ?? 'the folder they came out of'}, with the tags and names they had.`;
    if (q.how === 'aside') return `${files === 1 ? 'The copy' : 'The copies'} in quarantine ${files === 1 ? 'is' : 'are'} deleted: ${many(files, 'file')}. ${files === 1 ? 'The original stays' : 'The originals stay'} in ${q.from ?? 'the folder they came from'}.`;
    if (q.how === 'artists') return `The pictures and biographies written for ${one ? (q.title ?? 'the artist') : many(q.albums, 'artist')} are removed, and what was there before comes back.`;
    const words = listed((q.what ?? []).map((w) => WORDS[w] ?? 'changes').filter((w, i, all) => all.indexOf(w) === i));
    // One album has one cover; all else is many.
    const cover = one && words === 'covers';
    return `The ${cover ? 'cover' : words || 'changes'} of ${who} ${cover ? 'goes back to what it was' : 'go back to what they were'} before ${q.when ? whenSaid(q.when) : 'then'}.${q.later?.length ? '' : ' Anything done later stays.'}`;
  });
  const stays = $derived(q?.stays ?? []);
  const later = $derived(q?.later ?? []);
  /** Of one album, that what was done to others goes too: a track of it lies in theirs, say. */
  const others = $derived(one && later.some((l) => l.title !== q?.title));
  /** Nothing can go back at all. */
  const nothing = $derived(phase === 'refused' || (!!q && q.albums === 0));
  const ready = $derived(phase === 'read' && !nothing);

  async function run() {
    if (busy || !ready || !q) return;
    busy = true;
    refused = '';
    try {
      const problem = await go(q.seen ?? 0);
      if (problem === undefined) return close();
      refused = problem;
      // What it said is out of date: ask again.
      await ask();
    } finally {
      busy = false;
    }
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal us" role="dialog" aria-modal="true" aria-labelledby="us-title" aria-busy={phase === 'reading'} tabindex="-1" bind:this={dialog} use:onTop={close}>
  <div class="us-body">
    <h2 id="us-title" class="cq-h2">{nothing ? 'This can’t be undone' : title}</h2>
    {#if phase === 'reading'}
      <p class="cq-sub" role="status" style="margin: 0;">Looking at what was done since…</p>
    {:else if phase === 'failed'}
      <p class="cq-sub cq-warn" role="alert" style="margin: 0;">{said ? `It couldn’t be looked at. ${said}` : 'It couldn’t be looked at: the curator didn’t answer.'} Nothing was changed.</p>
    {:else if phase === 'refused'}
      <p class="cq-sub" style="margin: 0;">{said}</p>
    {:else if q}
      {#if !nothing}<p class="cq-sub us-p">{does}</p>{/if}
      {#if later.length}
        <p class="cq-sub us-p">{others ? 'What was done later is undone too, also to albums that share files with it:' : `What was done to ${one ? 'it' : 'them'} later is undone too:`}</p>
        <ul class="us-list" aria-label="Done later">
          {#each later as l, i (i)}
            <li>
              {#if !one || later.length > 1 || l.title !== q.title}<b>{l.title}</b>{/if}
              <small>{listed(l.writes.map((w) => `${w.act} (${whenSaid(w.when)})`))}</small>
            </li>
          {/each}
        </ul>
        {#if q.more}<p class="cq-hint us-p">and {many(q.more, 'more album')}</p>{/if}
      {/if}
      {#if stays.length}
        <p class="cq-sub us-p">{many(stays.length, 'album')} {stays.length === 1 ? 'stays' : 'stay'} as {stays.length === 1 ? 'it is' : 'they are'}:</p>
        <ul class="us-list" aria-label="Stays as it is">
          {#each stays as s, i (i)}<li><b>{s.title}</b><small>{s.why}</small></li>{/each}
        </ul>
      {/if}
    {/if}
    {#if refused}<p class="cq-sub cq-warn us-p" role="alert">{refused}</p>{/if}
  </div>
  <div class="cq-row us-foot">
    <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>{ready ? 'Cancel' : 'Close'}</button>
    {#if phase !== 'refused' && !(q && q.albums === 0)}
      <button type="button" class="cq-btn cq-btn--primary" disabled={!ready || busy} onclick={run}>Undo</button>
    {/if}
    {#if phase === 'failed'}<button type="button" class="cq-btn cq-btn--quiet" onclick={ask}>Try again</button>{/if}
  </div>
</div>

<style>
  .us { gap: 0; padding: 0; overflow: hidden; display: flex; flex-direction: column; outline: none; }
  .us-body { display: flex; flex-direction: column; gap: 14px; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 24px 24px 16px; scrollbar-width: thin; scrollbar-color: var(--line-strong) transparent; }
  .us-body > :global(*) { flex: none; }
  .us-p { margin: 0; color: var(--ink-body); overflow-wrap: anywhere; }
  .us-foot { flex: none; justify-content: flex-end; padding: 12px 24px 24px; gap: 10px; }
  .us-list { margin: 0; padding: 4px 14px; list-style: none; border-radius: 12px; background: var(--fill-card); box-shadow: inset 0 0 0 1px var(--line); }
  .us-list li { padding: 9px 0; min-width: 0; }
  .us-list li + li { border-top: 1px solid var(--line); }
  .us-list b { display: block; font-weight: 600; overflow-wrap: anywhere; }
  .us-list small { color: var(--ink-muted); font-size: 15px; overflow-wrap: anywhere; }
  @media (max-width: 600px) {
    .us { left: 0; top: auto; bottom: 0; transform: none; width: 100vw; max-height: 88dvh; border-radius: 22px 22px 0 0; }
    .us-body { padding: 20px 16px 12px; }
    .us-foot { padding: 10px 16px 16px; }
    .us-foot :global(.cq-btn) { flex: 1 1 auto; }
  }
</style>
