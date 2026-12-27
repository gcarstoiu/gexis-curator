<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Log in: the messages George approved on 15 December 2026. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { go } from '../../lib/router.svelte.js';
  import { entered, session, unanswered } from '../../lib/session.svelte.js';
  import SecretField from '../shared/SecretField.svelte';

  /** @type {{ done: () => void }} */
  let { done } = $props();
  let password = $state('');
  let wrong = $state(false);
  let waitLeft = $state(0);
  let noAnswer = $state('');
  let busy = $state(false);
  /** @type {ReturnType<typeof setInterval> | undefined} */
  let ticker;

  const waitMessage = $derived(`Too many wrong passwords. Try again in ${waitLeft} ${waitLeft === 1 ? 'second' : 'seconds'}.`);

  /** @param {number} seconds */
  function countDown(seconds) {
    clearInterval(ticker);
    waitLeft = seconds;
    ticker = setInterval(() => {
      waitLeft = Math.max(0, waitLeft - 1);
      if (waitLeft === 0) clearInterval(ticker);
    }, 1000);
  }
  onMount(() => {
    if (session.wait > 0) countDown(session.wait);
  });
  onDestroy(() => clearInterval(ticker));

  async function logIn() {
    if (busy || waitLeft > 0) return;
    busy = true;
    noAnswer = '';
    wrong = false;
    const result = await api('/api/login', { password });
    const { status, data } = result;
    if (isOk(status)) {
      password = '';
      await entered();
      done();
    } else if (status === 429) countDown(data.seconds ?? 30);
    else if (status === 401) wrong = true;
    else if (status === 409) {
      session.state = 'setup';
      go('start');
    } else noAnswer = unanswered(result);
    busy = false;
  }
</script>

<div class="cq-centre">
  <div class="cq-panel" style="width: min(440px, 100%);">
    <div class="cq-brand">gexis <span>curator</span></div>
    <h1 class="cq-h1">Log in</h1>
    {#if session.otherName}<p class="cq-sub" style="margin: 0;">Under this name the curator asks for its password. At home, open it by its number address.</p>{/if}
    <form
      class="cq-stack"
      style="gap: inherit;"
      onsubmit={(event) => {
        event.preventDefault();
        logIn();
      }}
    >
      <div class="cq-field">
        <label class="cq-label" for="li-pw">Password</label>
        <SecretField id="li-pw" autocomplete="current-password" bad={wrong} describedby="li-err" bind:value={password} />
        {#if waitLeft > 0}
          <p id="li-err" class="cq-fielderr" role="alert">{waitMessage}</p>
        {:else if wrong}
          <p id="li-err" class="cq-fielderr" role="alert">That password isn’t right.</p>
        {:else if noAnswer}
          <p id="li-err" class="cq-fielderr" role="alert">{noAnswer}</p>
        {/if}
      </div>
      <button type="submit" class="cq-btn cq-btn--primary" disabled={waitLeft > 0 || busy}>Log in</button>
    </form>
    <p class="cq-hint">Forgotten it? Remove /config/password on the server and open this page again to set a new one.</p>
  </div>
</div>
