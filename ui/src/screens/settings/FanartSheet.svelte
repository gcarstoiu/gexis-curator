<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- fanart.tv's key, the user's own (George, 16 December 2026), as drawn on the design
     canvas (K-Fanart.dc.html, version 102; Phase 15): checked with fanart.tv before it is
     saved, and only its last four characters shown. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';

  /** @type {{ shown: { set: boolean, end: string | null }, changed: (next: { set: boolean, end: string | null }) => void, close: () => void }} */
  let { shown, changed, close } = $props();
  let key = $state('');
  let error = $state('');
  let checking = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const ERRORS = /** @type {Record<string, string>} */ ({
    unknown: 'fanart.tv doesn’t know this key. Copy it again from fanart.tv.',
    unreachable: 'fanart.tv couldn’t be reached. Try again in a minute.',
  });

  async function save() {
    if (checking) return;
    error = '';
    if (!key.trim()) {
      error = 'Paste the key first.';
      return;
    }
    checking = true;
    const { status, data } = await api('/api/keys/fanart', { key });
    checking = false;
    if (status !== 200) {
      error = ERRORS[data.error] ?? 'The service couldn’t be reached.';
      return;
    }
    changed(data.fanart);
    close();
    say('fanart.tv key saved · used from the next look-up');
  }

  async function remove() {
    const { status, data } = await api('/api/keys/fanart/remove', {});
    if (status !== 200) return;
    changed(data.fanart);
    close();
    say('fanart.tv key removed · artist pictures from Wikimedia Commons only');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="fa-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 id="fa-title" class="cq-h2" style="min-width: 0;">fanart.tv</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">Artist pictures: square portraits and wide backgrounds, found by each artist’s MusicBrainz identity. Without a key, artist pictures come from Wikimedia Commons alone.</p>
    <div class="cq-field">
      <label class="cq-label" for="fa-key">Your fanart.tv API key</label>
      <input
        id="fa-key"
        class="cq-input {error ? 'is-bad' : ''}"
        type="password"
        autocomplete="off"
        spellcheck="false"
        bind:value={key}
        placeholder={shown.set ? `•••• •••• ${shown.end}` : 'Paste the key'}
        aria-invalid={error ? 'true' : 'false'}
        aria-describedby="fa-err"
      />
      {#if error}<p id="fa-err" class="cq-fielderr" role="alert">{error}</p>{/if}
      {#if checking}<p class="cq-hint">Asking fanart.tv whether it knows the key…</p>{/if}
    </div>
    <p class="cq-hint" style="margin: 0;">Free with a fanart.tv account. The key stays on this server and is sent to fanart.tv only; the curator shows its last four characters.</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={checking}>Check and save</button>
      {#if shown.set}<button type="button" class="cq-btn cq-btn--ghost" onclick={remove}>Remove the key</button>{/if}
    </div>
  </form>
</div>
