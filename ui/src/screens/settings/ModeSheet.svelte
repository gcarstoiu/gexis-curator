<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What a library profile does with the files (decision 0070; first a library's, canvas
     version 70). Building a clean copy, each library that uses it says where its copies go,
     chosen by browsing (canvas version 83, decision 0040). Claude's call under decision 0029,
     for George's review. -->
<script>
  import { onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { lib } from '../../lib/library.svelte.js';
  import { setMode } from '../../lib/players.svelte.js';
  import { MODES } from '../start/mock.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  // The choice starts at what the profile does now; each library's copies where they go now.
  let picked = $state(/** @type {string} */ (untrack(() => profile.mode)));
  let places = $state(/** @type {Record<number, string>} */ (untrack(() => Object.fromEntries(profile.libraries.map((l) => [l.id, l.copy_to ?? ''])))));
  let browsing = $state(/** @type {number | null} */ (null));
  let busy = $state(false);
  let fault = $state('');

  onMount(() => dialog?.focus());

  const users = $derived(profile.libraries.map((l) => lib.libraries.find((x) => x.id === l.id)).filter((l) => !!l));
  /** Copies landing in another library's folder are written that library's way (0023). @param {number} id @param {string} path */
  const homeOf = (id, path) => (path ? (lib.libraries.find((l) => l.id !== id && (path === l.folder || path.startsWith(l.folder + '/'))) ?? null) : null);
  const same = $derived(picked === profile.mode && (picked !== 'copy' || profile.libraries.every((l) => places[l.id] === (l.copy_to ?? ''))));
  const missing = $derived(picked === 'copy' && users.some((l) => !places[l.id]));
  const says = $derived(
    same
      ? 'Pick the other way, or another folder, to change it.'
      : !users.length
        ? 'No library uses this profile yet.'
        : picked === 'copy'
          ? 'Albums whose changes wait to be written are worked out again to be copied, with no new look-ups. The originals are never written to again.'
          : 'Albums whose changes wait to be written are worked out again to be changed where they are, with no new look-ups.',
  );
  const FAULTS = /** @type {Record<string, string>} */ ({
    busy: 'A job of a library that uses this profile is under way. Change this once it has finished.',
    copy_to: 'That folder can’t take the copies. Pick another.',
    readonly: 'A library’s folder is mounted read-only, so it can only build a clean copy.',
  });

  async function save() {
    if (busy || same || missing) return;
    busy = true;
    const how = picked === 'copy' ? `${profile.name} builds clean copies` : `${profile.name} cleans in place`;
    const copyTo = picked === 'copy' ? Object.fromEntries(users.map((l) => [String(l.id), places[l.id]])) : {};
    const result = await setMode(profile, picked, copyTo);
    busy = false;
    if ('error' in result) {
      const said = result.said || (FAULTS[result.error] ?? 'The change couldn’t be saved. Try again.');
      fault = result.library ? `${result.library}: ${said}` : said;
      return;
    }
    say(how + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} waiting to be written updated` : ''));
    close();
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing !== null ? (browsing = null) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="mode-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing !== null}
    {@const library = users.find((l) => l.id === browsing)}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="mode-title" class="cq-h2" style="margin: 0;">Where {library?.name}’s copies go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside {library?.name}’s own.</p>
      <Explorer
        purpose="copies"
        exclude={library?.folder ?? ''}
        pick={(chosen) => ((places[/** @type {number} */ (browsing)] = chosen.path), (browsing = null), (fault = ''))}
        cancel={() => (browsing = null)}
      />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="mode-title" class="cq-h2">What {profile.name} does with the files</h2>
      <div class="cq-stack" role="radiogroup" aria-label="What it does with the files" style="gap: 10px;">
        {#each MODES as [id, title, note] (id)}
          <button type="button" role="radio" aria-checked={picked === id ? 'true' : 'false'} class="cq-choice {picked === id ? 'is-on' : ''}" onclick={() => ((picked = id), (fault = ''))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
          >
        {/each}
      </div>
      {#if picked === 'copy'}
        {#each users as library (library.id)}
          {@const path = places[library.id]}
          {@const home = homeOf(library.id, path)}
          <span class="cq-label">{library.name}’s copies go to</span>
          <div class="pk-field {path ? '' : 'is-empty'}">
            <span class="cq-stack" style="gap: 2px; min-width: 0;"
              ><span class="cq-path" style="overflow-wrap: anywhere;">{path || 'No folder chosen yet'}</span><span class="cq-hint"
                >{path ? (home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
              ></span
            >
            <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = library.id)}>{path ? 'Change' : 'Browse'}</button>
          </div>
        {/each}
      {/if}
      <p class="cq-sub" style="margin: 0;">{says}</p>
      <p class="cq-hint" style="margin: 0;">Albums already written stay where they are, and Put back still returns each one as it was written.</p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same || missing} onclick={save}
          >{same ? 'No change' : picked === 'copy' ? 'Build clean copies' : 'Clean in place'}</button
        >
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>
