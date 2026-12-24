<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Home, Identify and Library when the last library was removed (decision 0093;
     Find25.dc.html), or when the libraries couldn't be read. -->
<script>
  import { lib, loadLibraries, newLibrary } from '../../lib/library.svelte.js';

  /** @type {{ title: string }} */
  let { title } = $props();
</script>

<div class="cq-page" style="max-width: none;">
  <h1 class="cq-h1">{title}</h1>
  <div class="cq-empty" style="margin: 48px auto 0;">
    {#if lib.failed}
      <h2 class="cq-h2" style="margin: 0;">The curator didn’t answer</h2>
      <p class="cq-sub" style="margin: 0;">Its libraries couldn’t be read. Check that it is running, then try again.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={loadLibraries}>Try again</button>
    {:else}
      <h2 class="cq-h2" style="margin: 0;">No library yet</h2>
      <p class="cq-sub" style="margin: 0;">Add the folder that holds your music. Your profiles, keys and settings are kept.</p>
      <button type="button" class="cq-btn cq-btn--primary" onclick={() => (newLibrary.open = true)}>New library</button>
    {/if}
  </div>
</div>
