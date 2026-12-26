<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Stopping asking for the password at home, as drawn on the design canvas
     (Settings.dc.html, version 64; decision 0033): the current password first, and
     what it means said plainly. Claude's call for George's review. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { session, unanswered } from '../../lib/session.svelte.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();

  let current = $state('');
  /** Whom the curator takes this device for: a proxy's address here stands out. */
  let address = $state('');
  let wrong = $state(false);
  let noAnswer = $state('');
  let waitLeft = $state(0);
  let busy = $state(false);
  /** @type {ReturnType<typeof setInterval> | undefined} */
  let ticker;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const msg = $derived(
    waitLeft > 0
      ? `Too many wrong passwords. Try again in ${waitLeft} ${waitLeft === 1 ? 'second' : 'seconds'}.`
      : wrong
        ? 'That password isn’t right.'
        : noAnswer,
  );

  onMount(() => {
    dialog?.focus();
    api('/api/session').then(({ data }) => (address = data.address ?? ''));
  });
  onDestroy(() => clearInterval(ticker));

  async function submit() {
    if (busy || waitLeft > 0) return;
    busy = true;
    noAnswer = '';
    const result = await api('/api/access/home', { ask: false, password: current });
    const { status, data } = result;
    busy = false;
    if (isOk(status)) {
      session.askAtHome = false;
      close();
      say('No password at home · it is still asked elsewhere');
      return;
    }
    if (status === 429) {
      wrong = false;
      clearInterval(ticker);
      waitLeft = data.seconds ?? 30;
      ticker = setInterval(() => {
        waitLeft = Math.max(0, waitLeft - 1);
        if (waitLeft === 0) clearInterval(ticker);
      }, 1000);
    } else if (data.error === 'wrong') {
      wrong = true;
    } else {
      wrong = false;
      noAnswer = unanswered(result);
    }
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="hm-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      submit();
    }}
  >
    <h2 id="hm-title" class="cq-h2">Stop asking at home?</h2>
    <p class="cq-sub" style="margin: 0;">Devices on your home network will open the curator without the password. Anyone on it can then change your files, put them back and change settings.</p>
    {#if address}<p class="cq-sub" style="margin: 0;">The curator sees this device as <span class="cq-mono">{address}</span>.</p>{/if}
    <p class="cq-hint" style="margin: 0;">The password is still asked from anywhere else. If its port is open to the internet directly, keep asking.</p>
    <p class="cq-hint" style="margin: 0;">Behind a proxy: it must send X-Forwarded-For, or visitors from outside count as devices at home.</p>
    <div class="cq-field">
      <label class="cq-label" for="hm-now">Current password</label>
      <input id="hm-now" class="cq-input {wrong || waitLeft > 0 ? 'is-bad' : ''}" type="password" autocomplete="current-password" aria-invalid={wrong || waitLeft > 0 ? 'true' : 'false'} aria-describedby="hm-err" bind:value={current} />
      {#if msg}<p id="hm-err" class="cq-fielderr" role="alert">{msg}</p>{/if}
    </div>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={busy || waitLeft > 0}>Stop asking at home</button>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
    </div>
  </form>
</div>
