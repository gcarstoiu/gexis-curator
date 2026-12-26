<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Changing the password, as drawn on the design canvas (Settings.dc.html,
     version 49): the current password first, then first start's rules and its
     approved messages. Drawn and built as Claude's call under decision 0029,
     for George's review at the end of Phase 3. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { unanswered } from '../../lib/session.svelte.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();

  let current = $state('');
  let password = $state('');
  let again = $state('');
  let fault = $state(/** @type {'' | 'wrong' | 'short' | 'differ' | 'breached'} */ (''));
  let length = $state(0);
  let waitLeft = $state(0);
  let noAnswer = $state('');
  let busy = $state(false);
  /** @type {ReturnType<typeof setInterval> | undefined} */
  let ticker;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const nowMsg = $derived(
    waitLeft > 0
      ? `Too many wrong passwords. Try again in ${waitLeft} ${waitLeft === 1 ? 'second' : 'seconds'}.`
      : fault === 'wrong'
        ? 'That password isn’t right.'
        : '',
  );
  const newMsg = $derived(
    fault === 'short'
      ? `At least 15 characters. This one has ${length}.`
      : fault === 'breached'
        ? 'This password has turned up in a data breach, so it’s easy to guess. Choose another one.'
        : '',
  );

  onMount(() => dialog?.focus());
  onDestroy(() => clearInterval(ticker));

  /** @param {number} seconds */
  function countDown(seconds) {
    clearInterval(ticker);
    waitLeft = seconds;
    ticker = setInterval(() => {
      waitLeft = Math.max(0, waitLeft - 1);
      if (waitLeft === 0) clearInterval(ticker);
    }, 1000);
  }

  async function submit() {
    if (busy || waitLeft > 0) return;
    busy = true;
    noAnswer = '';
    const result = await api('/api/password', { current, password, again });
    const { status, data } = result;
    busy = false;
    if (isOk(status)) {
      close();
      say('Password changed · other browsers are logged out');
      return;
    }
    if (status === 429) {
      fault = '';
      countDown(data.seconds ?? 30);
    } else if (data.error === 'wrong') {
      fault = 'wrong';
    } else if (status === 422) {
      fault = data.error;
      length = data.length ?? 0;
    } else {
      fault = '';
      noAnswer = unanswered(result);
    }
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="pw-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      submit();
    }}
  >
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="pw-title" class="cq-h2">Change the password</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <div class="cq-field">
      <label class="cq-label" for="pw-now">Current password</label>
      <input id="pw-now" class="cq-input {fault === 'wrong' ? 'is-bad' : ''}" type="password" autocomplete="current-password" aria-invalid={fault === 'wrong' ? 'true' : 'false'} aria-describedby="pw-now-err" bind:value={current} />
      {#if nowMsg}<p id="pw-now-err" class="cq-fielderr" role="alert">{nowMsg}</p>{/if}
    </div>
    <div class="cq-field">
      <label class="cq-label" for="pw-new">New password</label>
      <input id="pw-new" class="cq-input {newMsg ? 'is-bad' : ''}" type="password" autocomplete="new-password" aria-invalid={newMsg ? 'true' : 'false'} aria-describedby="pw-new-note" bind:value={password} />
      {#if newMsg}
        <p id="pw-new-note" class="cq-fielderr" role="alert">{newMsg}</p>
      {:else}
        <p id="pw-new-note" class="cq-hint">At least 15 characters. A long one from a password manager works well.</p>
      {/if}
    </div>
    <div class="cq-field">
      <label class="cq-label" for="pw-again">The same again</label>
      <input id="pw-again" class="cq-input {fault === 'differ' ? 'is-bad' : ''}" type="password" autocomplete="new-password" aria-invalid={fault === 'differ' ? 'true' : 'false'} aria-describedby="pw-again-err" bind:value={again} />
      {#if fault === 'differ'}<p id="pw-again-err" class="cq-fielderr" role="alert">The two passwords aren’t the same.</p>{/if}
    </div>
    <p class="cq-hint">Other browsers are logged out. This one stays logged in.</p>
    {#if noAnswer}<p class="cq-fielderr" role="alert">{noAnswer}</p>{/if}
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy || waitLeft > 0}>Change the password</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
