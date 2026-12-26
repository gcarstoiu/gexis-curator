<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- One topic's sources, in order, each on or off (K-SourceOrder.dc.html, canvas version 103;
     George, 16 December 2026, decision 0044): the first that has something is used. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import Toggle from '../../lib/ds/Toggle.svelte';
  import { SOURCE_NAMES, TOPICS } from './mock.js';

  // A library profile's order (decision 0070).
  /** @type {{ profile: number, topic: string, sources: { id: string, on: boolean }[], keys: Record<string, boolean>, changed: (order: Record<string, { id: string, on: boolean }[]>) => void, close: () => void }} */
  let { profile, topic, sources, keys, changed, close } = $props();
  // svelte-ignore state_referenced_locally
  let list = $state(sources.map((s) => ({ ...s })));
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());
  // svelte-ignore state_referenced_locally
  const about = TOPICS.find(([id]) => id === topic) ?? TOPICS[0];

  /** What a source needs, or why it is there. @param {string} id */
  function note(id) {
    // Whether it is set couldn't be read, or isn't here yet.
    if ((id === 'fanart' || id === 'theaudiodb') && !(id in keys)) return 'Needs your key, in Services and keys.';
    if (id === 'fanart') return keys.fanart ? 'Your key is set.' : 'Needs your key, in Services and keys. Skipped until then.';
    if (id === 'theaudiodb') return keys.theaudiodb ? 'Your paid key is set.' : 'Needs your paid key, in Services and keys. Skipped until then.';
    if (id === 'commons') return 'No key. Each picture has its own licence and author, kept with it.';
    if (id === 'wikipedia') return 'No key. The article’s first paragraph, CC BY-SA 4.0, credited.';
    return 'No key. Covers of the MusicBrainz release.';
  }

  /** @param {{ id: string, on: boolean }[]} next @param {string} said */
  async function save(next, said) {
    if (busy) return;
    busy = true;
    const result = await api(`/api/sources?profile=${profile}`, { topic, sources: next });
    busy = false;
    if (!isOk(result.status)) {
      failed(result, 'The order wasn’t saved');
      return;
    }
    list = result.data.order[topic];
    changed(result.data.order);
    say(said);
  }
  /** @param {number} i @param {number} by */
  function move(i, by) {
    const next = list.map((s) => ({ ...s }));
    [next[i], next[i + by]] = [next[i + by], next[i]];
    save(next, `${SOURCE_NAMES[next[i + by].id]} moved ${by < 0 ? 'up' : 'down'} for ${about[1].toLowerCase()}`);
  }
  /** @param {number} i @param {boolean} on */
  function flip(i, on) {
    const next = list.map((s, n) => (n === i ? { ...s, on } : { ...s }));
    save(next, `${on ? 'Using' : 'Not using'} ${SOURCE_NAMES[next[i].id]} for ${about[1].toLowerCase()}`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="so-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 id="so-title" class="cq-h2" style="min-width: 0;">{about[1]}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">{about[2]} Put first the source you trust most for it.</p>
    <ol class="so-list" aria-label={about[1]}>
      {#each list as s, i (s.id)}
        <li class="so-item {s.on ? '' : 'is-off'}">
          <span class="cq-mono cq-quiet so-n">{i + 1}</span>
          <span class="so-what"><strong>{SOURCE_NAMES[s.id]}</strong><span class="cq-hint">{note(s.id)}</span></span>
          <span class="so-acts">
            <button type="button" class="cq-btn cq-btn--ghost so-move" aria-label="Move {SOURCE_NAMES[s.id]} up" disabled={busy || i === 0} onclick={() => move(i, -1)}>↑</button>
            <button type="button" class="cq-btn cq-btn--ghost so-move" aria-label="Move {SOURCE_NAMES[s.id]} down" disabled={busy || i === list.length - 1} onclick={() => move(i, 1)}>↓</button>
            <Toggle checked={s.on} label={'Use ' + SOURCE_NAMES[s.id]} onChange={(on) => flip(i, on)} />
          </span>
        </li>
      {/each}
    </ol>
    <p class="cq-hint" style="margin: 0;">The first source that has something is used; the next ones only for artists or albums it has nothing for. Used from the next look-up.</p>
  </div>
</div>
