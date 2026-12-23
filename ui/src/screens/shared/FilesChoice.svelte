<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What happens to a library's files, and where copies go: asked with the library's folder,
     never of a profile (decision 0090; Find23.dc.html). In New library, and in a library's
     own settings; the sheet around it shows the explorer when a folder is to be picked. -->
<script>
  import { lib } from '../../lib/library.svelte.js';
  import { MODES } from '../start/mock.js';

  /** @type {{ mode: string, dest: string, readOnly: boolean, id?: number, disabled?: boolean, change: (mode: string) => void, browse: () => void }} */
  let { mode, dest, readOnly, id, disabled = false, change, browse } = $props();
  // Copies landing in another library's folder are written that library's way (0023).
  const home = $derived(dest ? (lib.libraries.find((l) => l.id !== id && (dest === l.folder || dest.startsWith(l.folder + '/'))) ?? null) : null);
</script>

<div class="cq-stack" role="radiogroup" aria-label="What happens to the files" style="gap: 10px;">
  {#each MODES as [key, title, note] (key)}
    <button type="button" role="radio" aria-checked={mode === key ? 'true' : 'false'} class="cq-choice {mode === key ? 'is-on' : ''}" onclick={() => change(key)}
      ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
    >
  {/each}
</div>
{#if readOnly && mode !== 'copy'}<p class="cq-fielderr" role="alert" style="margin: 0;">This folder is mounted read-only, so the library can only build a clean copy.</p>{/if}
{#if mode === 'copy'}
  <span class="cq-label">Copies go to</span>
  <div class="pk-field {dest ? '' : 'is-empty'}">
    <span class="cq-stack" style="gap: 2px; min-width: 0;"
      ><span class="cq-path" style="overflow-wrap: anywhere;">{dest || 'No folder chosen yet'}</span><span class="cq-hint"
        >{dest ? (home ? `Into the ${home.name} library: written the way it is` : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
      ></span
    >
    <button type="button" class="cq-btn cq-btn--ghost" {disabled} onclick={browse}>{dest ? 'Change' : 'Browse'}</button>
  </div>
{/if}
