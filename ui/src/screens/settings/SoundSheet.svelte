<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The sound analysis's settings, as drawn on the design canvas (SoundAnalysis.dc.html,
     version 121; decision 0047): when it runs, albums at the same time, priority, how sure
     before writing; and MTG's models, with their licence shown before the download (0045). -->
<script>
  import { onMount } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { sound, holds, loadSound, saveSound, getModels, removeModels } from '../../lib/sound.svelte.js';
  import { changeProfile, profileQuery } from '../../lib/profiles.svelte.js';
  import { WHEN, PRIORITY, LEVELS } from './mock.js';

  // How sure the analysis must be is a library profile's (decision 0070); the rest is the
  // curator's.
  /** @type {{ what: 'when' | 'at' | 'priority' | 'sure' | 'models', profile?: import('../../lib/profiles.svelte.js').Profile | null, close: () => void }} */
  let { what, profile = null, close } = $props();
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => {
    dialog?.focus();
    if (what === 'at') loadSound();
  });

  let when = $state(sound.settings.when);
  let from = $state(sound.settings.from);
  let until = $state(sound.settings.until);
  let at = $state(sound.settings.at);
  const clock = /^([01]\d|2[0-3]):[0-5]\d$/;
  const timesOk = $derived(when !== 'between' || (clock.test(from) && clock.test(until) && from !== until));
  const gb = (/** @type {number} */ bytes) => `${Math.round(bytes / 1e9)} GB`;
  const tenth = (/** @type {number} */ x) => `${x.toFixed(1)} GB`;
  const server = $derived(sound.server);
  const mem = $derived(holds(at));

  const TITLES = {
    when: 'When it runs',
    at: 'Albums at the same time',
    priority: 'Priority',
    sure: 'Written when the analysis is',
    models: 'Mood and style models',
  };

  /** @param {Record<string, unknown>} changes @param {string} done */
  async function save(changes, done) {
    if (busy) return;
    busy = true;
    const result = profile && what === 'sure' ? await changeProfile('/api/sound' + profileQuery(profile.id), changes) : await saveSound(changes);
    busy = false;
    close();
    if (isOk(result.status)) say(done);
    else failed(result, 'The choice wasn’t saved');
  }

  async function download() {
    if (busy) return;
    busy = true;
    const result = await getModels();
    busy = false;
    close();
    if (isOk(result.status)) say(`${startedOf(result.data.job)} · 25.2 MB`);
    else failed(result, 'The download didn’t start');
  }

  async function remove() {
    if (busy) return;
    busy = true;
    const result = await removeModels();
    busy = false;
    close();
    if (isOk(result.status)) say('Models removed · moods and styles are no longer analysed');
    else failed(result, 'The models weren’t removed');
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="so-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="so-title" class="cq-h2">{TITLES[what]}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>

    {#if what === 'when'}
      <div class="cq-stack" role="radiogroup" aria-label="When it runs" style="gap: 10px;">
        {#each WHEN as [id, title, note] (id)}
          {@const on = id === when}
          <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => (when = id)}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
          >
        {/each}
      </div>
      {#if when === 'between'}
        <div class="cq-row" style="gap: 8px; align-items: center;">
          <input class="cq-input" style="width: 6.5em;" aria-label="From" placeholder="01:00" bind:value={from} />
          <span>and</span>
          <input class="cq-input" style="width: 6.5em;" aria-label="Until" placeholder="07:00" bind:value={until} />
        </div>
        {#if !timesOk}<p class="cq-hint" style="margin: 0;">Two different times, as 01:00 or 23:30.</p>{/if}
      {/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !timesOk} onclick={() => save(when === 'between' ? { when, from, until } : { when }, when === 'paused' ? 'Analysis paused · the album in progress finishes first' : when === 'between' ? `The analysis runs between ${from} and ${until}` : 'The analysis runs any time')}>Save</button>
      </div>
    {:else if what === 'at'}
      <p class="cq-sub" style="margin: 0;">
        Each album is analysed on one processor core. This server has {server.real} {server.real === 1 ? 'core' : 'cores'}{server.cores > server.real ? `, each running ${Math.round(server.cores / server.real)} threads` : ''}{server.memory ? `, and ${gb(server.memory)} of memory` : ''}.{server.cores > server.real ? ` More than ${server.real} ${server.real === 1 ? 'album' : 'albums'} at once bring little: two then share a core.` : ''}
      </p>
      <div class="cq-row" style="gap: 8px; align-items: center;">
        <button type="button" class="cq-btn cq-btn--quiet" aria-label="Fewer" disabled={at <= 1} onclick={() => (at = Math.max(1, at - 1))}>−</button>
        <span class="so-n" aria-live="polite">{at}</span>
        <button type="button" class="cq-btn cq-btn--quiet" aria-label="More" disabled={at >= sound.server.cores} onclick={() => (at = Math.min(sound.server.cores, at + 1))}>+</button>
        <span class="cq-hint">up to {sound.server.cores}</span>
      </div>
      <!-- As measured, not each at the most a track can take (rc.30 findings; R30-sound.dc.html). -->
      <div class="so-mem">
        <div><b>{tenth(mem.all)}</b><span>of memory for {at === 1 ? 'one album' : `${at} albums`}</span><small>{tenth(mem.each)} each, as measured{server.memory && mem.all * 1e9 > server.memory ? ' · more than this server has' : ''}</small></div>
        <div><b>{tenth(mem.long)}</b><span>for one track of 40 minutes</span><small>the longest analysed</small></div>
        {#if server.held}<div><b>{tenth(server.held.bytes / 1e9)}</b><span>held now</span><small>by the {server.held.albums === 1 ? 'one' : server.held.albums} at work</small></div>{/if}
      </div>
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={() => save({ at }, `${at} ${at === 1 ? 'album' : 'albums'} at the same time · from the next album`)}>Save</button>
      </div>
    {:else if what === 'priority' || what === 'sure'}
      {@const list = what === 'priority' ? PRIORITY : LEVELS}
      {@const chosen = what === 'priority' ? sound.settings.priority : (profile?.sound_sure ?? sound.settings.sure)}
      <div class="cq-stack" role="radiogroup" aria-label={TITLES[what]} style="gap: 10px;">
        {#each list as [id, title, note] (id)}
          {@const on = id === chosen}
          <button
            type="button"
            role="radio"
            aria-checked={on ? 'true' : 'false'}
            class="cq-choice {on ? 'is-on' : ''}"
            disabled={busy}
            onclick={() => (on ? close() : save({ [what]: id }, what === 'priority' ? `${title} priority · from the next album` : `Written when the analysis is ${title.toLowerCase()} · from the next album`))}
            ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button
          >
        {/each}
      </div>
      {#if what === 'sure'}
        <p class="cq-hint" style="margin: 0;">A tempo or key already in a file is kept.</p>
      {/if}
    {:else}
      <p class="cq-sub" style="margin: 0;">Moods and about 400 styles come from the Music Technology Group’s models. They aren’t part of the curator: you download them once, from essentia.upf.edu.</p>
      <dl class="so-facts">
        <dt>Licence</dt><dd>CC BY-NC-ND 4.0: free for non-commercial use, unchanged</dd>
        <dt>Size</dt><dd>25.2 MB, 22 files</dd>
        <dt>From</dt><dd>essentia.upf.edu, each file checked before it is kept</dd>
      </dl>
      <p class="cq-hint" style="margin: 0;">Tempo and key work without them.</p>
      <div class="cq-row">
        {#if sound.models === 'ready'}
          <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={remove}>Remove them</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || sound.models === 'downloading'} onclick={download}>{sound.models === 'downloading' ? 'Downloading…' : 'Download them, 25.2 MB'}</button>
        {/if}
        <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
      </div>
    {/if}
  </div>
</div>

<style>
  .so-facts { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 14px; margin: 0; font-size: 14px; color: var(--ink-body); }
  .so-facts dt { color: var(--ink-quiet); }
  .so-facts dd { margin: 0; }
  .so-mem { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
  .so-mem div { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--r-md); background: var(--fill); }
  .so-mem b { font: 700 20px var(--font-mono); }
  .so-mem span { font-size: 14px; color: var(--ink-body); }
  .so-mem small { font-size: 13px; color: var(--ink-quiet); }
  /* The number between − and +, centred in a box as tall as they are (rc.6 findings). */
  .so-n { min-width: 4em; height: 44px; display: inline-flex; align-items: center; justify-content: center; border-radius: 12px; border: 1px solid var(--line-strong); font: 600 16px var(--font-mono); color: var(--ink-body); }
</style>
