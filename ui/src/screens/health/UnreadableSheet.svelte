<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A file that doesn't play, from the health report (decisions 0040, 0113): what is wrong with
     it, and quarantine for it (0105); or leaving it as it is and no longer flagged. One that
     can't be read is then left out of identifying and editing. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { current, loadReport } from '../../lib/library.svelte.js';
  import { loadProposals } from '../../lib/matching.svelte.js';
  import { loadAlbums } from '../../lib/albums.svelte.js';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';

  /** @type {{ folder: string, name: string, close: () => void }} */
  let { folder, name, close } = $props();
  const library = $derived(current());
  let found = $state.raw(/** @type {any} */ (null));

  onMount(async () => {
    const result = await api(`/api/libraries/${library?.id ?? 0}/unreadable?${new URLSearchParams({ folder, name })}`);
    if (!isOk(result.status)) {
      failed(result, 'The file couldn’t be looked at');
      close();
    } else if (!result.data.files.length) {
      say(`${name} plays now`);
      close();
      await loadAlbums();
    } else found = result.data;
  });

  async function leave() {
    const result = await api(`/api/libraries/${library?.id ?? 0}/leave`, { folder, name, ignore: true });
    if (!isOk(result.status)) return failed(result, 'That wasn’t kept');
    await Promise.all([loadReport(), loadProposals(), loadAlbums()]);
    say(`${name} is left as it is and no longer flagged`);
  }
</script>

{#if found && library}
  <QuarantineSheet library={library.id} files={found.files} to={found.to} how={found.how} root={found.root} leave={leave} close={close} />
{/if}
