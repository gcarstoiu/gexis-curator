<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- First start (decision 0123; canvas page "First setup", option A): a password, then all that
     loading and identifying the first library goes by, a step at a time. What was chosen is kept
     in the service, so a refresh or the way back from acoustid.org carries on at its step; the
     browser's Back goes to the step before. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../lib/api.js';
  import { STEPS, first, keepFirst, loadFirst } from '../lib/first.svelte.js';
  import { keys } from '../lib/keys.svelte.js';
  import { addFault } from '../lib/library.svelte.js';
  import { profiles, loadProfiles } from '../lib/profiles.svelte.js';
  import { session, unanswered } from '../lib/session.svelte.js';
  import { failed } from '../lib/toast.svelte.js';
  import ListWait from './shared/ListWait.svelte';
  import LibraryForm from './shared/LibraryForm.svelte';
  import Held from './shared/Held.svelte';
  import PasswordStep from './start/PasswordStep.svelte';
  import ProfileStep from './start/ProfileStep.svelte';
  import IdentifyStep from './start/IdentifyStep.svelte';
  import SourcesStep from './start/SourcesStep.svelte';
  import LoadStep from './start/LoadStep.svelte';
  import ThresholdSheet from './settings/ThresholdSheet.svelte';
  import NamesSheet from './settings/NamesSheet.svelte';
  import SameFolderSheet from './settings/SameFolderSheet.svelte';
  import Id3Sheet from './settings/Id3Sheet.svelte';
  import ServiceKeySheet from './settings/ServiceKeySheet.svelte';
  import SourcesSheet from './settings/SourcesSheet.svelte';

  /** @typedef {import('../lib/first.svelte.js').Step} Step */
  /** @type {{ done: (added: { load: 'identify' | 'load', name: string, identifies: boolean }) => Promise<void> }} */
  let { done } = $props();

  // '' while what was chosen before is read.
  let step = $state(/** @type {'' | 'password' | Step} */ (untrack(() => (session.state === 'in' ? '' : 'password'))));
  const at = $derived(Math.max(STEPS.findIndex(([id]) => id === step), 0));
  let chosen = $state.raw(first.chosen);
  // As the service has it.
  let kept = '';
  const profile = $derived(profiles.list.find((p) => p.id === first.profile) ?? null);
  let busy = $state(false);
  let libraryReady = $state(false);
  let browsing = $state(/** @type {'' | 'library' | 'copies'} */ (''));
  let fault = $state('');
  /** @type {{ leave: () => Promise<boolean> } | undefined} */
  let asked = $state();
  /** @type {'' | 'threshold' | 'names' | 'same' | 'id3' | `source:${string}`} */
  let sheet = $state('');
  let service = $state(/** @type {'' | import('../lib/keys.svelte.js').Keyed} */ (''));

  async function carryOn() {
    step = '';
    first.read = false;
    await Promise.all([loadFirst(), loadProfiles()]);
    if (!first.read || !profiles.loaded) return;
    chosen = first.chosen;
    kept = JSON.stringify(chosen);
    step = profile ? first.step : 'library';
    history.replaceState({ first: step }, '');
  }
  onMount(() => {
    if (session.state === 'in') carryOn();
  });

  /** @param {Step} next */
  function show(next) {
    step = next;
    fault = '';
    keepFirst({ step: next });
    window.scrollTo(0, 0);
  }
  /** Another step, which the browser's Back returns from. @param {Step} next */
  function to(next) {
    history.pushState({ first: next, from: step }, '');
    show(next);
  }
  function went() {
    const there = history.state?.first;
    if (there && step && step !== 'password' && there !== step) show(there);
  }
  function back() {
    const before = /** @type {Step} */ (STEPS[at - 1][0]);
    if (history.state?.from === before) history.back();
    else to(before);
  }

  // The library's folder and what happens to its files, kept as they are chosen.
  $effect(() => {
    const now = JSON.stringify(chosen);
    if (step !== 'library' || now === kept) return;
    kept = now;
    untrack(() => keepFirst(chosen));
  });

  async function next() {
    if (busy) return;
    busy = true;
    if (step === 'password') {
      if (await asked?.leave()) await carryOn();
    } else if (step === 'library') {
      const result = await keepFirst(chosen);
      if (isOk(result.status)) {
        await loadProfiles();
        if (profile) to('profile');
      } else failed(result, 'The library’s folder wasn’t kept');
    } else if (step === 'identify') {
      if (await asked?.leave()) to('sources');
    } else to(/** @type {Step} */ (STEPS[at + 1][0]));
    busy = false;
  }

  /** Add the library and load it, and identify its folders after, as New library does. @param {'identify' | 'load'} load */
  async function finish(load) {
    if (busy || !profile) return;
    busy = true;
    fault = '';
    const { folder, mode, copy_to } = chosen;
    const result = await api('/api/libraries', { folder, mode, copy_to, profile: profile.id, load });
    const { status, data } = result;
    if (isOk(status)) await done({ load, name: data.library.name, identifies: data.identifies });
    // Only a refusal is about the folder chosen.
    else fault = status === 0 || status >= 500 ? unanswered(result) : `${addFault(data)} Change the library above.`;
    busy = false;
  }
</script>

<svelte:window onpopstate={went} />

<div class="cq-centre fs">
  <div class="cq-panel">
    <div class="cq-row" style="justify-content: space-between;">
      <div class="cq-brand">gexis <span>curator</span></div>
      <span class="cq-mono cq-quiet fs-no">Step {at + 1} of {STEPS.length}</span>
      <span class="cq-mono cq-quiet fs-now">{at + 1} of {STEPS.length} · {STEPS[at][1]}</span>
    </div>
    <div class="cq-steps" aria-label="Steps">
      {#each STEPS as [id, label], i (id)}
        {#if i < at && i > 0}
          <button type="button" class="cq-step is-done" disabled={busy} onclick={() => to(/** @type {Step} */ (id))}><b aria-hidden="true">✓</b>{label}</button>
        {:else}
          <span class="cq-step {i === at ? 'is-on' : i < at ? 'is-done' : ''}" aria-current={i === at ? 'step' : undefined}>{#if i < at}<b aria-hidden="true">✓</b>{/if}{label}</span>
        {/if}
      {/each}
    </div>
    <div class="fs-bars" aria-hidden="true">
      {#each STEPS as [id], i (id)}<i class={i === at ? 'is-on' : i < at ? 'is-done' : ''}></i>{/each}
    </div>

    <div class="cq-stack" style="gap: 14px;">
      {#if step === ''}
        <ListWait line what="choices made so far" failed={first.failed || profiles.failed} again={carryOn} />
      {:else if step === 'password'}
        <PasswordStep bind:this={asked} enter={next} />
      {:else if step === 'library'}
        {#if !browsing}<h1 class="cq-h1">Add your first library</h1>{/if}
        <LibraryForm bind:value={chosen} bind:ready={libraryReady} bind:browsing />
      {:else if profile && step === 'profile'}
        <ProfileStep {profile} open={(which) => (sheet = which)} />
      {:else if step === 'identify'}
        <IdentifyStep bind:this={asked} />
      {:else if profile && step === 'sources'}
        <SourcesStep {profile} key={(which) => (service = which)} change={(topic) => (sheet = `source:${topic}`)} />
      {:else if profile && step === 'load'}
        <LoadStep {profile} {chosen} {busy} {fault} {to} {back} add={finish} />
      {/if}
    </div>

    {#if step && step !== 'load' && !(step === 'library' && browsing)}
      <div class="fs-foot">
        {#if at > 1}<button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={back}>Back</button>{/if}
        {#if step === 'identify' && keys.read && !keys.acoustid.set}
          <button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={next}>Continue without AcoustID</button>
        {:else}
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || (step === 'library' && !libraryReady)} onclick={next}>Continue</button>
        {/if}
      </div>
    {/if}
  </div>
</div>

{#if profile}
  {#if sheet === 'threshold'}
    <ThresholdSheet {profile} close={() => (sheet = '')} />
  {:else if sheet === 'names'}
    <NamesSheet {profile} close={() => (sheet = '')} />
  {:else if sheet === 'same'}
    <SameFolderSheet {profile} close={() => (sheet = '')} />
  {:else if sheet === 'id3'}
    <Id3Sheet {profile} close={() => (sheet = '')} />
  {:else if sheet.startsWith('source:')}
    <SourcesSheet
      profile={profile.id}
      topic={sheet.slice(7)}
      sources={profile.sources[sheet.slice(7)]}
      keys={keys.read ? { fanart: keys.fanart.set, theaudiodb: keys.theaudiodb.set } : {}}
      changed={() => loadProfiles()}
      close={() => (sheet = '')}
    />
  {/if}
{/if}
<Held of={service || null}>
  {#snippet children(of)}
    <ServiceKeySheet service={of} shown={keys[of]} changed={(which, now) => (keys[which] = now)} close={() => (service = '')} />
  {/snippet}
</Held>

<style>
  .fs-no, .fs-now { font-size: 14px; }
  .fs-now, .fs-bars { display: none; }
  .fs .cq-step { background: transparent; font-size: 14px; }
  .fs .cq-step b { color: var(--accent-lms); font-size: 13px; }
  .fs .cq-step.is-done { gap: 7px; border-style: solid; border-color: rgba(126, 214, 188, 0.35); }
  .fs button.cq-step { cursor: pointer; }
  .fs-foot { display: flex; align-items: center; gap: 10px; }
  .fs-foot .cq-btn:last-child { margin-left: auto; }
  .fs :global(.fs-lab) { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; }
  .fs :global(.fs-row) { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px; width: 100%; box-sizing: border-box; padding: 13px 16px; border: 0; border-bottom: 1px solid var(--line); background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .fs :global(.fs-row:last-child) { border-bottom: 0; }
  .fs :global(.fs-row > span) { flex: 1 1 210px; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .fs :global(.fs-row strong) { font-size: 16px; font-weight: 600; }
  .fs :global(.fs-row small) { font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .fs :global(.fs-row b) { font: 500 14px var(--font-mono); color: var(--ink-muted); }
  .fs :global(.fs-row > i) { flex: none; width: 6px; height: 6px; border-left: 2px solid rgba(233, 238, 242, 0.5); border-bottom: 2px solid rgba(233, 238, 242, 0.5); transform: rotate(225deg); }
  @media (hover: hover) {
    .fs :global(.fs-row:hover), .fs button.cq-step:hover { background: var(--fill-raised); }
  }
  /* On a phone a step has the whole screen. */
  @media (max-width: 640px) {
    .fs { padding: 0; align-items: stretch; }
    .fs .cq-panel { width: 100%; box-sizing: border-box; border-radius: 0; box-shadow: none; }
    .fs .cq-steps, .fs-no { display: none; }
    .fs-now { display: block; }
    .fs-bars { display: flex; gap: 6px; }
    .fs-bars i { flex: 1; height: 5px; border-radius: 99px; background: var(--fill-raised); }
    .fs-bars i.is-done { background: rgba(126, 214, 188, 0.45); }
    .fs-bars i.is-on { background: var(--accent-lms); }
    .fs-foot .cq-btn:last-child { flex: 1; }
    .fs :global(.fs-row) { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; }
    .fs :global(.fs-row > span), .fs :global(.fs-row b) { grid-column: 1; }
    .fs :global(.fs-row > i) { grid-column: 2; grid-row: 1 / span 2; }
  }
</style>
