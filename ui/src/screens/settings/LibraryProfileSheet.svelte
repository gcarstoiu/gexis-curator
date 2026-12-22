<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The profile a library uses, and where its copies go when that profile builds a clean
     copy (decision 0070; canvas page "Library profiles", Settings → Libraries). Claude's call
     under decision 0029, for George's review. -->
<script>
  import { onMount, untrack } from 'svelte';
  import Explorer from '../shared/Explorer.svelte';
  import { isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { lib } from '../../lib/library.svelte.js';
  import { profiles, chooseProfile } from '../../lib/profiles.svelte.js';
  import { players, andList } from '../../lib/players.svelte.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let chosen = $state(/** @type {number | null} */ (untrack(() => library.profile?.id ?? null)));
  let destPath = $state(untrack(() => library.copy_to ?? ''));
  let browsing = $state(false);
  let busy = $state(false);
  let fault = $state('');
  onMount(() => dialog?.focus());

  const profile = $derived(profiles.list.find((p) => p.id === chosen) ?? null);
  const copies = $derived(profile?.mode === 'copy');
  const same = $derived(chosen === library.profile?.id && (!copies || destPath === library.copy_to));
  const home = $derived(destPath ? (lib.libraries.find((l) => l.id !== library.id && (destPath === l.folder || destPath.startsWith(l.folder + '/'))) ?? null) : null);
  /** @param {import('../../lib/profiles.svelte.js').Profile} p */
  const summary = (p) => [p.mode === 'copy' ? 'A clean copy' : 'Cleaned in place', andList(players.offered.filter((o) => p.players.includes(o.id)).map((o) => o.name))].join(' · ');

  async function save() {
    if (busy || same || chosen === null || (copies && !destPath)) return;
    busy = true;
    // Worded before the sheet closes: once closed, it no longer has its library.
    const who = library.name;
    const name = profile?.name ?? '';
    const result = await chooseProfile(library.id, chosen, copies ? destPath : null);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The change couldn’t be saved. Try again.');
      return;
    }
    const reshaped = result.data.reshaped;
    close();
    say(`${who} uses ${name}` + (reshaped ? ` · ${reshaped === 1 ? '1 album' : reshaped + ' albums'} waiting to be written updated` : ''));
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && (browsing ? (browsing = false) : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="lp-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="lp-title" class="cq-h2" style="margin: 0;">Where {library.name}’s copies go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside {library.name}’s own.</p>
      <Explorer purpose="copies" exclude={library.folder} pick={(picked) => ((destPath = picked.path), (browsing = false), (fault = ''))} cancel={() => (browsing = false)} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="lp-title" class="cq-h2">The profile {library.name} uses</h2>
      <div class="cq-stack" role="radiogroup" aria-label="Profile" style="gap: 10px;">
        {#each profiles.list as p (p.id)}
          {@const on = p.id === chosen}
          <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => ((chosen = p.id), (fault = ''))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"
              ><strong>{p.name}</strong><span class="cq-hint">{summary(p)}</span><span class="cq-hint"
                >{p.libraries.length ? 'Used by ' + andList(p.libraries.map((l) => l.name)) : 'Used by no library'}</span
              ></span
            ></button
          >
        {/each}
      </div>
      {#if copies}
        <span class="cq-label">Copies go to</span>
        <div class="pk-field {destPath ? '' : 'is-empty'}">
          <span class="cq-stack" style="gap: 2px; min-width: 0;"
            ><span class="cq-path" style="overflow-wrap: anywhere;">{destPath || 'No folder chosen yet'}</span><span class="cq-hint"
              >{destPath ? (home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
            ></span
          >
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = true)}>{destPath ? 'Change' : 'Browse'}</button>
        </div>
      {/if}
      <p class="cq-sub" style="margin: 0;">
        {same ? 'Pick another profile, or another folder, to change it.' : 'Albums whose changes wait to be written are worked out again for it, with no new look-ups. Albums already written stay as they are.'}
      </p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same || (copies && !destPath)} onclick={save}>{same ? 'No change' : 'Use it'}</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>
