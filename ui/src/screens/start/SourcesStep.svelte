<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start: the keys of the sources of covers, pictures and biographies, and the order they
     are asked in (decision 0123; canvas page "First setup"). Nothing is asked of them yet. -->
<script>
  import { onMount } from 'svelte';
  import { KEYED, keys, loadKeys } from '../../lib/keys.svelte.js';
  import { SOURCE_NAMES } from '../settings/mock.js';
  import ListWait from '../shared/ListWait.svelte';
  import SourceOrder from '../shared/SourceOrder.svelte';

  /** @type {{ profile: import('../../lib/profiles.svelte.js').Profile, key: (service: import('../../lib/keys.svelte.js').Keyed) => void, change: (topic: string) => void }} */
  let { profile, key, change } = $props();
  onMount(loadKeys);

  const GIVES = {
    fanart: 'Covers, artist pictures and backgrounds. The key is free with an account.',
    theaudiodb: 'Covers, pictures, backgrounds and biographies. Needs a paid key.',
  };
  const TOPICS = [
    ['cover', 'Album cover'],
    ['picture', 'Artist picture'],
    ['background', 'Artist background'],
    ['biography', 'Biography'],
  ];
</script>

<h1 class="cq-h1">Covers, pictures and biographies</h1>
<p class="cq-sub" style="margin: 0;">Once albums are identified, Library can add these to them. Two of the sources need a key of your own, and are skipped until they have it.</p>
<div class="fs-lab"><span class="cq-label">Your keys</span></div>
{#if !keys.read}
  <ListWait line what="keys" path="/api/keys" failed={keys.failed} again={loadKeys} />
{:else}
  <div class="cq-box">
    {#each KEYED as [id] (id)}
      <div class="ss-key">
        <span><strong>{SOURCE_NAMES[id]}</strong><small>{GIVES[id]}</small></span>
        {#if keys[id].set}<em>✓ Key saved · •••• {keys[id].end}</em><button type="button" class="cq-btn cq-btn--ghost" aria-label="Change the key for {SOURCE_NAMES[id]}" onclick={() => key(id)}>Change</button>
        {:else}<button type="button" class="cq-btn cq-btn--quiet" aria-label="Add a key for {SOURCE_NAMES[id]}" onclick={() => key(id)}>Add a key</button>{/if}
      </div>
    {/each}
  </div>
{/if}
<div class="fs-lab"><span class="cq-label">Asked in this order</span><span class="cq-hint">The first source that has something is used. Put first the one you trust most.</span></div>
<SourceOrder {profile} topics={TOPICS} {change} />
<p class="cq-hint">Nothing is asked now, only when you start Covers or Artist pictures. Both stay in Settings: keys in Services and keys, the order in Profiles.</p>

<style>
  .ss-key { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; padding: 13px 8px 13px 16px; border-bottom: 1px solid var(--line); }
  .ss-key:last-child { border-bottom: 0; }
  .ss-key > span { flex: 1 1 250px; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .ss-key strong { font-size: 16px; }
  .ss-key small { font-size: 14px; color: var(--ink-quiet); }
  .ss-key em { font-style: normal; font-size: 14px; color: var(--accent-lms); }
  .ss-key .cq-btn--quiet { margin-right: 8px; }
  @media (max-width: 640px) {
    .ss-key > span { flex: 1 1 100%; }
    .ss-key em { flex: 1; }
  }
</style>
