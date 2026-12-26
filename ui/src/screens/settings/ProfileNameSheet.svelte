<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library profile's name: renaming it, or a new profile made as a copy of it
     (decision 0070, Claude's call for George's review). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { makeProfile, renameProfile } from '../../lib/profiles.svelte.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, making: boolean, done: (id: number | null) => void, close: () => void }} */
  let { profile, making, done, close } = $props();
  /** @type {HTMLInputElement | undefined} */
  let input = $state();
  let draft = $state(untrack(() => (making ? `${profile.name} copy` : profile.name)));
  let busy = $state(false);
  let fault = $state('');
  onMount(() => {
    input?.focus();
    input?.select();
  });

  const name = $derived(draft.trim());
  const unchanged = $derived(!making && name === profile.name);

  async function save() {
    if (busy || !name || unchanged) return;
    busy = true;
    // Read now: once closed, the sheet no longer has its props.
    const made = making;
    const from = profile.name;
    const result = made ? await makeProfile(name, profile.id) : await renameProfile(profile, name);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The profile couldn’t be saved. Try again.');
      return;
    }
    const id = made ? result.data.profile.id : null;
    const said = made ? `${name} made, as a copy of ${from} · no library uses it yet` : `Renamed ${name}`;
    close();
    done(id);
    say(said);
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="pn-title" tabindex="-1" style="outline: none;" use:onTop={close}>
  <form
    class="cq-stack"
    style="gap: 14px;"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <h2 id="pn-title" class="cq-h2">{making ? 'New profile' : `Rename ${profile.name}`}</h2>
    {#if making}<p class="cq-sub" style="margin: 0;">It starts as a copy of {profile.name}, every setting the same; change them once it is made.</p>{/if}
    <div class="cq-field">
      <label class="cq-label" for="pn-name">Name</label>
      <input id="pn-name" class="cq-input {fault ? 'is-bad' : ''}" style="font-family: var(--font-ui); font-size: 16px;" maxlength="60" bind:this={input} bind:value={draft} oninput={() => (fault = '')} />
      {#if fault}<p class="cq-fielderr" role="alert">{fault}</p>{/if}
    </div>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy || !name || unchanged}>{making ? 'Make the profile' : 'Rename'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
