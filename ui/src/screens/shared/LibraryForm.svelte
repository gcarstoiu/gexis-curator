<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start's library step: the library's folder, what happens to the files, and where its
     albums go. Folders are chosen by browsing (design/screens/Picks.dc.html, canvas version 83;
     decision 0040): while browsing, the explorer takes the form's place, and `browsing` tells
     the step around it to step aside. The players that read it are its profile's (0123). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import Explorer from './Explorer.svelte';
  import FilesChoice from './FilesChoice.svelte';

  /** @type {{ value: import('../../lib/first.svelte.js').Chosen, ready: boolean, browsing?: '' | 'library' | 'copies' }} */
  let { value = $bindable(), ready = $bindable(), browsing = $bindable('') } = $props();

  // The choices start from what was chosen before.
  const was = untrack(() => value);
  let folder = $state(was.folder ? { path: was.folder, writable: was.writable } : null);
  let modeId = $state(was.mode);
  let dest = $state(was.copy_to ?? '');
  let mounts = $state(-1);

  onMount(async () => {
    const { status, data } = await api('/api/folders');
    if (isOk(status)) mounts = data.folders.length;
  });

  const goes = $derived(modeId !== 'inplace');
  const readOnly = $derived(!!folder && !folder.writable && modeId !== 'copy');

  $effect(() => {
    value = { folder: folder?.path ?? '', writable: folder?.writable ?? true, mode: modeId, copy_to: goes && dest ? dest : null };
    ready = !!folder && !readOnly && (!goes || !!dest);
  });

  /** @param {{ path: string, writable?: boolean }} picked */
  function pickFolder(picked) {
    folder = { path: picked.path, writable: picked.writable ?? true };
    // A folder mounted read-only can only have a clean copy built.
    if (!folder.writable) modeId = 'copy';
    // Its albums can't go into the folder they come from.
    if (dest && (dest === picked.path || dest.startsWith(picked.path + '/'))) dest = '';
    browsing = '';
  }
</script>

{#if browsing === 'library'}
  <div class="cq-stack" style="gap: 12px;">
    <h2 class="cq-h2" style="margin: 0;">The library’s folder</h2>
    <p class="cq-sub" style="margin: 0;">Open folders until you’re in the one that holds this library’s music, then use it.</p>
    <Explorer purpose="library" pick={pickFolder} cancel={() => (browsing = '')} />
  </div>
{:else if browsing === 'copies'}
  <div class="cq-stack" style="gap: 12px;">
    <h2 class="cq-h2" style="margin: 0;">Where its albums go</h2>
    <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside this library’s own.</p>
    <Explorer purpose="copies" exclude={folder?.path ?? ''} pick={(picked) => ((dest = picked.path), (browsing = ''))} cancel={() => (browsing = '')} />
  </div>
{:else}
  <div class="cq-stack" style="gap: 14px;">
    <span class="cq-label">Folder</span>
    {#if mounts === 0}
      <p class="cq-fielderr" role="alert">No folder the curator can use is mounted yet. Mounts under system paths such as /opt and /var are left out: mount your music at another path, such as /music, then open this page again.</p>
    {/if}
    <div class="pk-field {folder ? '' : 'is-empty'}">
      <span class="cq-stack" style="gap: 2px; min-width: 0;"
        ><span class="cq-path" style="overflow-wrap: anywhere;">{folder?.path ?? 'No folder chosen yet'}</span><span class="cq-hint"
          >{folder ? (folder.writable ? 'Mounted with write access' : 'Mounted read-only') : 'Browse the folders mounted into the container'}</span
        ></span
      >
      <button type="button" class="cq-btn cq-btn--ghost" disabled={mounts === 0} onclick={() => (browsing = 'library')}>{folder ? 'Change' : 'Browse'}</button>
    </div>
    <span class="cq-label">What happens to the files</span>
    <FilesChoice mode={modeId} {dest} readOnly={!!folder && !folder.writable} disabled={!folder} change={(to) => (modeId = to)} browse={() => (browsing = 'copies')} />
  </div>
{/if}
