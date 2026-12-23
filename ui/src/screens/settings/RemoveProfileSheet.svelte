<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Remove a library profile (decision 0070); the libraries that use it are given another one
     in the same sheet (0091; Find24.dc.html). The last profile stays, and the sheet says why. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { profiles, removeProfile } from '../../lib/profiles.svelte.js';
  import { players, andList } from '../../lib/players.svelte.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  const others = $derived(profiles.list.filter((p) => p.id !== profile.id));
  const users = $derived(profile.libraries.map((l) => l.name));
  let instead = $state(untrack(() => profiles.list.find((p) => p.id !== profile.id)?.id ?? null));
  let busy = $state(false);
  let fault = $state('');
  onMount(() => dialog?.focus());

  const chosen = $derived(others.find((p) => p.id === instead) ?? null);
  /** @param {import('../../lib/profiles.svelte.js').Profile} p */
  const summary = (p) =>
    [andList(players.offered.filter((o) => p.players.includes(o.id)).map((o) => o.name)), 'ID3v' + (p.id3 ?? '2.4'), p.libraries.length ? 'used by ' + andList(p.libraries.map((l) => l.name)) : 'used by no library'].join(' · ');

  async function remove() {
    if (busy || !others.length || (users.length && !chosen)) return;
    busy = true;
    // Read now: once closed, the sheet no longer has its props.
    const name = profile.name;
    const given = users.length ? `${andList(users)} ${users.length === 1 ? 'uses' : 'use'} ${chosen?.name} now · ` : '';
    const result = await removeProfile(profile, users.length ? instead : null);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The profile wasn’t removed. Try again.');
      return;
    }
    const n = result.data.reshaped ?? 0;
    close();
    say(`${given}${name} removed${n ? ` · ${n === 1 ? '1 album' : n + ' albums'} waiting to be written updated` : ''}`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="rp-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="rp-title" class="cq-h2" style="overflow-wrap: anywhere;">Remove the profile {profile.name}?</h2>
    {#if !others.length}
      <p class="cq-sub" style="margin: 0;">It is the only profile, and every library needs one. Make another first, with New profile, or change this one.</p>
    {:else if users.length}
      <p class="cq-sub" style="margin: 0;">{andList(users)} {users.length === 1 ? 'uses' : 'use'} it. Choose the profile {users.length === 1 ? 'it uses' : 'they use'} from now on:</p>
      <div class="cq-stack" role="radiogroup" aria-label="Profile from now on" style="gap: 10px;">
        {#each others as p (p.id)}
          <button type="button" role="radio" aria-checked={p.id === instead ? 'true' : 'false'} class="cq-choice {p.id === instead ? 'is-on' : ''}" onclick={() => ((instead = p.id), (fault = ''))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"><strong style="overflow-wrap: anywhere;">{p.name}</strong><span class="cq-hint">{summary(p)}</span></span></button
          >
        {/each}
      </div>
      <p class="cq-hint" style="margin: 0;">Albums whose changes wait to be written are worked out again, with no new look-ups. Albums already written stay as they are. The settings of {profile.name} can’t be brought back.</p>
    {:else}
      <p class="cq-sub" style="margin: 0;">No library uses it, so nothing in any library changes. Its settings can’t be brought back.</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      {#if others.length}<button type="button" class="cq-btn cq-btn--quiet cq-warn" disabled={busy} onclick={remove}>{users.length ? `Use ${chosen?.name}, and remove ${profile.name}` : `Remove ${profile.name}`}</button>{/if}
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>{others.length ? 'Cancel' : 'Close'}</button>
    </div>
  </div>
</div>
