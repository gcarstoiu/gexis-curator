<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Clearing the undo records asks first, as drawn on the design canvas (Settings.dc.html,
     version 53). Drawn and built as Claude's call under decision 0029, for George's
     review at the end of Phase 6. -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { undo, clearUndo, size } from '../../lib/applying.svelte.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function clear() {
    busy = true;
    const freed = size(undo.bytes);
    const result = await clearUndo();
    busy = false;
    close();
    if (isOk(result.status)) say(`Undo records cleared · ${freed} freed`);
    else failed(result, 'The undo records weren’t cleared');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="cu-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <h2 id="cu-title" class="cq-h2">Clear the undo records?</h2>
  <p class="cq-sub">
    This frees {size(undo.bytes)}. {undo.albums === 1 ? 'The album written so far can no longer be put back; its files stay' : `The ${undo.albums} albums written so far can no longer be put back; their files stay`} as they are now.
  </p>
  <div class="cq-row">
    <button type="button" class="cq-btn cq-warn" disabled={busy} onclick={clear}>Clear undo records</button>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
  </div>
</div>
