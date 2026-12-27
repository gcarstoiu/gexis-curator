<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports the AcoustID key sheet of design/screens/Settings.dc.html (approved
     15 December 2026), reached from one Settings row since George asked for one
     entry on 16 December 2026: the sheet then asks how to give the key
     (K-AcoustID.dc.html, canvas version 75). acoustid.org opens in the curator's place and
     sends the user back here (decision 0123). -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { DECLINED, EXPIRED, UNKNOWN, leaving, linker, saveKey } from '../../lib/acoustid.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import SecretField from '../shared/SecretField.svelte';

  /**
   * @type {{
   *   shown: import('../../lib/acoustid.svelte.js').Shown,
   *   changed: (shown: import('../../lib/acoustid.svelte.js').Shown) => void,
   *   close: () => void
   * }}
   */
  let { shown, changed, close } = $props();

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
  // How to give the key; nothing starts until its button is pressed.
  let way = $state(/** @type {'connect' | 'paste'} */ ('connect'));
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const linkMsg = $derived(link.state === 'declined' || link.state === 'expired' || link.state === 'unreachable' ? link.said || LINK_MSG[link.state] : '');
  const pasteMsg = $derived(paste === 'unknown' || paste === 'unreachable' ? PASTE_MSG[paste] : '');

  onMount(async () => {
    dialog?.focus();
    // Asked for before, such as by this page as it left for acoustid.org.
    const { status, data } = await api('/api/keys');
    if (isOk(status) && data.linking && link.state === '') connecting.take(data.linking);
  });
  onDestroy(() => connecting.end());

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
    const result = await api('/api/keys/acoustid/remove', {});
    if (!isOk(result.status)) {
      failed(result, 'The AcoustID key wasn’t removed');
      return;
    }
    const { data } = result;
    changed(data.acoustid);
    close();
    say('Key removed');
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ks-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="ks-title" class="cq-h2">AcoustID</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">AcoustID recognises files whose tags are wrong or missing. From 1 January 2027 it needs your own key.</p>
    <div class="cq-li" style="padding-top: 0;">
      <div class="cq-li__main"><span class="cq-li__meta">Now</span><span class="cq-li__title {shown.set ? 'cq-ok' : 'cq-warn'}">{shown.set ? `Connected · •••• ${shown.end}` : 'No key'}</span></div>
    </div>

    <span class="cq-label">How to give the key</span>
    <div class="cq-stack" role="radiogroup" aria-label="How to give the key" style="gap: 10px;">
      <button type="button" role="radio" aria-checked={way === 'connect' ? 'true' : 'false'} class="cq-choice {way === 'connect' ? 'is-on' : ''}" onclick={() => (way = 'connect')}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>Connect with AcoustID</strong><span class="cq-hint">Opens acoustid.org to approve, and brings you back here with the key.</span></span></button
      >
      <button type="button" role="radio" aria-checked={way === 'paste' ? 'true' : 'false'} class="cq-choice {way === 'paste' ? 'is-on' : ''}" onclick={() => ((way = 'paste'), connecting.cancel())}
        ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>Paste a key</strong><span class="cq-hint">Copy it from acoustid.org after signing in.</span></span></button
      >
    </div>

    {#if way === 'connect'}
      {#if link.state === 'waiting'}
        <div class="cq-row">
          {#if link.url}<a class="cq-btn cq-btn--primary" href={link.url} onclick={leaving}>Open acoustid.org to approve</a>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => connecting.cancel()}>Cancel</button>
        </div>
        {#if link.url}
          <p class="cq-hint cq-row" style="gap: 8px; flex-wrap: nowrap;" role="status"><span class="cq-livedot" aria-hidden="true"></span>Waiting for your approval. The link works until {link.until}.</p>
        {/if}
      {:else}
        <div class="cq-row"><button type="button" class="cq-btn cq-btn--primary" onclick={() => { paste = ''; connecting.leave('/settings'); }}>{linkMsg ? 'Connect again' : 'Connect with AcoustID'}</button></div>
      {/if}
      {#if linkMsg}<p class="cq-fielderr" role="alert">{linkMsg}</p>{/if}
    {:else}
      <div class="cq-field">
        <label class="cq-label" for="ks-key">Key</label>
        <SecretField id="ks-key" placeholder="From acoustid.org, after signing in" bad={paste === 'unknown'} describedby="ks-key-err" bind:value={pasted} enter={save} />
        {#if pasteMsg}<p id="ks-key-err" class="cq-fielderr" role="alert">{pasteMsg}</p>{/if}
      </div>
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={paste === 'checking' || !pasted.trim()} onclick={save}>{paste === 'checking' ? 'Checking with AcoustID…' : 'Save the key'}</button>
      </div>
    {/if}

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
