<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The design system's SettingRow: toggle, choice, number, text, readonly,
     action, and the group separator. The amber dot comes from a '?' in the
     row's marks, never by hand. A row with onTap is a button for keyboard
     and screen readers too; otherwise it looks the same as in the design. -->
<script>
  import Toggle from './Toggle.svelte';

  /**
   * @type {{
   *   type?: 'toggle' | 'choice' | 'number' | 'text' | 'readonly' | 'action' | 'group',
   *   label?: string, note?: string | null, value?: unknown, marks?: string, accent?: string,
   *   danger?: boolean, onTap?: () => void, onChange?: (on: boolean) => void, style?: string
   * }}
   */
  let { type = 'readonly', label = '', note = null, value = null, marks = '', accent, danger = false, onTap, onChange, style = '' } =
    $props();

  let down = $state(false);
  const pending = $derived(marks.indexOf('?') >= 0);
  const isToggle = $derived(type === 'toggle');
  const shown = $derived(isToggle ? '' : value == null ? '' : String(value));
  const tappable = $derived(!isToggle && !!onTap);
  const rowStyle = $derived(
    `container-type: inline-size; container-name: srow; box-sizing: border-box; border-radius: var(--r-lg); padding: 14px 20px; background: ${
      down ? 'var(--fill-press)' : 'var(--fill-card)'
    }; border: 1px solid ${danger ? 'rgba(224,167,88,0.3)' : 'var(--line)'}; transition: background var(--dur-press) var(--ease); -webkit-tap-highlight-color: transparent;`
  );

  /** @param {KeyboardEvent} event */
  function key(event) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onTap?.();
    }
  }
</script>

{#snippet content()}
    <div data-sbody style="display: flex; align-items: center; gap: 18px; min-width: 0; min-height: 50px;">
      <div style="flex: 1; min-width: 0;">
        <div style="display: flex; align-items: center; gap: 9px;">
          <span style="font-size: var(--t-body-sm); font-weight: var(--w-semibold); color: {danger ? 'var(--accent-warn)' : 'var(--ink)'};"
            >{label}</span
          >
          {#if pending}
            <span style="width: 8px; height: 8px; border-radius: 50%; background: var(--accent-warn); flex-shrink: 0; display: block;"></span>
          {/if}
        </div>
        {#if note}
          <div style="font-size: var(--t-note); line-height: var(--lh-body); color: var(--ink-quiet); margin-top: 5px; text-wrap: pretty;">
            {note}
          </div>
        {/if}
      </div>
      {#if shown}
        <div
          data-svalue
          style="font-family: var(--font-mono); font-size: var(--t-mono); line-height: var(--lh-body); flex-shrink: 0; max-width: 100%; color: {pending
            ? 'var(--accent-warn)'
            : 'var(--ink-muted)'};"
        >
          {shown}
        </div>
      {/if}
      {#if isToggle}
        <Toggle checked={!!value} {onChange} {label} />
      {:else if tappable}
        <!-- Only a row that opens something shows the chevron (George, 16 December 2026). -->
        <!-- The design system's chevron icon at 14 px: stroke max(2, round(14 × 0.115)) = 2. -->
        <span
          aria-hidden="true"
          style="position: relative; width: 14px; height: 14px; flex-shrink: 0; color: rgba(233,238,242,0.42); display: grid; place-items: center;"
        >
          <i style="width: 5.88px; height: 5.88px; border-left: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(225deg);"></i>
        </span>
      {/if}
    </div>
{/snippet}

{#if type === 'group'}
  <div style="display: flex; align-items: center; gap: 14px; padding: 22px 2px 8px; {style}">
    <span style="width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; background: {accent || 'var(--ink-quiet)'}; display: block;"></span>
    <span
      style="font-family: var(--font-mono); font-size: var(--t-label); letter-spacing: var(--track-label); text-transform: uppercase; color: {accent ||
        'var(--ink-quiet)'}; flex-shrink: 0;">{label}</span
    >
    <span style="flex: 1; height: 1px; background: var(--line); display: block;"></span>
  </div>
{:else if tappable}
  <div
    data-srow
    role="button"
    tabindex="0"
    onclick={onTap}
    onkeydown={key}
    onpointerdown={() => (down = true)}
    onpointerup={() => (down = false)}
    onpointerleave={() => (down = false)}
    style="{rowStyle} cursor: pointer; {style}"
  >
    {@render content()}
  </div>
{:else}
  <div
    data-srow
    role="group"
    aria-label={label}
    style="{rowStyle} {style}"
  >
    {@render content()}
  </div>
{/if}

<style>
  /* Here, not on the element: patterns.css puts it on a line of its own, to the left, where the
     row is narrow, which a style on the element overruled (rc.25 check). */
  [data-svalue] {
    text-align: right;
    overflow-wrap: anywhere;
  }
  @container srow (max-width: 520px) {
    [data-svalue] {
      text-align: left;
    }
  }
</style>
