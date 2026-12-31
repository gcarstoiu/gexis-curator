<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A library whose last check found nothing where it had albums (R31-empty.dc.html on the
     canvas), or whose folder isn't there at all (gone, as the service says it): most likely its
     disk isn't connected. At the top of Home, Library and Identify,
     until a check finds its music again, or the user says that it really is empty. The folder a
     library's music comes from is named by its path, as everywhere. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { lib, pokeJobs, shownLibrary, sourcesOf } from '../../lib/library.svelte.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  const library = $derived(shownLibrary());
  const those = $derived(library ? [library, ...sourcesOf(library)].filter((l) => l.empty || l.gone) : []);
  let asking = $state(/** @type {number | null} */ (null));
  /** @param {number} n */
  const albums = (n) => `${n.toLocaleString('en-GB')} ${n === 1 ? 'album' : 'albums'}`;
  /** A check of it goes on, or waits to. @param {number} id */
  const checking = (id) => lib.jobs.some((j) => j.library === String(id) && j.kind === 'scan' && ['running', 'queued', 'paused'].includes(j.state));

  /** @param {number} id @param {'scan' | 'emptied'} what */
  async function ask(id, what) {
    const result = await api(`/api/libraries/${id}/${what}`, {});
    await pokeJobs();
    if (!isOk(result.status)) failed(result, 'The check didn’t start');
    else say('Looking at its folder again · nothing is changed there');
  }
</script>

{#each those as l (l.id)}
  {@const n = l.counts.albums}
  <div class="en" role="region" aria-label={l.gone ? 'A folder that is gone' : 'An empty folder'}>
    <p><strong>{l.source_for ? l.folder : l.name}: its folder {l.gone ? 'isn’t there.' : 'is empty.'}</strong> Is its disk or share connected? Everything the curator knows of its {albums(n)} is kept, and nothing is moved or copied into it meanwhile.</p>
    <button type="button" class="cq-btn cq-btn--primary" disabled={checking(l.id)} onclick={() => ask(l.id, 'scan')}>Check again</button>
    <button type="button" class="cq-btn cq-btn--ghost" disabled={checking(l.id)} onclick={() => (asking = l.id)}>{l.gone ? 'It is gone for good' : 'It really is empty'}</button>
  </div>
  {#if asking === l.id}
    <ConfirmSheet title={`Forget ${albums(n)}?`} lines={['The curator forgets what it knew of them, and what waits for them. No file is touched.']} confirm={l.gone ? 'It is gone' : 'It is empty'} go={() => ask(l.id, 'emptied')} close={() => (asking = null)} />
  {/if}
{/each}

<style>
  .en { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); font-size: 15px; color: var(--ink-body); }
  .en p { flex: 1 1 420px; margin: 0; overflow-wrap: anywhere; }
  .en strong { color: var(--ink); }
  @media (max-width: 640px) {
    .en p, .en .cq-btn { flex: 1 1 100%; }
  }
</style>
