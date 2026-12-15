<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports the AcoustID key sheet of design/screens/Settings.dc.html (approved
     15 December 2026). The design's dashed chips stood in for AcoustID's
     answers; here the service asks AcoustID. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { DECLINED, EXPIRED, UNKNOWN, linker, saveKey } from '../../lib/acoustid.svelte.js';

  /**
   * @type {{
   *   shown: import('../../lib/acoustid.svelte.js').Shown,
   *   connect?: boolean,
   *   changed: (shown: import('../../lib/acoustid.svelte.js').Shown) => void,
   *   close: () => void
   * }}
   */
  let { shown, connect = false, changed, close } = $props();

  const LINK_MSG = { declined: DECLINED, expired: EXPIRED, unreachable: 'AcoustID couldn’t be reached. Try again in a minute.' };
  const PASTE_MSG = { unknown: UNKNOWN, unreachable: 'AcoustID couldn’t be reached, so the key isn’t saved. Try again in a minute.' };

  const connecting = linker((next) => {
    changed(next);
    close();
    say('Connected to AcoustID');
  });
  const link = connecting.link;
  let pasted = $state('');
  let paste = $state(/** @type {'' | 'checking' | 'unknown' | 'unreachable'} */ (''));
  let askRemove = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const linkMsg = $derived(link.state === 'declined' || link.state === 'expired' || link.state === 'unreachable' ? LINK_MSG[link.state] : '');
  const pasteMsg = $derived(paste === 'unknown' || paste === 'unreachable' ? PASTE_MSG[paste] : '');

  onMount(() => {
    dialog?.focus();
    // The design's "Connect with AcoustID instead of pasting a key" row opens the sheet already connecting.
    if (connect) connecting.start();
  });
  onDestroy(() => connecting.pause());

  async function save() {
    if (paste === 'checking') return;
    connecting.cancel();
    paste = 'checking';
    const result = await saveKey(pasted);
    paste = result.fault;
    if (result.shown) {
      changed(result.shown);
      close();
      say('Key saved');
    }
  }

  async function remove() {
    const { status, data } = await api('/api/keys/acoustid/remove', {});
    if (status !== 200) return;
    changed(data.acoustid);
    close();
    say('Key removed');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="ks-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="ks-title" class="cq-h2">AcoustID user key</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">AcoustID recognises files whose tags are wrong or missing. From 1 January 2027 it needs your own key.</p>
    <div class="cq-li" style="padding-top: 0;">
      <div class="cq-li__main"><span class="cq-li__meta">Now</span><span class="cq-li__title {shown.set ? 'cq-ok' : 'cq-warn'}">{shown.set ? `Connected · •••• ${shown.end}` : 'No key'}</span></div>
    </div>

    <span class="cq-label">Connect with AcoustID</span>
    {#if link.state === 'waiting'}
      <div class="cq-row">
        {#if link.url}<a class="cq-btn cq-btn--primary" href={link.url} target="_blank" rel="noopener noreferrer">Open acoustid.org to approve</a>{/if}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={() => connecting.cancel()}>Cancel</button>
      </div>
      {#if link.url}
        <p class="cq-hint cq-row" style="gap: 8px; flex-wrap: nowrap;" role="status"><span class="cq-livedot" aria-hidden="true"></span>Waiting for your approval. The link works until {link.until}.</p>
      {/if}
    {:else}
      <div class="cq-row"><button type="button" class="cq-btn cq-btn--primary" onclick={() => { paste = ''; connecting.start(); }}>{linkMsg ? 'Connect again' : 'Connect with AcoustID'}</button></div>
      <p class="cq-hint">Opens acoustid.org to approve. The key arrives by itself.</p>
    {/if}
    {#if linkMsg}<p class="cq-fielderr" role="alert">{linkMsg}</p>{/if}

    <div class="cq-field">
      <label class="cq-label" for="ks-key">Or paste a key</label>
      <input
        id="ks-key"
        class="cq-input {paste === 'unknown' ? 'is-bad' : ''}"
        type="text"
        autocomplete="off"
        spellcheck="false"
        placeholder="from acoustid.org, after signing in"
        aria-invalid={paste === 'unknown' ? 'true' : 'false'}
        aria-describedby="ks-key-err"
        bind:value={pasted}
        onkeydown={(event) => event.key === 'Enter' && save()}
      />
      {#if pasteMsg}<p id="ks-key-err" class="cq-fielderr" role="alert">{pasteMsg}</p>{/if}
    </div>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--quiet" disabled={paste === 'checking'} onclick={save}>{paste === 'checking' ? 'Checking with AcoustID…' : 'Save'}</button>
    </div>

    {#if shown.set}
      {#if askRemove}
        <p class="cq-sub" style="margin: 0;">Remove the key? Files with wrong or missing tags can’t be identified until a key is added again.</p>
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--quiet cq-warn" onclick={remove}>Remove the key</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (askRemove = false)}>Keep it</button>
        </div>
      {:else}
        <div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost cq-warn" onclick={() => (askRemove = true)}>Remove the key</button></div>
      {/if}
    {/if}
  </div>
</div>
