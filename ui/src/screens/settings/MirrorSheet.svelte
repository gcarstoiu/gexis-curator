<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The MusicBrainz server, as drawn on the design canvas (Settings.dc.html, version 66;
     decision 0032): the public one, or a mirror by its address, saved once it answers a
     lookup and a search. Claude's call for George's review. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';

  /** @type {{ current: string | null, changed: (url: string | null) => void, close: () => void }} */
  let { current, changed, close } = $props();

  // svelte-ignore state_referenced_locally
  let choice = $state(current ? 'mirror' : 'public');
  // svelte-ignore state_referenced_locally
  let address = $state(current ?? '');
  let error = $state('');
  let checking = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function save() {
    if (checking) return;
    error = '';
    if (choice === 'mirror') checking = true;
    const result = await api('/api/musicbrainz', choice === 'mirror' ? { mirror: address } : {});
    const { status, data } = result;
    checking = false;
    if (!isOk(status)) {
      error = sentence(result, data.reason ?? 'The service couldn’t be reached.');
      return;
    }
    changed(data.mirror);
    close();
    say(data.mirror ? 'Your mirror answers lookups and searches · used when folders are next identified' : 'The public MusicBrainz · used when folders are next identified');
  }

  const choices = [
    ['public', 'The public MusicBrainz', 'musicbrainz.org, at most one request every 2 seconds. Identifying a large library for the first time takes days, longer when it is busy.'],
    ['mirror', 'Your own mirror', 'A copy of MusicBrainz on your network, such as MetaBrainz’s musicbrainz-docker, with its search indexes built. Asked as fast as it answers.'],
  ];
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="mb-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="mb-title" class="cq-h2">MusicBrainz server</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <div class="cq-stack" style="gap: 10px;" role="radiogroup" aria-label="MusicBrainz server">
      {#each choices as [id, title, note] (id)}
        <button type="button" role="radio" aria-checked={choice === id ? 'true' : 'false'} class="cq-choice {choice === id ? 'is-on' : ''}" onclick={() => ((choice = id), (error = ''))}
          ><span class="cq-radio" aria-hidden="true"></span><span class="cq-stack" style="gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
    {#if choice === 'mirror'}
      <div class="cq-field">
        <label class="cq-label" for="mb-address">Its address</label>
        <input id="mb-address" class="cq-input {error ? 'is-bad' : ''}" type="url" placeholder="http://192.168.1.10:5000" aria-invalid={error ? 'true' : 'false'} aria-describedby="mb-err" bind:value={address} />
        {#if error}<p id="mb-err" class="cq-fielderr" role="alert">{error}</p>{/if}
        {#if checking}<p class="cq-hint">Checking that it answers a lookup and a search…</p>{/if}
      </div>
    {:else if error}
      <p class="cq-fielderr" role="alert">{error}</p>
    {/if}
    <p class="cq-hint" style="margin: 0;">Folders already identified keep their results. The server is used when folders are next identified.</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={checking}>{choice === 'mirror' ? 'Check and save' : 'Save'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
