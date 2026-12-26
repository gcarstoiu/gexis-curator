<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library's watched folder for new music (Findings9.dc.html, canvas version 136; George's
     rc.9 findings, decision 0056): where new albums land, and how often to look. -->
<script>
  import { onDestroy, onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { setWatch, unopened } from '../../lib/library.svelte.js';
  import { TEMPLATE } from '../../lib/names.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  const was = untrack(() => library.watch ?? null);
  let on = $state(!!was?.folder);
  let folder = $state(was?.folder ?? '');
  let every = $state(was?.every ?? 5);
  let browsing = $state(false);
  let busy = $state(false);
  let fault = $state('');
  // It can be closed before the answer is here, and another sheet open in its place.
  let here = true;
  onDestroy(() => (here = false));
  /** How the folder watched now stands: why its albums wait, and its files that can't be opened. */
  let stands = $state.raw(/** @type {import('../../lib/library.svelte.js').Watch | null} */ (null));
  onMount(async () => {
    dialog?.focus();
    if (!was?.folder) return;
    const { status, data } = await api(`/api/libraries/${library.id}/watch`);
    if (isOk(status)) stands = /** @type {import('../../lib/library.svelte.js').Watch} */ (data);
  });

  const EVERY = [
    [1, 'Every minute'],
    [5, 'Every 5 minutes'],
    [15, 'Every 15 minutes'],
    [60, 'Every hour'],
  ];
  const same = $derived(on ? folder === (was?.folder ?? '') && every === (was?.every ?? 5) : !was?.folder);

  async function save() {
    if (busy || same || (on && !folder)) return;
    busy = true;
    const result = await setWatch(library.id, on ? folder : null, every);
    busy = false;
    if (!result.ok) {
      fault = result.fault ?? '';
      return;
    }
    say(on ? `Watching ${folder} · new albums are identified, and move into ${library.name} once their release is used` : `${library.name} no longer watches a folder`);
    if (here) close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="wf-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing}
    <Explorer purpose="library" exclude={library.folder} start={folder} pick={(chosen) => ((folder = chosen.path), (browsing = false), (fault = ''))} cancel={() => (browsing = false)} />
  {:else}
    <div class="cq-stack" style="gap: 16px;">
      <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
        <h2 id="wf-title" class="cq-h2" style="min-width: 0; overflow-wrap: anywhere;">Watched folder for {library.name}</h2>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
      </div>
      <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => ((on = !on), (fault = ''))}
        ><span class="cq-check__box" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"
          ><strong>Watch a folder for new music</strong><span class="cq-hint">Such as where downloads or rips land. It must be outside {library.folder}.</span></span
        ></button
      >
      {#if on}
        <div class="wf-folder">
          {#if folder}<span class="cq-path" style="color: var(--ink); overflow-wrap: anywhere;">{folder}</span>{:else}<span class="cq-hint">No folder chosen yet</span>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = true)}>{folder ? 'Choose another…' : 'Choose a folder…'}</button>
        </div>
        <div class="cq-stack" style="gap: 8px;">
          <span class="gx-label">Look for new albums</span>
          <div class="cq-seg" role="group" aria-label="How often">
            {#each EVERY as [n, label] (n)}
              <button type="button" class={every === n ? 'is-on' : ''} aria-pressed={every === n ? 'true' : 'false'} onclick={() => (every = Number(n))}>{label}</button>
            {/each}
          </div>
        </div>
        <span class="gx-label">What happens to a new album</span>
        <ol class="wf-steps">
          <li>Once its files have stopped changing for 2 minutes, it is checked and identified, like any folder of {library.name}.</li>
          <li>A sure release waits in Identify for Use, or is written when identifying ends, as the library’s profile says. For the others, you pick the release in Identify.</li>
          <li>Written, it is tagged and moved into {library.folder} by {library.name}’s names, {library.template || TEMPLATE}. The emptied folder is removed.</li>
          <li>Until then it stays where it is, shown as Incoming for {library.name} in the library picker. So does an album already in {library.name} under the same name: it is never merged.</li>
        </ol>
      {:else if was?.folder}
        <p class="cq-sub" style="margin: 0;">Saved, {was.folder} is no longer watched. Albums still there stay as they are; what waits for them in Identify, or to be written, is dropped.</p>
      {/if}
      {#if on && stands && folder === stands.folder}
        {#each [stands.fault, stands.unopened?.length ? unopened(stands.unopened) : ''].filter(Boolean) as line (line)}<p class="cq-hint cq-warn" style="margin: 0; overflow-wrap: anywhere;">{line}</p>{/each}
      {/if}
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same || (on && !folder)} onclick={save}>Save</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>

<style>
  .wf-folder { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 12px 14px; border-radius: 12px; border: 1px solid var(--line-strong); min-width: 0; }
  .wf-steps { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 10px; counter-reset: s; }
  .wf-steps li { position: relative; padding-left: 34px; font-size: 15px; color: var(--ink-body); overflow-wrap: anywhere; }
  .wf-steps li::before { counter-increment: s; content: counter(s); position: absolute; left: 0; top: -1px; width: 24px; height: 24px; border-radius: 50%; background: var(--fill-raised); display: grid; place-items: center; font: 700 12px var(--font-mono); color: var(--ink); }
</style>
