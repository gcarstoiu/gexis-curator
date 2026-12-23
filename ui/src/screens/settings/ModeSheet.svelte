<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What happens to a library's files: cleaned where they are, or its albums moved or copied
     into another folder, which is the library from then on (decisions 0090, 0092;
     Find24.dc.html). Once albums are there the library stays there: its old folder can be let
     go of, or its albums go the other way. The folder is chosen by browsing (0040). -->
<script>
  import { onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import FilesChoice from '../shared/FilesChoice.svelte';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { api, isOk } from '../../lib/api.js';
  import { lib, landsIn, loadLibraries, showLibrary, shownLibrary, pokeJobs } from '../../lib/library.svelte.js';
  import { loadMoving, forgetSource } from '../../lib/moving.svelte.js';
  import { setMode } from '../../lib/players.svelte.js';

  /** The library, and the folder its music comes from, if it is one's. @type {{ library: import('../../lib/library.svelte.js').Library, source: import('../../lib/library.svelte.js').Library | null, close: () => void }} */
  let { library, source, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  const was = untrack(() => source?.mode ?? 'inplace');
  const wasTo = untrack(() => source?.copy_to ?? '');
  let mode = $state(/** @type {string} */ (was));
  let dest = $state(wasTo);
  let browsing = $state(false);
  let busy = $state(false);
  let fault = $state('');
  // Whether nothing went yet, so the library can be its old folder again, or another; and
  // what could be undone until the old folder is let go of.
  let back = $state(/** @type {boolean | null} */ (null));
  let undos = $state(0);
  onMount(async () => {
    dialog?.focus();
    if (!source) return;
    const [held, goes] = await Promise.all([api(`/api/libraries/${library.id}/sources`), api(`/api/libraries/${source.id}/removal`)]);
    back = isOk(held.status) ? !!held.data.sources.find((/** @type {{ library: number, back: boolean }} */ s) => s.library === source.id)?.back : false;
    undos = isOk(goes.status) ? goes.data.undo : 0;
  });

  const same = $derived(mode === was && (mode === 'inplace' || dest === wasTo));
  const missing = $derived(mode !== 'inplace' && !dest);
  // The old folder let go of: the library is the other one alone.
  const forgets = $derived(!!source && mode === 'inplace' && back === false);
  const into = $derived(mode === 'inplace' ? null : landsIn(dest, library.id));
  const does = $derived(mode === 'copy' ? 'copied' : 'moved');
  const waits = 'Albums whose changes wait to be written are worked out again, with no new look-ups.';
  const says = $derived.by(() => {
    if (same) return 'Pick another way to change it.';
    if (forgets) return `The library is ${library.folder} alone from then on. The curator forgets ${source?.folder}: everything in it stays on disk as it is.`;
    if (source && mode === 'inplace') return `The library is ${source.folder} again, as no album has gone to ${wasTo}. No file is touched. ${waits}`;
    if (source && dest === wasTo) return `Albums in ${wasTo} stay as they are. The ones still in ${source.folder} are ${does} there from now on.`;
    return `${into ? `Its albums go into ${into.name}, and show there. ${library.name} is no library of its own any more.` : `The library is ${dest || 'the new folder'} from now on.`} No file is touched now: the identified albums are ${does} when you say so, in Library, and the rest once you use a release for them. ${waits}`;
  });
  const button = $derived(same ? 'No change' : forgets ? `Keep only ${library.folder}` : mode === 'copy' ? 'Build a clean copy' : mode === 'move' ? 'Move into another folder' : 'Clean in place');

  async function save() {
    if (busy || same || missing) return;
    busy = true;
    fault = '';
    const { name, folder } = library;
    const shown = shownLibrary()?.id === library.id;
    if (forgets && source) {
      const old = source.folder;
      const result = await forgetSource(source.id);
      busy = false;
      if (!isOk(result.status)) {
        fault = sentence(result, 'The change couldn’t be saved. Try again.');
        return;
      }
      close();
      say(`${name} is ${folder} alone · nothing in ${old} was touched`);
      return;
    }
    // Worded before the sheet closes: once closed, it no longer has its library.
    const how = mode === 'inplace' ? `${name} is cleaned in place` : into ? `${name}’s albums go into ${into.name}` : `${name} is ${dest} now · its albums are ${does} there when you say so`;
    const result = await setMode(source?.id ?? library.id, mode, mode === 'inplace' ? null : dest);
    if ('said' in result) {
      busy = false;
      fault = result.said;
      return;
    }
    await loadLibraries();
    if (shown && lib.libraries.some((l) => l.id === result.library)) showLibrary(result.library);
    await Promise.all([loadMoving(), pokeJobs()]);
    busy = false;
    close();
    say(how + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} waiting to be written updated` : ''));
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="mode-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="mode-title" class="cq-h2" style="margin: 0;">Where {library.name}’s albums go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside the one they are in.</p>
      <Explorer purpose="copies" exclude={source?.folder ?? library.folder} pick={(picked) => ((dest = picked.path), (browsing = false), (fault = ''))} cancel={() => (browsing = false)} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="mode-title" class="cq-h2" style="overflow-wrap: anywhere;">What happens to {library.name}’s files</h2>
      <FilesChoice {mode} {dest} readOnly={false} id={library.id} settled={!!source && back === false} change={(to) => ((mode = to), (fault = ''))} browse={() => (browsing = true)} />
      <p class="cq-sub" style="margin: 0; overflow-wrap: anywhere;">{says}</p>
      {#if forgets && undos}
        <p class="mo-warn">What the curator took out of it, {undos === 1 ? '1 album' : `${undos.toLocaleString('en-GB')} albums`}, can’t be undone any more.</p>
      {:else}
        <p class="cq-hint" style="margin: 0;">Albums already written stay where they are, and Undo still returns each one as it was.</p>
      {/if}
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn {forgets ? 'cq-btn--quiet cq-warn' : 'cq-btn--primary'}" style="overflow-wrap: anywhere;" disabled={busy || same || missing || (!!source && back === null)} onclick={save}>{busy ? 'Saving…' : button}</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>

<style>
  .mo-warn {
    margin: 0;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(224, 167, 88, 0.1);
    border: 1px solid rgba(224, 167, 88, 0.4);
  }
</style>
