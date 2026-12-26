<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Remove a library from the curator (decision 0091; Find24.dc.html): what goes, that no music
     file is touched, and what can't be undone any more, said first. It goes at once: what was
     kept of it is cleared afterwards (0093; Find25.dc.html). -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { lib, shownLibrary, libraries, loadLibraries, showLibrary, pokeJobs } from '../../lib/library.svelte.js';
  import { loadProfiles } from '../../lib/profiles.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let what = $state(/** @type {{ folders: number, undo: number, replaced: string[], watched: string | null, sources: string[], jobs: number, writing: string | null } | null} */ (null));
  let busy = $state(false);
  let fault = $state('');
  onMount(async () => {
    dialog?.focus();
    const result = await api(`/api/libraries/${library.id}/removal`);
    if (isOk(result.status)) what = /** @type {any} */ (result.data);
    else fault = sentence(result, 'What would go couldn’t be read. Close this and try again.');
  });

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const places = $derived([library.folder, ...(what?.sources ?? []), what?.watched].filter((p) => !!p));
  const goes = $derived(
    [
      what?.folders ? `${n(what.folders)} ${what.folders === 1 ? 'folder' : 'folders'} as read, what was found for ${what.folders === 1 ? 'it' : 'them'}` : 'what was read of it',
      'its health report',
      what?.jobs ? `its jobs (${what.jobs === 1 ? 'one' : n(what.jobs)} still to do)` : 'its jobs',
      ...(what?.watched ? ['its watched folder'] : []),
    ].reduce((text, part, i, all) => text + (i === 0 ? '' : i === all.length - 1 ? ' and ' : ', ') + part, ''),
  );
  // Up to eight by name; the others are counted.
  const named = $derived.by(() => {
    const all = what?.replaced ?? [];
    const some = all.length > 8 ? [...all.slice(0, 7), `${n(all.length - 7)} more`] : all;
    return some.length > 1 ? `${some.slice(0, -1).join(', ')} and ${some.at(-1)}` : (some[0] ?? '');
  });

  async function remove() {
    if (busy || !what || what.writing) return;
    busy = true;
    fault = '';
    const { id, name, profile } = library;
    const result = await api(`/api/libraries/${id}/remove`, {});
    if (!isOk(result.status)) {
      busy = false;
      fault = sentence(result, 'The library wasn’t removed. Try again.');
      return;
    }
    const shown = shownLibrary()?.id === id;
    // Gone from this page before its libraries are read again; profiles and jobs follow.
    lib.libraries = lib.libraries.filter((l) => l.id !== id && l.source_for !== id && l.watched_for !== id);
    close();
    if (shown && libraries().length) showLibrary(libraries()[0].id);
    // Without a library left, Library offers a new one: profiles, keys and settings stay.
    if (!libraries().length) go('library');
    void Promise.all([loadLibraries(), loadProfiles(), pokeJobs()]);
    say(`${name} removed · no music file was touched${profile ? ` · its profile, ${profile.name}, stays` : ''}`);
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="rl-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={() => !busy && close()}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="rl-title" class="cq-h2" style="overflow-wrap: anywhere;">Remove {library.name}?</h2>
    <p class="cq-sub" style="margin: 0;"><strong>No music file is touched.</strong> Everything in {#each places as place, i (place)}{i === 0 ? '' : i === places.length - 1 ? ' and ' : ', '}<span class="cq-path" style="overflow-wrap: anywhere;">{place}</span>{/each} stays as it is now.</p>
    {#if what}
      <p class="cq-sub" style="margin: 0;">What the curator knows of it goes: {goes}.{library.profile ? ` Its profile, ${library.profile.name}, stays, and so do your keys and settings.` : ''}</p>
      {#if what.undo}<p class="rl-warn">What the curator wrote to {n(what.undo)} of its albums can’t be undone any more.</p>{/if}
      {#if what.replaced.length}
        <p class="rl-warn" style="overflow-wrap: anywhere;">{n(what.replaced.length)} {what.replaced.length === 1 ? 'artist has' : 'artists have'} a picture you put in place of your own: {named}. Yours can be put back only before the library is removed: Put back, on the artist’s page.</p>
      {/if}
      {#if what.writing}<p class="cq-fielderr" role="alert" style="margin: 0;">Its files are being written now ({what.writing}). Wait until it has finished, or pause it in Jobs.</p>{/if}
    {:else if !fault}
      <p class="cq-hint" role="status" style="margin: 0;">Counting what goes…</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--quiet cq-warn" disabled={busy || !what || !!what.writing} onclick={remove}>{busy ? 'Removing…' : 'Remove'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
    </div>
  </div>
</div>

<style>
  .rl-warn {
    margin: 0;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(224, 167, 88, 0.1);
    border: 1px solid rgba(224, 167, 88, 0.4);
  }
</style>
