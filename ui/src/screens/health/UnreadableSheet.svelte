<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A file that can't be read, from the health report (decision 0040): what is wrong with it,
     read again now, and quarantine for it (0105); or leaving it as it is and no longer
     flagged, which identifying and editing then skip. -->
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
      failed(result, 'The file couldn’t be read again');
      close();
    } else if (!result.data.files.length) {
      say(`${name} can be read now`);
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
