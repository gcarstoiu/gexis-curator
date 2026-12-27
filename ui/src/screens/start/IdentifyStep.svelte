<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start: the MusicBrainz that is asked, and the AcoustID key (decision 0123; canvas page
     "First setup"). acoustid.org opens in the curator's place and sends the user back here,
     where the key's arrival is said. -->
<script>
  import { onDestroy, onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import { DECLINED, EXPIRED, UNKNOWN, linker, saveKey } from '../../lib/acoustid.svelte.js';
  import { keys, loadKeys } from '../../lib/keys.svelte.js';
  import ListWait from '../shared/ListWait.svelte';
  import SecretField from '../shared/SecretField.svelte';

  // ---- The MusicBrainz server
  let read = $state(false);
  let unread = $state(false);
  /** The mirror in use, once it has answered. @type {string | null} */
  let mirror = $state(null);
  let own = $state(false);
  let address = $state('');
  let checking = $state(false);
  let fault = $state('');
  const saved = $derived(!!mirror && address.trim().replace(/\/+$/, '') === mirror);

  async function load() {
    unread = false;
    const [{ status, data }] = await Promise.all([api('/api/musicbrainz'), loadKeys()]);
    unread = !isOk(status) || keys.failed;
    if (unread) return;
    mirror = data.mirror;
    own = !!mirror;
    address = mirror ?? '';
    read = true;
    if (keys.linking) connecting.take(keys.linking);
  }
  onMount(load);

  /** @param {string | null} url @returns {Promise<boolean>} */
  async function use(url) {
    if (checking) return false;
    checking = true;
    fault = '';
    const result = await api('/api/musicbrainz', url === null ? {} : { mirror: url });
    checking = false;
    if (!isOk(result.status)) {
      fault = sentence(result, result.data.reason ?? 'The curator couldn’t be reached. Try again.');
      return false;
    }
    mirror = result.data.mirror;
    if (mirror) address = mirror;
    return true;
  }
  const check = () => use(address);

  /** Whether the step can be left: a mirror that is chosen has answered, or answers now. */
  export async function leave() {
    if (own) return saved || check();
    return mirror === null || use(null);
  }

  // ---- AcoustID
  let came = $state(false);
  // Another key is to take the place of the one there.
  let another = $state(false);
  const connecting = linker((shown) => {
    keys.acoustid = shown;
    keys.linking = null;
    came = true;
    another = false;
  });
  const link = connecting.link;
  onDestroy(() => connecting.end());

  let pasting = $state(false);
  let pasted = $state('');
  let paste = $state(/** @type {'' | 'checking' | 'unknown' | 'unreachable'} */ (''));
  const LINK_MSG = { declined: DECLINED, expired: EXPIRED, unreachable: 'AcoustID couldn’t be reached. Try again in a minute, or go on without it.' };
  const PASTE_MSG = { unknown: UNKNOWN, unreachable: 'AcoustID couldn’t be reached, so the key isn’t saved. Try again in a minute, or go on without it.' };
  const linkMsg = $derived(link.state === 'declined' || link.state === 'expired' || link.state === 'unreachable' ? link.said || LINK_MSG[link.state] : '');
  const pasteMsg = $derived(paste === 'unknown' || paste === 'unreachable' ? PASTE_MSG[paste] : '');

  async function save() {
    if (paste === 'checking') return;
    paste = 'checking';
    const result = await saveKey(pasted);
    paste = result.fault;
    if (!result.shown) return;
    keys.acoustid = result.shown;
    came = pasting = another = false;
    pasted = '';
  }
</script>

<h1 class="cq-h1">How your music is identified</h1>
<p class="cq-sub" style="margin: 0;">Each folder is looked up on MusicBrainz, by its tags, track count and lengths. AcoustID recognises a file by its sound, when its tags are wrong or missing.</p>
{#if !read}
  <ListWait line what="services" failed={unread} again={load} />
{:else}
  <div class="fs-lab"><span class="cq-label">MusicBrainz</span></div>
  <div class="is-two" role="radiogroup" aria-label="MusicBrainz server">
    <button type="button" role="radio" aria-checked={own ? 'false' : 'true'} class="cq-choice {own ? '' : 'is-on'}" onclick={() => ((own = false), (fault = ''))}
      ><span class="cq-radio" aria-hidden="true"></span><span class="cq-stack" style="gap: 2px;"
        ><strong>The public MusicBrainz</strong><span class="cq-hint">Nothing to set up. At most one request every 2 seconds, so a large library takes days.</span></span
      ></button
    >
    <button type="button" role="radio" aria-checked={own ? 'true' : 'false'} class="cq-choice {own ? 'is-on' : ''}" onclick={() => ((own = true), (fault = ''))}
      ><span class="cq-radio" aria-hidden="true"></span><span class="cq-stack" style="gap: 2px;"
        ><strong>Your own mirror</strong><span class="cq-hint">A copy of MusicBrainz on your network. Asked as fast as it answers.</span></span
      ></button
    >
  </div>
  {#if own}
    <div class="cq-field">
      <label class="cq-label" for="fs-mirror">Its address</label>
      <span class="is-address">
        <input
          id="fs-mirror"
          class="cq-input {fault ? 'is-bad' : ''}"
          type="url"
          placeholder="http://192.168.1.10:5000"
          autocomplete="off"
          spellcheck="false"
          aria-invalid={fault ? 'true' : 'false'}
          aria-describedby="fs-mirror-said"
          bind:value={address}
          oninput={() => (fault = '')}
          onkeydown={(event) => event.key === 'Enter' && check()}
        />
        <button type="button" class="cq-btn cq-btn--quiet" disabled={checking || !address.trim()} onclick={check}>Check</button>
      </span>
      {#if fault}
        <p id="fs-mirror-said" class="cq-fielderr" role="alert">{fault}</p>
      {:else if checking}
        <p id="fs-mirror-said" class="cq-hint" role="status">Checking that it answers a look-up and a search…</p>
      {:else if saved}
        <p id="fs-mirror-said" class="cq-hint cq-ok" role="status">✓ It answers look-ups and searches.</p>
      {:else}
        <p id="fs-mirror-said" class="cq-hint">Such as MetaBrainz’s musicbrainz-docker, with its search indexes built.</p>
      {/if}
    </div>
  {:else if fault}
    <p class="cq-fielderr" role="alert">{fault}</p>
  {/if}

  <div class="fs-lab"><span class="cq-label">AcoustID</span></div>
  {#if keys.acoustid.set && !another}
    <div class="is-good" role="status">
      <svg viewBox="0 0 34 34" aria-hidden="true"><circle cx="17" cy="17" r="17" fill="var(--accent-lms)" /><path d="M10 17.6l4.8 4.8L24.4 12.6" fill="none" stroke="var(--ink-on-accent)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" /></svg>
      <div><strong>AcoustID is connected</strong><p>Your key, ending {keys.acoustid.end}, {came ? 'came from acoustid.org and is saved' : 'is saved'}.</p></div>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (another = true)}>Use another key</button>
    </div>
  {:else}
    <div class="is-plain">
      {#if pasting}
        <div class="cq-field">
          <label class="cq-label" for="fs-key">Your AcoustID user key</label>
          <SecretField id="fs-key" placeholder="From acoustid.org, after signing in" bad={paste === 'unknown'} describedby="fs-key-said" bind:value={pasted} oninput={() => (paste = '')} enter={save} />
          {#if pasteMsg}<p id="fs-key-said" class="cq-fielderr" role="alert">{pasteMsg}</p>{/if}
        </div>
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--primary" disabled={paste === 'checking' || !pasted.trim()} onclick={save}>{paste === 'checking' ? 'Checking with AcoustID…' : 'Save the key'}</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => ((pasting = false), (paste = ''))}>Cancel</button>
        </div>
      {:else if link.state === 'waiting'}
        <p class="cq-row" style="gap: 10px; flex-wrap: nowrap;" role="status">
          <span class="cq-livedot" style="flex: none;" aria-hidden="true"></span>{link.url ? `Waiting for your approval on acoustid.org. The link works until ${link.until}.` : 'Asking AcoustID for a key…'}
        </p>
        <div class="cq-row">
          {#if link.url}<a class="cq-btn cq-btn--primary" href={link.url}>Open acoustid.org</a>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => connecting.cancel()}>Cancel</button>
        </div>
      {:else}
        {#if linkMsg}<p class="cq-fielderr" role="alert">{linkMsg}</p>{/if}
        <p>From 1 January 2027 AcoustID needs a key of your own. Connecting opens acoustid.org: approve there, and it brings you back here with the key.</p>
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--primary" onclick={() => connecting.leave('/start')}>Connect with AcoustID</button>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (connecting.cancel(), (pasting = true))}>Paste a key</button>
          {#if another}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (another = false)}>Keep the one there</button>{/if}
        </div>
      {/if}
    </div>
    {#if !keys.acoustid.set}
      <p class="cq-hint cq-warn">Without a key, files with wrong or missing tags can’t be identified. You can add it later, in Settings → Services and keys.</p>
    {/if}
  {/if}
{/if}

<style>
  .is-two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .is-address { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
  .is-plain { display: flex; flex-direction: column; gap: 12px; padding: 16px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); }
  .is-plain > p { margin: 0; font-size: 15px; }
  .is-plain > p:not(.cq-fielderr) { color: var(--ink-body); }
  .is-good { display: flex; gap: 14px; align-items: flex-start; padding: 16px; border-radius: var(--r-lg); border: 1px solid rgba(126, 214, 188, 0.55); background: rgba(126, 214, 188, 0.09); }
  .is-good svg { flex: none; width: 34px; height: 34px; }
  .is-good div { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
  .is-good strong { font-size: 18px; }
  .is-good p { margin: 0; font-size: 15px; color: var(--ink-body); }
  @media (max-width: 640px) {
    .is-two { grid-template-columns: minmax(0, 1fr); }
    .is-good { flex-wrap: wrap; }
    .is-good div { flex: 1 1 calc(100% - 48px); }
    .is-good .cq-btn { flex: 1 1 100%; background: var(--fill-raised); }
  }
</style>
