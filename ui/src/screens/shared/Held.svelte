<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A sheet, open while `of` is something. What it was opened with stays as it was for what it
     still does once it is closed, such as an answer that arrives after: read from the page, it
     was null by then, and the page failed (George's log of 24 December 2026). -->
<script generics="T">
  import { untrack } from 'svelte';

  /** @type {{ of: T | null | undefined, children: import('svelte').Snippet<[T]> }} */
  let { of, children } = $props();
  let last = untrack(() => of);
  const now = $derived.by(() => {
    if (of != null) last = of;
    return /** @type {T} */ (last);
  });
</script>

{#if of != null}{@render children(now)}{/if}
