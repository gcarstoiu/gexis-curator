<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A password or a key, hidden until Show is pressed (rc.31 findings, decision 0123; canvas
     page "First setup"). Its label and what is wrong with it stay with whoever asks for it. -->
<script>
  /** @type {{ id: string, value: string, bad?: boolean, autocomplete?: 'off' | 'current-password' | 'new-password', placeholder?: string, describedby?: string, oninput?: () => void, enter?: () => void }} */
  let { id, value = $bindable(), bad = false, autocomplete = 'off', placeholder = '', describedby, oninput, enter } = $props();
  let shown = $state(false);
</script>

<span class="sf">
  <input
    {id}
    class="cq-input {bad ? 'is-bad' : ''}"
    type={shown ? 'text' : 'password'}
    {autocomplete}
    {placeholder}
    spellcheck="false"
    autocapitalize="off"
    aria-invalid={bad ? 'true' : 'false'}
    aria-describedby={describedby}
    {value}
    oninput={(event) => {
      value = event.currentTarget.value;
      oninput?.();
    }}
    onkeydown={(event) => event.key === 'Enter' && enter?.()}
  />
  <!-- The field keeps the focus, and a phone its keyboard. -->
  <button type="button" aria-controls={id} onmousedown={(event) => event.preventDefault()} onclick={() => (shown = !shown)}
    ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
      ><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" /><circle cx="12" cy="12" r="2.8" />{#if shown}<path d="M4 20L20 4" />{/if}</svg
    >{shown ? 'Hide' : 'Show'}</button
  >
</span>

<style>
  .sf { position: relative; display: block; }
  .sf .cq-input { padding-right: 98px; box-sizing: border-box; }
  .sf button { position: absolute; top: 4px; right: 4px; bottom: 4px; display: inline-flex; align-items: center; gap: 7px; padding: 0 11px; border: 0; border-radius: calc(var(--r-md) - 3px); background: var(--fill-raised); color: var(--ink); font: 600 14px var(--font-ui); cursor: pointer; }
  .sf svg { display: block; width: 17px; height: 17px; }
</style>
