<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A plugin's sheet, as drawn on the design canvas (Plugins.dc.html, version 47):
     its switch, the hosts it contacts, and the settings its plugin.json declares.
     A row with onlyWhen shows only while that holds. Drawn and built as Claude's
     call under decision 0029, for George's review at the end of Phase 3. -->
<script>
  import { onMount } from 'svelte';
  import SettingRow from '../../lib/ds/SettingRow.svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, failed, sentence } from '../../lib/toast.svelte.js';
  import { when } from '../../lib/library.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import SecretField from '../shared/SecretField.svelte';
  import { usedOf } from './mock.js';

  /** @typedef {import('./types').Row} Row */
  /** @typedef {import('./types').Plugin} Plugin */

  /** @type {{ plugin: Plugin, changed: (plugin: Plugin) => void, close: () => void }} */
  let { plugin, changed, close } = $props();

  let editing = $state('');
  let draft = $state('');
  /** Why what was typed wasn't kept. */
  let bad = $state('');
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  const kinds = $derived(plugin.kinds.map((k) => k.replace('_', ' ')).join(', '));
  const hosts = $derived(
    plugin.hosts.length === 0
      ? plugin.contacts
        ? `Contacts ${plugin.contacts}.`
        : 'Contacts nothing outside.'
      : 'Contacts ' +
          plugin.hosts.map((h) => `${h.host}, at most ${rate(h.per_second)}`).join('; ') +
          (plugin.contacts ? `; and ${plugin.contacts}` : '') +
          '.',
  );
  // A notifier's sheet can send a test message (Phase 10), switched on or not.
  const notifier = $derived(plugin.kinds.includes('notifier') && plugin.form === 'python');
  let testing = $state(false);
  const lastLine = $derived(
    !plugin.last
      ? 'Nothing sent yet.'
      : plugin.last.ok
        ? `Last message sent ${when(plugin.last.at)}.`
        : `The last message failed, ${when(plugin.last.at)}: ${plugin.last.error}`,
  );

  async function test() {
    testing = true;
    // Asked of this one, also when another's sheet is open by the time it answers.
    const of = plugin;
    const result = await api(`/api/plugins/${of.id}/test`, {});
    testing = false;
    if (!isOk(result.status)) {
      failed(result, 'The test message wasn’t sent');
      return;
    }
    const { data } = result;
    changed({ ...of, last: data.last });
    if (data.result?.ok) say('Test message sent');
    else fail([{ head: 'The test message failed:', text: 'the sheet says why.' }]);
  }

  /** @param {number} perSecond */
  function rate(perSecond) {
    if (perSecond >= 1) return `${perSecond} ${perSecond === 1 ? 'request' : 'requests'} a second`;
    const every = Math.round(1 / perSecond);
    return `1 request every ${every} seconds`;
  }

  /** @param {Row} row */
  function shows(row) {
    if (!row.onlyWhen) return true;
    const [key, want] = row.onlyWhen;
    const now = key === 'enabled' ? plugin.enabled : plugin.settings.find((s) => s.key === key)?.value;
    return now === want;
  }

  /** @param {Row} row */
  function shown(row) {
    if (row.secret) return row.set ? `•••• ${row.end}` : 'Not set';
    if (row.type === 'text') return row.value || 'Not set';
    return row.value;
  }

  /** @param {Row} row */
  function note(row) {
    const parts = [row.note];
    if (row.secret) parts.push('Kept on this server and never shown in full.');
    if (row.scope === 'library') parts.push('The starting value for every library.');
    return parts.filter(Boolean).join(' ') || null;
  }

  /** @param {boolean} on */
  async function flip(on) {
    const result = await api(`/api/plugins/${plugin.id}/switch`, { on });
    if (!isOk(result.status)) {
      failed(result, `${plugin.name} wasn’t switched ${on ? 'on' : 'off'}`);
      return;
    }
    const { data } = result;
    changed(data.plugin);
    say(plugin.name + (on ? ' switched on' : ' switched off'));
  }

  /** @param {string} key @param {unknown} value @param {string} message */
  async function save(key, value, message) {
    const result = await api(`/api/plugins/${plugin.id}/settings`, { key, value });
    if (result.status === 422) {
      bad = sentence(result, 'That doesn’t suit this setting.');
      return;
    }
    if (!isOk(result.status)) {
      failed(result, 'The setting wasn’t saved');
      return;
    }
    const { data } = result;
    changed(data.plugin);
    editing = '';
    bad = '';
    say(message);
  }

  /** @param {Row} row */
  function edit(row) {
    editing = row.key;
    bad = '';
    draft = row.secret || row.value == null ? '' : String(row.value);
  }

  /** What a number setting takes, in the service's words. @param {Row} row */
  function takes(row) {
    if (row.type !== 'number') return '';
    if (row.min != null && row.max != null) return `Between ${row.min} and ${row.max}.`;
    return row.min != null ? `At least ${row.min}.` : row.max != null ? `At most ${row.max}.` : '';
  }

  /** @param {Row} row */
  function submit(row) {
    if (row.secret && !draft.trim()) {
      // Nothing typed: what is kept stays. Remove the token takes it away.
      editing = '';
      return;
    }
    if (row.type === 'number') {
      const number = Number(draft);
      if (draft.trim() === '' || !Number.isFinite(number)) {
        bad = 'That isn’t a number.';
        return;
      }
      save(row.key, number, 'Saved');
    } else {
      save(row.key, draft, 'Saved');
    }
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="ps-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between;">
      <h2 id="ps-title" class="cq-h2">{plugin.name}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <div class="cq-stack" style="gap: 4px;">
      <span class="cq-li__meta">{kinds} · {plugin.builtin ? 'built in' : `${plugin.version} · ${plugin.licence} · ${plugin.origin === 'catalogue' ? 'from the catalogue' : 'added by hand'}`}</span>
      {#if !plugin.builtin}{#each usedOf(plugin) as [where, how] (where)}<span style="font-size: 15px;"><strong>{where}</strong> {how}</span>{/each}{/if}
      <span class="cq-hint">{hosts}</span>
    </div>
    <div class="cq-card" style="gap: 8px; padding: 0; border: 0; background: transparent;">
      <SettingRow
        type="toggle"
        label={'Use ' + plugin.name}
        value={plugin.enabled}
        note={plugin.enabled ? 'Used from the next job.' : 'Switched off. Fill in its settings, then switch it on.'}
        marks="N"
        onChange={flip}
      />
      {#if plugin.settings.length}
        <SettingRow type="group" label="Its settings" accent="var(--group-enrich)" />
      {/if}
      {#each plugin.settings.filter(shows) as row (row.key)}
        {#if row.type === 'toggle'}
          <SettingRow type="toggle" label={row.label} value={row.value} note={note(row)} marks="N" onChange={(on) => save(row.key, on, `${row.label}: ${on ? 'on' : 'off'}`)} />
        {:else}
          <SettingRow type={/** @type {'text' | 'number' | 'choice'} */ (row.type)} label={row.label} value={shown(row)} note={note(row)} marks="N" onTap={() => edit(row)} />
          {#if editing === row.key}
            {#if row.type === 'choice'}
              <div class="cq-stack" style="gap: 10px; padding: 12px 4px 4px;" role="radiogroup" aria-label={row.label}>
                {#each row.options as option, i (i)}
                  <button type="button" role="radio" aria-checked={row.value === option ? 'true' : 'false'} class="cq-choice {row.value === option ? 'is-on' : ''}" onclick={() => save(row.key, option, 'Saved')}><span class="cq-radio" aria-hidden="true"></span><strong>{option}</strong></button>
                {/each}
              </div>
            {:else}
              <div class="cq-field" style="padding: 12px 4px 4px;">
                <label class="cq-label" for="ps-{row.key}">{row.label}</label>
                {#if row.secret}
                  <SecretField id="ps-{row.key}" placeholder={row.set ? `•••• ${row.end}` : ''} bad={!!bad} describedby="ps-{row.key}-said" bind:value={draft} enter={() => submit(row)} />
                {:else}
                  <input
                    id="ps-{row.key}"
                    class="cq-input {bad ? 'is-bad' : ''}"
                    type="text"
                    inputmode={row.type === 'number' ? 'decimal' : 'text'}
                    autocomplete="off"
                    spellcheck="false"
                    aria-invalid={bad ? 'true' : 'false'}
                    aria-describedby="ps-{row.key}-said"
                    bind:value={draft}
                    onkeydown={(event) => event.key === 'Enter' && submit(row)}
                  />
                {/if}
                {#if bad}
                  <p id="ps-{row.key}-said" class="cq-fielderr" role="alert">{bad}</p>
                {:else if takes(row)}
                  <p id="ps-{row.key}-said" class="cq-hint" style="margin: 0;">{takes(row)}</p>
                {/if}
                <div class="cq-row" style="margin-top: 6px;">
                  <button type="button" class="cq-btn cq-btn--quiet" onclick={() => submit(row)}>Save</button>
                  {#if row.secret && row.set}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => save(row.key, null, 'Token removed')}>Remove the token</button>{/if}
                  <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (editing = '')}>Cancel</button>
                </div>
              </div>
            {/if}
          {/if}
        {/if}
      {/each}
    </div>
    {#if notifier}
      <div class="cq-row" style="flex-wrap: wrap; gap: 8px 16px; align-items: center;">
        <button type="button" class="cq-btn cq-btn--quiet" disabled={testing || !!plugin.blocked} onclick={test}>{testing ? 'Sending…' : 'Send a test message'}</button>
        <span class="cq-hint {plugin.last && !plugin.last.ok ? 'cq-warn' : ''}">{lastLine}</span>
      </div>
    {/if}
  </div>
</div>
