<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An album whose edit couldn't be written, on its page: it waits there for the user, who
     has it written again or drops it. -->
<script>
  import { api, isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { pokeJobs } from '../../lib/library.svelte.js';
  import { loadAlbums } from '../../lib/albums.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';

  /** @type {{ album: import('../../lib/albums.svelte.js').Album }} */
  let { album } = $props();
  let busy = $state(false);

  /** @param {boolean} again */
  async function act(again) {
    busy = true;
    const result = await api(`/api/proposals/${album.proposal}/${again ? 'apply?now=1' : 'drop'}`, {});
    if (!isOk(result.status)) failed(result, again ? 'Your edit wasn’t written' : 'Your edit wasn’t dropped');
    else say(again ? startedOf(result.data.job) : 'Your edit is dropped');
    await Promise.all([loadAlbums(), again ? pokeJobs() : null]);
    busy = false;
  }
</script>

<div class="cq-actions">
  <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={() => act(true)}>Try again</button>
  <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={() => act(false)}>Drop it</button>
</div>
