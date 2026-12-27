<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What happens to a library's files, and the folder its albums go into when they are moved
     or copied (decision 0092; Find24.dc.html): asked with the library's folder, never of a
     profile (0090). At first start, in New library, and in a library's own settings; what is
     around it shows the explorer when a folder is to be picked. -->
<script>
  import { landsIn } from '../../lib/library.svelte.js';
  import { MODES } from '../start/modes.js';

  /** settled: the folder can't be another one, as albums are there. @type {{ mode: string, dest: string, readOnly: boolean, id?: number, disabled?: boolean, settled?: boolean, change: (mode: string) => void, browse: () => void }} */
  let { mode, dest, readOnly, id, disabled = false, settled = false, change, browse } = $props();
  // Albums that land in another library's folder come into that library, its way (0023).
  const home = $derived(landsIn(dest, id));
</script>

<div class="cq-stack" role="radiogroup" aria-label="What happens to the files" style="gap: 10px;">
  {#each MODES as [key, title, note] (key)}
    <button type="button" role="radio" aria-checked={mode === key ? 'true' : 'false'} class="cq-choice {mode === key ? 'is-on' : ''}" onclick={() => change(key)}
      ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
    >
  {/each}
</div>
{#if readOnly && mode !== 'copy'}<p class="cq-fielderr" role="alert" style="margin: 0;">This folder is mounted read-only, so the library can only build a clean copy.</p>{/if}
{#if mode !== 'inplace'}
  <span class="cq-label">{mode === 'copy' ? 'The copy goes to' : 'The new folder'}</span>
  <div class="pk-field {dest ? '' : 'is-empty'}">
    <span class="cq-stack" style="gap: 2px; min-width: 0;"
      ><span class="cq-path" style="overflow-wrap: anywhere;">{dest || 'No folder chosen yet'}</span><span class="cq-hint"
        >{dest ? (home ? `Into the ${home.name} library: its albums show there, written its way` : settled ? 'Albums are there already, so it stays' : 'Mounted with write access') : 'Browse for a folder mounted with write access'}</span
      ></span
    >
    {#if !settled}<button type="button" class="cq-btn cq-btn--ghost" {disabled} onclick={browse}>{dest ? 'Change' : 'Browse'}</button>{/if}
  </div>
{/if}
