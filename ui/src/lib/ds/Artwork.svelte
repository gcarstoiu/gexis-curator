<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The design system's Artwork: album art at any size, keeping its size
     whether or not an image loads, with its own empty state. -->
<script>
  /** @type {{ src?: string | null, size?: string, radius?: string, note?: string | null, lift?: boolean, style?: string, onfail?: () => void }} */
  let { src = null, size = 'var(--art)', radius = 'var(--r-card)', note = 'artwork pending', lift = true, style = '', onfail } = $props();
  let failed = $state(false);
  // Another image (another album, or asked again) gets its own chance to load.
  $effect(() => {
    void src;
    failed = false;
  });
  const empty = $derived(!src || failed);
</script>

<div
  style="position: relative; width: {size}; height: {size}; flex-shrink: 0; border-radius: {radius}; overflow: hidden; background: var(--bg-well); box-shadow: {lift
    ? 'var(--lift-art)'
    : 'none'}; {style}"
>
  {#if !empty}
    <img {src} alt="" onerror={() => ((failed = true), onfail?.())} style="width: 100%; height: 100%; object-fit: cover; display: block;" />
  {:else}
    <div
      style="position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 20px; background: linear-gradient(160deg, rgba(126,214,188,0.07), rgba(242,164,143,0.06));"
    >
      <div style="width: 22%; aspect-ratio: 1; border-radius: 50%; border: 2px solid rgba(126,214,188,0.4); display: grid; place-items: center;">
        <span style="width: 24%; aspect-ratio: 1; border-radius: 50%; background: rgba(126,214,188,0.45); display: block;"></span>
      </div>
      {#if note}
        <span
          style="font-family: var(--font-mono); font-size: var(--t-label); letter-spacing: var(--track-label-sm); text-transform: uppercase; color: var(--ink-quiet); text-align: center; padding: 0 12%;">{note}</span
        >
      {/if}
    </div>
  {/if}
  <span style="position: absolute; inset: 0; border-radius: {radius}; box-shadow: var(--ring); pointer-events: none;"></span>
</div>
