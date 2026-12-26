<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The web picture search Find a picture may ask (rc.30 findings, decision 0112;
     R30-webset.dc.html): none, the user's own SearXNG server, or Brave's with their key. Saved
     once it answers a search. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';

  /** @typedef {{ kind: 'off' | 'searxng' | 'brave', url: string | null, key: { set: boolean, end: string | null } }} Web */
  /** @type {{ current: Web, changed: (next: Web) => void, close: () => void }} */
  let { current, changed, close } = $props();
  // svelte-ignore state_referenced_locally
  let kind = $state(current.kind);
  // svelte-ignore state_referenced_locally
  let url = $state(current.url ?? '');
  let key = $state('');
  let error = $state('');
  let checking = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const choices = /** @type {['off' | 'searxng' | 'brave', string, string][]} */ ([
    ['off', 'None', 'Find a picture asks fanart.tv, TheAudioDB and Wikimedia Commons, and takes a picture’s address.'],
    ['searxng', 'Your own SearXNG server', 'Free, and it runs beside the curator. Its settings must allow the json format, under search and formats.'],
    ['brave', 'Brave Search, with your key', 'Brave asks $5 for 1,000 searches, gives $5 of credit each month and wants a payment card, by its price page of 26 December 2026.'],
  ]);

  async function save() {
    if (checking) return;
    error = '';
    checking = kind !== 'off';
    const result = await api('/api/pictures/web', { kind, ...(kind === 'searxng' ? { url } : {}), ...(kind === 'brave' && key.trim() ? { key } : {}) });
    checking = false;
    if (!isOk(result.status)) {
      error = sentence(result, 'It couldn’t be saved. Try again.');
      return;
    }
    changed(/** @type {Web} */ (result.data));
    close();
    say(kind === 'off' ? 'The web isn’t searched for pictures' : 'It answers · Find a picture asks it from now on');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />
<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="wp-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form class="cq-stack" style="gap: 16px;" onsubmit={(event) => (event.preventDefault(), save())}>
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap;">
      <h2 id="wp-title" class="cq-h2" style="margin: 0;">Web picture search</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">Asked only while you look for a picture or a cover. The name you look for is sent, nothing else.</p>
    <div class="cq-stack" role="radiogroup" aria-label="Web picture search" style="gap: 10px;">
      {#each choices as [id, title, note] (id)}
        <button type="button" role="radio" aria-checked={kind === id ? 'true' : 'false'} class="cq-choice {kind === id ? 'is-on' : ''}" onclick={() => ((kind = id), (error = ''))}
          ><span class="cq-radio" aria-hidden="true"></span><span class="cq-stack" style="gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
        >
      {/each}
    </div>
    {#if kind === 'searxng'}
      <div class="cq-field">
        <label class="cq-label" for="wp-url">Its address</label>
        <input id="wp-url" class="cq-input {error ? 'is-bad' : ''}" type="url" placeholder="http://192.168.1.10:8080" aria-describedby="wp-err" aria-invalid={error ? 'true' : 'false'} bind:value={url} />
      </div>
    {:else if kind === 'brave'}
      <div class="cq-field">
        <label class="cq-label" for="wp-key">Your Brave Search API key</label>
        <input id="wp-key" class="cq-input {error ? 'is-bad' : ''}" type="password" autocomplete="off" spellcheck="false" placeholder={current.key.set ? `•••• •••• ${current.key.end}` : 'Paste the key'} aria-describedby="wp-err" aria-invalid={error ? 'true' : 'false'} bind:value={key} />
        <p class="cq-hint">It stays on this server and is sent to Brave only; the curator shows its last four characters.</p>
      </div>
    {/if}
    {#if error}<p id="wp-err" class="cq-fielderr" role="alert" style="margin: 0;">{error}</p>{/if}
    {#if checking}<p class="cq-hint" role="status" style="margin: 0;">Trying a search…</p>{/if}
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={checking}>{kind === 'off' ? 'Save' : 'Try it and save'}</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
