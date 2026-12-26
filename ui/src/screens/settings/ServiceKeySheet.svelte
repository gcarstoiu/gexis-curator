<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A service's key, the user's own: fanart.tv's (K-Fanart.dc.html, canvas version 102) and
     TheAudioDB's (K-SourceOrder.dc.html, version 103; Phase 15, decision 0044). Checked with
     the service before it is saved, and only its last four characters shown. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed, sentence } from '../../lib/toast.svelte.js';

  /** @type {{ service: 'fanart' | 'theaudiodb', shown: { set: boolean, end: string | null }, changed: (service: 'fanart' | 'theaudiodb', next: { set: boolean, end: string | null }) => void, close: () => void }} */
  let { service, shown, changed, close } = $props();
  let key = $state('');
  let error = $state('');
  let checking = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());
  // An answer can come once it is closed, and another service's is open in its place.
  let here = true;
  onDestroy(() => (here = false));

  const TEXT = {
    fanart: {
      title: 'fanart.tv',
      intro: 'Artist pictures: square portraits and wide backgrounds, found by each artist’s MusicBrainz identity. Without a key, they come from the next source in each profile’s order.',
      label: 'Your fanart.tv API key',
      unknown: 'fanart.tv doesn’t know this key. Copy it again from fanart.tv.',
      how: 'Free with a fanart.tv account. The key stays on this server and is sent to fanart.tv only; the curator shows its last four characters.',
    },
    theaudiodb: {
      title: 'TheAudioDB',
      intro: 'Artist pictures, backgrounds and biographies, and album covers, found by MusicBrainz identity. Needs a paid TheAudioDB key: the free test key isn’t accepted for this.',
      label: 'Your TheAudioDB key',
      unknown: 'TheAudioDB doesn’t take this key. It needs a paid key; the free test key is refused.',
      how: 'The key stays on this server and is sent to TheAudioDB only; the curator shows its last four characters. What TheAudioDB gives is credited to it, as its terms ask.',
    },
  };
  // svelte-ignore state_referenced_locally
  const t = TEXT[service];

  async function save() {
    if (checking) return;
    error = '';
    if (!key.trim()) {
      error = 'Paste the key first.';
      return;
    }
    checking = true;
    const of = service;
    const result = await api(`/api/keys/${of}`, { key });
    const { status, data } = result;
    checking = false;
    if (!isOk(status)) {
      error = sentence(result, data.error === 'unknown' ? t.unknown : data.error === 'unreachable' ? `${t.title} couldn’t be reached. Try again in a minute.` : 'The service couldn’t be reached.');
      return;
    }
    changed(of, data[of]);
    if (here) close();
    say(`${t.title} key saved · used from the next look-up`);
  }

  async function remove() {
    const of = service;
    const result = await api(`/api/keys/${of}/remove`, {});
    if (!isOk(result.status)) {
      failed(result, `The ${t.title} key wasn’t removed`);
      return;
    }
    const { data } = result;
    changed(of, data[of]);
    if (here) close();
    say(`${t.title} key removed · the next source in order is used instead`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="key-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <form
    class="cq-stack"
    style="gap: 16px;"
    onsubmit={(event) => {
      event.preventDefault();
      save();
    }}
  >
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 id="key-title" class="cq-h2" style="min-width: 0;">{t.title}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">{t.intro}</p>
    <div class="cq-field">
      <label class="cq-label" for="svc-key">{t.label}</label>
      <input
        id="svc-key"
        class="cq-input {error ? 'is-bad' : ''}"
        type="password"
        autocomplete="off"
        spellcheck="false"
        bind:value={key}
        placeholder={shown.set ? `•••• •••• ${shown.end}` : 'Paste the key'}
        aria-invalid={error ? 'true' : 'false'}
        aria-describedby="svc-err"
      />
      {#if error}<p id="svc-err" class="cq-fielderr" role="alert">{error}</p>{/if}
      {#if checking}<p class="cq-hint">Asking {t.title} whether it takes the key…</p>{/if}
    </div>
    <p class="cq-hint" style="margin: 0;">{t.how}</p>
    <div class="cq-row">
      <button type="submit" class="cq-btn cq-btn--primary" disabled={checking}>Check and save</button>
      {#if shown.set}<button type="button" class="cq-btn cq-btn--ghost" onclick={remove}>Remove the key</button>{/if}
    </div>
  </form>
</div>
