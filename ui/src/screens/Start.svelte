<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Start.dc.html: first start and log in. -->
<script>
  import { onDestroy, onMount, untrack } from 'svelte';
  import { STEPS, KEYS } from './start/mock.js';
  import { players as offer } from '../lib/players.svelte.js';
  import LibraryForm from './shared/LibraryForm.svelte';
  import { api, isOk } from '../lib/api.js';
  import { addFault } from '../lib/library.svelte.js';
  import { go } from '../lib/router.svelte.js';
  import { session } from '../lib/session.svelte.js';
  import { DECLINED, EXPIRED, UNKNOWN, linker, saveKey } from '../lib/acoustid.svelte.js';

  /** First start ends with 'open' (the library added, nothing read) or 'check' (its first
      check started too); a log in ends with 'login'.
      @type {{ mode?: 'first' | 'login', from?: number, done?: (how: 'open' | 'check' | 'login') => void }} */
  let { mode = 'first', from = 0, done } = $props();

  // A browser that set the password but has no library yet carries on at the library step.
  let step = $state(untrack(() => from));
  // The library step's choices, shared with Add a library (screens/shared/LibraryForm.svelte).
  let chosen = $state({ folder: '', mode: 'inplace', copy_to: /** @type {string | null} */ (null), players: ['lyrion'] });
  let libraryReady = $state(false);
  /** @type {'' | 'library' | 'copies'} */
  let browsing = $state('');
  let libraryFault = $state('');
  let key = $state('connect');

  // The AcoustID step, as drawn and approved on 15 December 2026.
  const LINK_MSG = { declined: DECLINED, expired: EXPIRED, unreachable: 'AcoustID couldn’t be reached. Try again in a minute, or choose Not now.' };
  const PASTE_MSG = { unknown: UNKNOWN, unreachable: 'AcoustID couldn’t be reached, so the key isn’t saved. Try again in a minute, or choose Not now.' };
  const connecting = linker();
  const link = connecting.link;
  let pasted = $state('');
  let paste = $state(/** @type {'' | 'checking' | 'unknown' | 'unreachable'} */ (''));
  let pastedEnd = $state('');
  const linkMsg = $derived(link.state === 'declined' || link.state === 'expired' || link.state === 'unreachable' ? LINK_MSG[link.state] : '');
  const pasteMsg = $derived(paste === 'unknown' || paste === 'unreachable' ? PASTE_MSG[paste] : '');

  // The password and log in: the messages George approved on 15 December 2026.
  let pw = $state('');
  let pw2 = $state('');
  let pwFault = $state(/** @type {'' | 'short' | 'differ' | 'breached'} */ (''));
  let pwLength = $state(0);
  let passwordSet = $state(false);
  let loginPw = $state('');
  let loginFault = $state(/** @type {'' | 'wrong'} */ (''));
  let waitLeft = $state(0);
  let busy = $state(false);
  /** @type {ReturnType<typeof setInterval> | undefined} */
  let ticker;

  const pwMessage = $derived(
    pwFault === 'short'
      ? `At least 15 characters. This one has ${pwLength}.`
      : pwFault === 'breached'
        ? 'This password has turned up in a data breach, so it’s easy to guess. Choose another one.'
        : '',
  );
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
  onDestroy(() => {
    clearInterval(ticker);
    connecting.pause();
  });

  async function logIn() {
    if (busy || waitLeft > 0) return;
    busy = true;
    const { status, data } = await api('/api/login', { password: loginPw });
    busy = false;
    if (isOk(status)) {
      loginPw = '';
      loginFault = '';
      session.state = 'in';
      done?.('login');
    } else if (status === 429) {
      loginFault = '';
      countDown(data.seconds ?? 30);
    } else if (status === 401) {
      loginFault = 'wrong';
    } else if (status === 409) {
      session.state = 'setup';
      go('start');
    }
  }

  async function setPassword() {
    if (passwordSet) return true;
    busy = true;
    const { status, data } = await api('/api/setup', { password: pw, again: pw2 });
    busy = false;
    if (isOk(status)) {
      pw = '';
      pw2 = '';
      pwFault = '';
      passwordSet = true;
      session.state = 'in';
      return true;
    }
    if (status === 409) {
      session.state = 'login';
      go('login');
    } else if (status === 422) {
      pwFault = data.error;
      pwLength = data.length ?? 0;
    }
    return false;
  }

  const cur = $derived(STEPS[step][0]);
  const sumFolder = $derived(chosen.folder + (chosen.mode === 'inplace' ? '' : ' → ' + chosen.copy_to));
  const sumMode = $derived(chosen.mode === 'copy' ? 'Build a clean copy' : chosen.mode === 'move' ? 'Move into another folder' : 'Clean in place');
  const sumPlayer = $derived(offer.offered.filter((p) => chosen.players.includes(p.id)).map((p) => p.name).join(', '));
  const sumKey = $derived(key === 'skip' ? 'Off until a key is added' : key === 'paste' ? `Your pasted key · •••• ${pastedEnd}` : 'Connected through acoustid.org');
  // Connecting starts when the step shows with it chosen, and waits while another choice is picked.
  $effect(() => {
    const active = cur === 'key' && key === 'connect';
    untrack(() => {
      if (!active) connecting.pause();
      else if (link.state === '') connecting.start();
      else connecting.resume();
    });
  });
  const holdNext = $derived(cur === 'key' && ((key === 'connect' && link.state !== 'approved') || (key === 'paste' && paste === 'checking')));


  /** Add the library, and with `check` start its first check (Phase 4). By default
      nothing is read: the curator opens to look around (George, 16 December 2026). */
  async function finish(/** @type {boolean} */ check) {
    if (busy) return;
    busy = true;
    const { status, data } = await api('/api/libraries', chosen);
    if (!isOk(status)) {
      busy = false;
      libraryFault = `${addFault(data)} Go back to the library step to change it.`;
      return;
    }
    if (check) await api(`/api/libraries/${data.library.id}/scan`, {});
    busy = false;
    done?.(check ? 'check' : 'open');
    step = 0;
  }

  async function next() {
    if (busy) return;
    if (step === 0 && !(await setPassword())) return;
    if (cur === 'lib' && !libraryReady) return;
    if (cur === 'key' && key === 'paste' && !pastedEnd) {
      paste = 'checking';
      const result = await saveKey(pasted);
      paste = result.fault;
      if (!result.shown) return;
      pastedEnd = result.shown.end ?? '';
    }
    if (step < 3) step = step + 1;
  }
</script>

<div class="cq-centre">
  {#if mode === 'login'}
    <div class="cq-panel" style="width: min(440px, 100%);">
      <div class="cq-brand">gexis <span>curator</span></div>
      <h1 class="cq-h1">Log in</h1>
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
          <input
            id="li-pw"
            class="cq-input {loginFault ? 'is-bad' : ''}"
            type="password"
            autocomplete="current-password"
            aria-invalid={loginFault ? 'true' : 'false'}
            aria-describedby="li-err"
            bind:value={loginPw}
          />
          {#if waitLeft > 0}
            <p id="li-err" class="cq-fielderr" role="alert">{waitMessage}</p>
          {:else if loginFault}
            <p id="li-err" class="cq-fielderr" role="alert">That password isn’t right.</p>
          {/if}
        </div>
        <button type="submit" class="cq-btn cq-btn--primary" disabled={waitLeft > 0 || busy}>Log in</button>
      </form>
      <p class="cq-hint">Forgotten it? Remove /config/password on the server and open this page again to set a new one.</p>
    </div>
  {:else}
    <div class="cq-panel">
      <div class="cq-row" style="justify-content: space-between;">
        <div class="cq-brand">gexis <span>curator</span></div>
        <span class="cq-mono cq-quiet" style="font-size: 14px;">Step {step + 1} of 4</span>
      </div>
      <div class="cq-steps" aria-label="Steps">
        {#each STEPS as [, label], i (label)}
          <span class="cq-step {i === step ? 'is-on' : i < step ? 'is-done' : ''}">{label}</span>
        {/each}
      </div>

      {#if cur === 'pw'}
        <div class="cq-stack" style="gap: 14px;">
          <h1 class="cq-h1">Set a password</h1>
          <p class="cq-sub" style="margin: 0;">Anyone who can open this page can change your library, so it asks for this every time.</p>
          <div class="cq-field">
            <label class="cq-label" for="fs-pw">Password</label>
            <input
              id="fs-pw"
              class="cq-input {pwMessage ? 'is-bad' : ''}"
              type="password"
              autocomplete="new-password"
              aria-invalid={pwMessage ? 'true' : 'false'}
              aria-describedby="fs-pw-note"
              bind:value={pw}
              onkeydown={(event) => event.key === 'Enter' && next()}
            />
            {#if pwMessage}
              <p id="fs-pw-note" class="cq-fielderr" role="alert">{pwMessage}</p>
            {:else}
              <p id="fs-pw-note" class="cq-hint" style="margin: 0;">At least 15 characters. A long one from a password manager works well.</p>
            {/if}
          </div>
          <div class="cq-field">
            <label class="cq-label" for="fs-pw2">The same again</label>
            <input
              id="fs-pw2"
              class="cq-input {pwFault === 'differ' ? 'is-bad' : ''}"
              type="password"
              autocomplete="new-password"
              aria-invalid={pwFault === 'differ' ? 'true' : 'false'}
              aria-describedby="fs-pw2-err"
              bind:value={pw2}
              onkeydown={(event) => event.key === 'Enter' && next()}
            />
            {#if pwFault === 'differ'}
              <p id="fs-pw2-err" class="cq-fielderr" role="alert">The two passwords aren’t the same.</p>
            {/if}
          </div>
          <p class="cq-hint">Forgotten later? Remove /config/password on the server to set a new one.</p>
        </div>
      {/if}

      {#if cur === 'lib'}
        <div class="cq-stack" style="gap: 14px;">
          {#if !browsing}<h1 class="cq-h1">Add your first library</h1>{/if}
          <LibraryForm bind:value={chosen} bind:ready={libraryReady} bind:browsing />
        </div>
      {/if}

      {#if cur === 'key'}
        <div class="cq-stack" style="gap: 14px;">
          <h1 class="cq-h1">Identify songs by their sound</h1>
          <p class="cq-sub" style="margin: 0;">AcoustID recognises files whose tags are wrong or missing. From 1 January 2027 it needs your own key.</p>
          {#each KEYS as [id, title, note, noteCls] (id)}
            <button type="button" class="cq-choice {key === id ? 'is-on' : ''}" onclick={() => (key = id)}><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint {noteCls}">{note}</span></span></button>
          {/each}
          {#if key === 'connect'}
            {#if link.state === 'waiting' && link.url}
              <div class="cq-row"><a class="cq-btn cq-btn--primary" href={link.url} target="_blank" rel="noopener noreferrer">Open acoustid.org to approve</a></div>
              <p class="cq-hint cq-row" style="gap: 8px; flex-wrap: nowrap;" role="status"><span class="cq-livedot" aria-hidden="true"></span>Waiting for your approval. The link works until {link.until}.</p>
            {:else if link.state === 'approved'}
              <p class="cq-hint cq-ok" role="status">Connected. The key arrived from acoustid.org.</p>
            {:else if linkMsg}
              <p class="cq-fielderr" role="alert">{linkMsg}</p>
              <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => connecting.start()}>Connect again</button></div>
            {/if}
          {/if}
          {#if key === 'paste'}
            <div class="cq-field">
              <label class="cq-label" for="fs-key">AcoustID user key</label>
              <input
                id="fs-key"
                class="cq-input {paste === 'unknown' ? 'is-bad' : ''}"
                type="text"
                autocomplete="off"
                spellcheck="false"
                placeholder="from acoustid.org, after signing in"
                aria-invalid={paste === 'unknown' ? 'true' : 'false'}
                aria-describedby="fs-key-err"
                bind:value={pasted}
                oninput={() => (pastedEnd = '')}
                onkeydown={(event) => event.key === 'Enter' && next()}
              />
              {#if pasteMsg}<p id="fs-key-err" class="cq-fielderr" role="alert">{pasteMsg}</p>{/if}
            </div>
          {/if}
        </div>
      {/if}

      {#if cur === 'check'}
        <div class="cq-stack" style="gap: 14px;">
          <h1 class="cq-h1">Ready to look around</h1>
          <p class="cq-sub" style="margin: 0;">Nothing has been read or changed yet. Open the curator to look around first, or check the library now.</p>
          <div class="cq-list">
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Library</span><span class="cq-path cq-after">{sumFolder}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Mode</span><span class="cq-li__title">{sumMode}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Players</span><span class="cq-li__title">{sumPlayer}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Fingerprints</span><span class="cq-li__title">{sumKey}</span></div></div>
          </div>
          <p class="cq-hint" style="margin: 0;">Checking the library only reads: each file’s tags, covers and folder, for the health report. It changes nothing. Nothing is ever written until you have seen what changes. You can check it later from Home.</p>
          {#if libraryFault}<p class="cq-fielderr" role="alert">{libraryFault}</p>{/if}
        </div>
      {/if}

      {#if !(cur === 'lib' && browsing)}
      <div class="cq-actions" style="justify-content: space-between;">
        {#if step > from}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (step = Math.max(from, step - 1))}>Back</button>{/if}
        <span></span>
        {#if step === 3}
          <div class="cq-row" style="gap: 10px; flex-wrap: wrap; justify-content: flex-end;">
            <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={() => finish(true)}>Check the library now</button>
            <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={() => finish(false)}>Open the curator</button>
          </div>
        {:else}
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || holdNext || (cur === 'lib' && !libraryReady)} onclick={next}>{cur === 'key' && key === 'paste' && paste === 'checking' ? 'Checking with AcoustID…' : 'Continue'}</button>
        {/if}
      </div>
      {/if}
    </div>
  {/if}
</div>
