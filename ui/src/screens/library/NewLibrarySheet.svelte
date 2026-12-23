<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- New library (decision 0070; canvas page "Library profiles", option A): a sheet in three
     steps, a profile, the folder, the name. Its folders are chosen by browsing, as before
     (decision 0040); with a profile that builds a clean copy, step 2 also asks where the copies
     go (Claude's call, drawn there). Its last step (rc.21 findings; Find21.dc.html): Load and
     identify, Load only, or Close, which adds nothing. It closes as soon as the library is
     added (rc.23 findings; Find23.dc.html): loading carries on in the service, and
     identifying after it, with the browser closed. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say } from '../../lib/toast.svelte.js';
  import { lib, loadLibraries, showLibrary, pokeJobs, addFault, current } from '../../lib/library.svelte.js';
  import { profiles, loadProfiles } from '../../lib/profiles.svelte.js';
  import { players, loadPlayers, andList } from '../../lib/players.svelte.js';
  import { TEMPLATE, example } from '../../lib/names.js';
  import Explorer from '../shared/Explorer.svelte';
  import ProfileNameSheet from '../settings/ProfileNameSheet.svelte';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let step = $state(1);
  // The profile starts as the shown library's.
  let chosen = $state(/** @type {number | null} */ (untrack(() => current()?.profile?.id ?? null)));
  let folder = $state(/** @type {{ path: string, writable: boolean } | null} */ (null));
  let dest = $state('');
  /** @type {'' | 'library' | 'copies'} */
  let browsing = $state('');
  let name = $state('');
  let named = $state(false);
  let making = $state(false);
  let busy = $state(false);
  let fault = $state('');

  onMount(() => {
    dialog?.focus();
    loadProfiles().then(() => {
      if (chosen === null) chosen = profiles.list[0]?.id ?? null;
    });
    if (!players.loaded) loadPlayers();
  });

  const profile = $derived(profiles.list.find((p) => p.id === chosen) ?? null);
  const copies = $derived(profile?.mode === 'copy');
  const readOnly = $derived(!!folder && !folder.writable && !copies);
  const home = $derived(dest ? (lib.libraries.find((l) => dest === l.folder || dest.startsWith(l.folder + '/')) ?? null) : null);
  const placed = $derived(!!folder && !readOnly && (!copies || !!dest));
  /** @param {import('../../lib/profiles.svelte.js').Profile} p */
  const playersOf = (p) => andList(players.offered.filter((o) => p.players.includes(o.id)).map((o) => o.name));
  /** @param {import('../../lib/profiles.svelte.js').Profile} p */
  const summary = (p) => [p.mode === 'copy' ? 'A clean copy' : 'Cleaned in place', playersOf(p), 'ID3v' + (p.id3 ?? '2.4')].join(' · ');

  /** @param {{ path: string, writable?: boolean }} picked */
  function pickFolder(picked) {
    folder = { path: picked.path, writable: picked.writable ?? true };
    // Copies can't go into the library's own folder.
    if (dest && (dest === picked.path || dest.startsWith(picked.path + '/'))) dest = '';
    if (!named) {
      const base = picked.path.split('/').filter(Boolean).pop() ?? picked.path;
      name = base.charAt(0).toUpperCase() + base.slice(1);
    }
    browsing = '';
    fault = '';
  }

  /** Add the library and load it, and identify its folders after. @param {'load' | 'identify'} load */
  async function add(load) {
    if (busy || !profile || !folder || !placed) return;
    busy = true;
    const body = { folder: folder.path, profile: profile.id, name: name.trim(), load, ...(copies ? { copy_to: dest } : {}) };
    const written = profile.sure === 'apply' ? 'Sure releases are written once it has.' : 'Nothing is written until you use a release.';
    const { status, data } = await api('/api/libraries', body);
    if (!isOk(status)) {
      busy = false;
      fault = addFault(data);
      return;
    }
    // Read before the sheet goes, and its words with it.
    const said = `${data.library.name} added · loading it`;
    const text = load === 'load' ? `${said}. Nothing is looked up or changed.` : data.identifies ? `${said}, then identifying its folders. ${written}` : `${said}. Its folders can’t be identified yet: MusicBrainz is switched off in Plugins.`;
    close();
    say(text);
    await Promise.all([loadLibraries(), pokeJobs()]);
    showLibrary(data.library.id);
    loadProfiles();
  }

  /** @type {[number, string][]} */
  const STEPS = [
    [1, 'Profile'],
    [2, 'Folder'],
    [3, 'Name'],
  ];
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && !making && (browsing ? (browsing = '') : close())} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall nl-sheet" role="dialog" aria-modal="true" aria-labelledby="nl-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if browsing === 'library'}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="nl-title" class="cq-h2" style="margin: 0;">The library’s folder</h2>
      <p class="cq-sub" style="margin: 0;">Open folders until you’re in the one that holds this library’s music, then use it. A folder inside another library can’t be one.</p>
      <Explorer purpose="library" pick={pickFolder} cancel={() => (browsing = '')} />
    </div>
  {:else if browsing === 'copies'}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="nl-title" class="cq-h2" style="margin: 0;">Where copies go</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside the library’s own.</p>
      <Explorer purpose="copies" exclude={folder?.path ?? ''} pick={(picked) => ((dest = picked.path), (browsing = ''), (fault = ''))} cancel={() => (browsing = '')} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 16px;">
      <h2 id="nl-title" class="cq-h2">New library</h2>
      <div class="nl-steps">
        {#each STEPS as [n, label] (n)}
          <button type="button" class="nl-step {step === n ? 'is-on' : step > n ? 'is-done' : ''}" aria-current={step === n ? 'step' : undefined} disabled={n > step} onclick={() => (step = n)}
            >{n} · {label}</button
          >
        {/each}
      </div>

      {#if step === 1}
        <p class="cq-sub" style="margin: 0;">
          Start from a profile. It says how the files are written and what is looked up for them; everything it sets can be changed later, in Settings → Profiles, for every library that uses it.
        </p>
        <div class="cq-stack" role="radiogroup" aria-label="Profile" style="gap: 10px;">
          {#each profiles.list as p (p.id)}
            {@const on = p.id === chosen}
            <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" onclick={() => (chosen = p.id)}
              ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"
                ><strong>{p.name}</strong><span class="cq-hint">{summary(p)}</span><span class="cq-hint"
                  >{p.libraries.length ? 'Used by ' + andList(p.libraries.map((l) => l.name)) : 'Used by no library yet'}</span
                ></span
              ></button
            >
          {/each}
          {#if profile}
            <button type="button" class="cq-choice nl-new" onclick={() => (making = true)}
              ><span style="display: flex; flex-direction: column; gap: 2px;"
                ><strong>A new profile</strong><span class="cq-hint">A copy of {profile.name} under a name of its own; its settings are changed in Settings → Profiles.</span></span
              ></button
            >
          {/if}
        </div>
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--primary" disabled={!profile} onclick={() => (step = 2)}>Next: the folder</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Cancel</button>
        </div>
      {:else if step === 2}
        <span class="cq-label">Folder</span>
        <div class="pk-field {folder ? '' : 'is-empty'}">
          <span class="cq-stack" style="gap: 2px; min-width: 0;"
            ><span class="cq-path" style="overflow-wrap: anywhere;">{folder?.path ?? 'No folder chosen yet'}</span><span class="cq-hint"
              >{folder ? (folder.writable ? 'Mounted with write access' : 'Mounted read-only') : 'Browse the folders mounted into the container'}</span
            ></span
          >
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (browsing = 'library')}>{folder ? 'Change' : 'Browse'}</button>
        </div>
        {#if readOnly}<p class="cq-fielderr" role="alert">This folder is mounted read-only, so it can only take a profile that builds a clean copy.</p>{/if}
        {#if copies}
          <span class="cq-label">Copies go to</span>
          <div class="pk-field {dest ? '' : 'is-empty'}">
            <span class="cq-stack" style="gap: 2px; min-width: 0;"
              ><span class="cq-path" style="overflow-wrap: anywhere;">{dest || 'No folder chosen yet'}</span><span class="cq-hint"
                >{dest
                  ? home
                    ? `Into the ${home.name} library: written the way it is`
                    : 'Mounted with write access'
                  : `${profile?.name} builds a copy: the originals stay as they are, the tidied copy goes here.`}</span
              ></span
            >
            <button type="button" class="cq-btn cq-btn--ghost" disabled={!folder} onclick={() => (browsing = 'copies')}>{dest ? 'Change' : 'Browse'}</button>
          </div>
        {/if}
        <div class="cq-row">
          <button type="button" class="cq-btn cq-btn--primary" disabled={!placed} onclick={() => (step = 3)}>Next: its name</button>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (step = 1)}>Back</button>
        </div>
      {:else if profile && folder}
        <div class="cq-field">
          <label class="cq-label" for="nl-name">Name</label>
          <input id="nl-name" class="cq-input" style="font-family: var(--font-ui); font-size: 16px;" maxlength="60" bind:value={name} oninput={() => ((named = true), (fault = ''))} />
        </div>
        <div class="nl-sum">
          <span class="gx-label">What it will do</span>
          <dl>
            <dt>Folder</dt>
            <dd class="cq-path">{folder.path}</dd>
            <dt>Profile</dt>
            <dd>{profile.name}</dd>
            <dt>Files</dt>
            <dd>{copies ? `Copied into ${dest}, then tidied there` : 'Tidied where they are'}</dd>
            <dt>Players</dt>
            <dd>{home ? `As ${home.name}, where its copies land` : playersOf(profile)}</dd>
            <dt>Names</dt>
            <dd class="cq-path">{example(profile.template || TEMPLATE)}</dd>
          </dl>
        </div>
        {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
        <div class="nl-acts">
          <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !name.trim()} onclick={() => add('identify')}>Load and identify</button>
          <span>Reads every file, then looks up on MusicBrainz each folder whose files don’t name a release yet. {profile.sure === 'apply' ? `Releases sure enough are written when it ends, as ${profile.name} says.` : 'A release is written only when you use it.'}</span>
          <button type="button" class="cq-btn cq-btn--quiet" disabled={busy || !name.trim()} onclick={() => add('load')}>Load only</button>
          <span>Reads every file. Nothing is looked up or changed. Albums whose files already name their release show in Library; the rest wait in Identify.</span>
          <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
          <span>Closes this window. No library is added.</span>
        </div>
      {/if}
    </div>
  {/if}
</div>

{#if making && profile}
  <ProfileNameSheet profile={profile} making={true} done={(id) => id !== null && (chosen = id)} close={() => (making = false)} />
{/if}

<style>
  .nl-steps {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .nl-step {
    display: inline-flex;
    align-items: center;
    min-height: 34px;
    padding: 0 12px;
    border-radius: var(--r-pill);
    border: 1px solid var(--line-strong);
    background: transparent;
    color: var(--ink-quiet);
    font: inherit;
    font-size: 14px;
    cursor: pointer;
  }
  .nl-step:disabled {
    cursor: default;
  }
  .nl-step.is-on {
    border-color: var(--accent-lms);
    color: var(--ink);
  }
  .nl-step.is-done {
    color: var(--ink-muted);
    border-style: dashed;
  }
  .nl-new {
    border-style: dashed;
    background: transparent;
  }
  .nl-acts {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 10px 14px;
    align-items: center;
  }
  .nl-acts span {
    font-size: 14px;
    color: var(--ink-quiet);
  }
  .nl-sum {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px;
    border-radius: var(--r-lg);
    border: 1px solid rgba(126, 214, 188, 0.45);
    background: rgba(8, 12, 16, 0.3);
    min-width: 0;
  }
  .nl-sum dl {
    margin: 0;
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    gap: 6px 14px;
    font-size: 14px;
  }
  .nl-sum dt {
    color: var(--ink-quiet);
  }
  .nl-sum dd {
    margin: 0;
    color: var(--ink-body);
    overflow-wrap: anywhere;
  }
  @media (max-width: 640px) {
    .nl-sheet {
      top: auto;
      bottom: 0;
      left: 0;
      transform: none;
      width: 100%;
      max-height: 92dvh;
      border-radius: var(--r-card) var(--r-card) 0 0;
      padding: 20px 16px;
    }
    .nl-sheet .cq-row .cq-btn {
      flex: 1 1 100%;
    }
    .nl-acts {
      grid-template-columns: minmax(0, 1fr);
      gap: 6px;
    }
    .nl-acts span {
      margin-bottom: 8px;
    }
  }
</style>
