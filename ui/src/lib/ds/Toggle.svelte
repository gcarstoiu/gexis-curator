<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The design system's Toggle (design/screens/ds/designsystem-0d24b8/components.js):
     a switch that acts at once, with no sheet and no confirm. -->
<script>
  /** @type {{ checked?: boolean, disabled?: boolean, onChange?: (on: boolean) => void, label?: string, style?: string }} */
  let { checked = false, disabled = false, onChange, label, style = '' } = $props();
</script>

<button
  type="button"
  role="switch"
  aria-checked={checked}
  aria-label={label}
  {disabled}
  onclick={(event) => {
    event.stopPropagation();
    if (!disabled) onChange?.(!checked);
  }}
  style="width: 60px; height: 34px; flex-shrink: 0; position: relative; border: 1px solid {checked
    ? 'rgba(126,214,188,0.5)'
    : 'var(--line-strong)'}; border-radius: 17px; padding: 0; box-sizing: border-box; background: {checked
    ? 'rgba(126,214,188,0.32)'
    : 'rgba(233,238,242,0.08)'}; opacity: {disabled ? 0.4 : 1}; transition: background var(--dur-press) var(--ease); -webkit-tap-highlight-color: transparent; cursor: pointer; {style}"
>
  <span
    style="position: absolute; top: 3px; left: {checked ? 29 : 3}px; width: 26px; height: 26px; border-radius: 50%; display: block; background: {checked
      ? 'var(--accent-lms)'
      : 'rgba(233,238,242,0.6)'}; transition: left var(--dur-press) var(--ease);"
  ></span>
</button>
