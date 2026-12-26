<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library's folder and file names (ph-first-release, canvas version 70). Claude's call under
     decision 0029, for George's review at the end of ph-first-release. The rules are the
     service's (matching.template_fault). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { say } from '../../lib/toast.svelte.js';
  import { setTemplate } from '../../lib/players.svelte.js';
  import { TEMPLATE, CHIPS, fault as check, example as named } from '../../lib/names.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, close: () => void }} */
  let { profile, close } = $props();
  /** @type {HTMLInputElement | undefined} */
  let input = $state();
  let draft = $state(untrack(() => profile.template || TEMPLATE));
  let busy = $state(false);
  let sent = $state('');
  onMount(() => input?.focus());

  const fault = $derived(sent || check(draft.trim()));
  const example = $derived(named(draft));
  const unchanged = $derived(draft.trim() === (profile.template || TEMPLATE));

  /** @param {string} field */
  function add(field) {
    draft = draft + `%${field}%`;
    sent = '';
    input?.focus();
  }

  async function save() {
    if (busy || fault || unchanged) return;
    busy = true;
    const t = draft.trim();
    const result = await setTemplate(profile, t === TEMPLATE ? null : t);
    busy = false;
    if ('error' in result) {
      // The sheet's own check names the field at fault; else the service's words.
      sent = check(t) || result.said || 'The names couldn’t be saved. Try again.';
      return;
    }
    close();
    say('New names saved' + (result.reshaped ? ` · ${result.reshaped === 1 ? '1 album' : result.reshaped + ' albums'} waiting in Identify updated` : ''));
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="names-title" tabindex="-1" style="outline: none;" use:onTop={close}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="names-title" class="cq-h2">Folder and file names</h2>
    <label class="cq-field"
      ><span class="cq-label">Names inside each library’s folder, or where its copies go</span>
      <input
        class="cq-input {fault ? 'is-bad' : ''}"
        bind:this={input}
        bind:value={draft}
        oninput={() => (sent = '')}
        spellcheck="false"
        autocomplete="off"
        aria-invalid={fault ? 'true' : 'false'}
        aria-describedby="names-say"
        style="font-family: var(--font-mono);"
      /></label
    >
    <div class="cq-row" style="flex-wrap: wrap; gap: 6px;" aria-label="Fields">
      {#each CHIPS as f (f)}
        <button type="button" class="cq-chip" style="cursor: pointer;" onclick={() => add(f)}>%{f}%</button>
      {/each}
    </div>
    <p id="names-say" class={fault ? 'cq-fielderr' : 'cq-sub'} role={fault ? 'alert' : undefined} style="margin: 0;">
      {#if fault}{fault}{:else}Gives <span class="cq-path">{example}</span>{/if}
    </p>
    <p class="cq-hint" style="margin: 0;">Folders take album fields only, so an album stays in one folder. In a folder, %albumartist% is the first credited artist: an album by X presents Y goes in X’s folder, its tags keeping the whole credit. On an album of several discs, a name without %disc% starts with the disc: 2-01 Title. Albums waiting in Identify take the new names; albums already written keep theirs until Rename, in Library.</p>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !!fault || unchanged} onclick={save}>Save the names</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={draft.trim() === TEMPLATE} onclick={() => ((draft = TEMPLATE), (sent = ''))}>Back to the default</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </div>
</div>
