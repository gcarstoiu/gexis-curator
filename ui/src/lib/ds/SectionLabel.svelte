<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The design system's SectionLabel: the uppercase mono label with a rule
     running off to the right, and an optional count. A label too long for the
     width wraps (Phase 4), where the design system's kept it on one line and
     pushed the count off a phone's screen. -->
<script>
  /** @type {{ children?: import('svelte').Snippet, count?: string | number | null, accent?: string, rule?: boolean, style?: string }} */
  let { children, count = null, accent, rule = true, style = '' } = $props();
</script>

<div style="display: flex; align-items: center; gap: 14px; min-width: 0; {style}">
  {#if accent}
    <span style="width: 9px; height: 9px; border-radius: 50%; background: {accent}; flex-shrink: 0; display: block;"></span>
  {/if}
  <span
    style="font-family: var(--font-mono); font-size: var(--t-label-sm); font-weight: var(--w-semibold); letter-spacing: var(--track-label); text-transform: uppercase; color: {accent ||
      'var(--ink-quiet)'}; flex-shrink: 1; min-width: 0; overflow-wrap: anywhere;">{@render children?.()}</span
  >
  {#if rule}
    <span style="flex: 1; height: 1px; background: var(--line); display: block;"></span>
  {/if}
  {#if count != null}
    <span style="font-family: var(--font-mono); font-size: var(--t-label-sm); letter-spacing: 0.1em; color: var(--ink-quiet); flex-shrink: 0;">{count}</span>
  {/if}
</div>
