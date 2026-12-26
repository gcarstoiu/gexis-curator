<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Settings that aren't here yet, or couldn't be read: never shown as if there were none. -->
<script>
  /** @type {{ failed: boolean, again: () => void }} */
  let { failed, again } = $props();
</script>

{#if failed}
  <p class="cq-hint" role="alert" style="margin: 0;">Couldn’t be read.</p>
  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={again}>Try again</button></div>
{:else}
  <p class="cq-hint" role="status" style="margin: 0;">Reading…</p>
{/if}
