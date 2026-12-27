<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start's password (decisions 0019, 0026, 0028). -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { go } from '../../lib/router.svelte.js';
  import { entered, session, unanswered } from '../../lib/session.svelte.js';
  import SecretField from '../shared/SecretField.svelte';

  /** @type {{ enter: () => void }} */
  let { enter } = $props();
  let password = $state('');
  let again = $state('');
  let fault = $state(/** @type {'' | 'short' | 'differ' | 'breached'} */ (''));
  let length = $state(0);
  let noAnswer = $state('');
  const message = $derived(
    fault === 'short'
      ? `At least 15 characters. This one has ${length}.`
      : fault === 'breached'
        ? 'This password has turned up in a data breach, so it’s easy to guess. Choose another one.'
        : '',
  );

  /** Set it; whether it was. */
  export async function leave() {
    noAnswer = '';
    const result = await api('/api/setup', { password, again });
    const { status, data } = result;
    if (isOk(status)) {
      password = again = fault = '';
      session.first = true;
      await entered();
      return true;
    }
    if (status === 409) {
      session.state = 'login';
      go('login');
    } else if (status === 422) {
      fault = data.error;
      length = data.length ?? 0;
    } else noAnswer = unanswered(result);
    return false;
  }
</script>

<h1 class="cq-h1">Set a password</h1>
<p class="cq-sub" style="margin: 0;">Anyone who can open this page can change your library, so each browser is asked for this, and then stays logged in until you log out.</p>
<div class="cq-field">
  <label class="cq-label" for="fs-pw">Password</label>
  <SecretField id="fs-pw" autocomplete="new-password" bad={!!message} describedby="fs-pw-note" bind:value={password} {enter} />
  {#if message}
    <p id="fs-pw-note" class="cq-fielderr" role="alert">{message}</p>
  {:else}
    <p id="fs-pw-note" class="cq-hint">At least 15 characters. A long one from a password manager works well.</p>
  {/if}
</div>
<div class="cq-field">
  <label class="cq-label" for="fs-pw2">The same again</label>
  <SecretField id="fs-pw2" autocomplete="new-password" bad={fault === 'differ'} describedby="fs-pw2-err" bind:value={again} {enter} />
  {#if fault === 'differ'}<p id="fs-pw2-err" class="cq-fielderr" role="alert">The two passwords aren’t the same.</p>{/if}
</div>
{#if noAnswer}<p class="cq-fielderr" role="alert">{noAnswer}</p>{/if}
<p class="cq-hint">Forgotten later? Remove /config/password on the server to set a new one.</p>
