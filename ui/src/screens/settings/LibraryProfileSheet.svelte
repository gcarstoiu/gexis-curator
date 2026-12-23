<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The profile a library uses (decision 0070; canvas page "Library profiles", Settings →
     Libraries). It never asks for a folder (0090). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { profiles, chooseProfile } from '../../lib/profiles.svelte.js';
  import { players, andList } from '../../lib/players.svelte.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let chosen = $state(/** @type {number | null} */ (untrack(() => library.profile?.id ?? null)));
  let busy = $state(false);
  let fault = $state('');
  onMount(() => dialog?.focus());

  const profile = $derived(profiles.list.find((p) => p.id === chosen) ?? null);
  const same = $derived(chosen === library.profile?.id);
  /** @param {import('../../lib/profiles.svelte.js').Profile} p */
  const summary = (p) => [andList(players.offered.filter((o) => p.players.includes(o.id)).map((o) => o.name))].join(' · ');

  async function save() {
    if (busy || same || chosen === null) return;
    busy = true;
    // Worded before the sheet closes: once closed, it no longer has its library.
    const who = library.name;
    const name = profile?.name ?? '';
    const result = await chooseProfile(library.id, chosen);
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

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="lp-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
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
      <p class="cq-sub" style="margin: 0;">
        {same ? 'Pick another profile to change it.' : 'Albums whose changes wait to be written are worked out again for it, with no new look-ups. Albums already written stay as they are.'}
      </p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || same} onclick={save}>{same ? 'No change' : 'Use it'}</button>
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    </div>
</div>
