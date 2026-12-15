<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Start.dc.html: first start and log in. -->
<script>
  import { STEPS, FOLDERS, MODES, PLAYERS, KEYS } from './start/mock.js';

  /** @type {{ mode?: 'first' | 'login', done?: (fromFirst: boolean) => void }} */
  let { mode = 'first', done } = $props();

  let step = $state(0);
  let folder = $state(0);
  let modeId = $state('inplace');
  let dest = $state(2);
  let players = $state(['Lyrion']);
  let key = $state('connect');

  const cur = $derived(STEPS[step][0]);
  const isCopy = $derived(modeId === 'copy');
  const destI = $derived(dest !== folder ? dest : FOLDERS.findIndex((f, i) => i !== folder));
  const dests = $derived(FOLDERS.map(([path, note], i) => ({ i, path, note })).filter((d) => d.i !== folder));
  const sumFolder = $derived(FOLDERS[folder][0] + (isCopy ? ' → ' + FOLDERS[destI][0] : ''));
  const sumMode = $derived(isCopy ? 'Build a clean copy' : 'Clean in place');
  const sumPlayer = $derived(PLAYERS.filter((p) => players.includes(p)).join(', '));
  const sumKey = $derived(key === 'skip' ? 'Off until a key is added' : key === 'paste' ? 'Your pasted key' : 'Connected through acoustid.org');

  /** @param {string} label */
  function flip(label) {
    const on = players.includes(label);
    players = on ? (players.length > 1 ? players.filter((x) => x !== label) : players) : [...players, label];
  }

  function next() {
    if (step === 3) {
      done?.(true);
      step = 0;
    } else {
      step = step + 1;
    }
  }
</script>

<div class="cq-centre">
  {#if mode === 'login'}
    <div class="cq-panel" style="width: min(440px, 100%);">
      <div class="cq-brand">gexis <span>curator</span></div>
      <h1 class="cq-h1">Log in</h1>
      <div class="cq-field" data-unwired="ph-foundations">
        <label class="cq-label" for="li-pw">Password</label>
        <input id="li-pw" class="cq-input" type="password" autocomplete="current-password" />
      </div>
      <button type="button" class="cq-btn cq-btn--primary" data-unwired="ph-foundations" onclick={() => done?.(false)}>Log in</button>
      <p class="cq-hint">Forgotten it? Remove /config/password on the server and open this page again to set a new one.</p>
    </div>
  {:else}
    <div class="cq-panel">
      <div class="cq-row" style="justify-content: space-between;">
        <div class="cq-brand">gexis <span>curator</span></div>
        <span class="cq-mono cq-quiet" style="font-size: 14px;">Step {step + 1} of 4</span>
      </div>
      <div class="cq-steps" aria-label="Steps">
        {#each STEPS as [, label], i (label)}
          <span class="cq-step {i === step ? 'is-on' : i < step ? 'is-done' : ''}">{label}</span>
        {/each}
      </div>

      {#if cur === 'pw'}
        <div class="cq-stack" style="gap: 14px;" data-unwired="ph-foundations">
          <h1 class="cq-h1">Set a password</h1>
          <p class="cq-sub" style="margin: 0;">Anyone who can open this page can change your library, so it asks for this every time.</p>
          <div class="cq-field"><label class="cq-label" for="fs-pw">Password</label><input id="fs-pw" class="cq-input" type="password" autocomplete="new-password" /></div>
          <div class="cq-field"><label class="cq-label" for="fs-pw2">The same again</label><input id="fs-pw2" class="cq-input" type="password" autocomplete="new-password" /></div>
          <p class="cq-hint">Forgotten later? Remove /config/password on the server to set a new one.</p>
        </div>
      {/if}

      {#if cur === 'lib'}
        <div class="cq-stack" style="gap: 14px;">
          <h1 class="cq-h1">Add your first library</h1>
          <span class="cq-label">Folder</span>
          <div class="cq-stack" style="gap: 14px;" data-unwired="ph-health-report">
            {#each FOLDERS as [path, note], i (path)}
              <button type="button" class="cq-choice {folder === i ? 'is-on' : ''}" onclick={() => (folder = i)}><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><span class="cq-path cq-after">{path}</span><span class="cq-hint">{note}</span></span></button>
            {/each}
          </div>
          <span class="cq-label">What it does with the files</span>
          <div class="cq-stack" style="gap: 14px;" data-unwired="ph-apply-undo">
            {#each MODES as [id, title, note] (id)}
              <button type="button" class="cq-choice {modeId === id ? 'is-on' : ''}" onclick={() => (modeId = id)}><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint">{note}</span></span></button>
            {/each}
          </div>
          {#if isCopy}
            <div class="cq-stack" style="gap: 14px;" data-unwired="ph-apply-undo">
              <span class="cq-label">Copies go to</span>
              {#each dests as d (d.i)}
                <button type="button" class="cq-choice {destI === d.i ? 'is-on' : ''}" onclick={() => (dest = d.i)}><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><span class="cq-path cq-after">{d.path}</span><span class="cq-hint">{d.note}</span></span></button>
              {/each}
              <p class="cq-hint">Only folders mounted into the container with write access are listed, never the library’s own folder. To use another, add it in the container template.</p>
              <div class="cq-flow">
                <div class="cq-flow__end"><span class="gx-label">Originals</span><span class="cq-path cq-after">{FOLDERS[folder][0]}</span><span class="cq-hint">Never written to.</span></div>
                <span class="cq-flow__arrow" aria-hidden="true">→</span>
                <div class="cq-flow__end cq-flow__end--to"><span class="gx-label">Tidied copy</span><span class="cq-path cq-after">{FOLDERS[destI][0]}</span><span class="cq-hint">Every album copied here, then tagged and named.</span></div>
              </div>
            </div>
          {/if}
          <span class="cq-label">The players that read it</span>
          <div class="cq-checks" role="group" aria-label="Players that read it" data-unwired="ph-player-profiles">
            {#each PLAYERS as label (label)}
              {@const on = players.includes(label)}
              <button type="button" role="checkbox" aria-checked={on ? 'true' : 'false'} class="cq-checkrow cq-checkrow--plain {on ? 'is-on' : ''}" onclick={() => flip(label)}><span class="cq-check__box" aria-hidden="true"></span>{label}</button>
            {/each}
          </div>
          <p class="cq-hint">Tags are written so every ticked player reads them. Gexis Player reads its library through Lyrion.</p>
        </div>
      {/if}

      {#if cur === 'key'}
        <div class="cq-stack" style="gap: 14px;" data-unwired="ph-foundations">
          <h1 class="cq-h1">Identify songs by their sound</h1>
          <p class="cq-sub" style="margin: 0;">AcoustID recognises files whose tags are wrong or missing. From 1 January 2027 it needs your own key.</p>
          {#each KEYS as [id, title, note, noteCls] (id)}
            <button type="button" class="cq-choice {key === id ? 'is-on' : ''}" onclick={() => (key = id)}><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 2px;"><strong>{title}</strong><span class="cq-hint {noteCls}">{note}</span></span></button>
          {/each}
          {#if key === 'paste'}
            <div class="cq-field"><label class="cq-label" for="fs-key">AcoustID user key</label><input id="fs-key" class="cq-input" type="text" placeholder="from acoustid.org, after signing in" /></div>
          {/if}
        </div>
      {/if}

      {#if cur === 'check'}
        <div class="cq-stack" style="gap: 14px;">
          <h1 class="cq-h1">A first look, changing nothing</h1>
          <p class="cq-sub" style="margin: 0;">It reads every file and reports what it finds: missing tags, missing covers, albums split across folders. Nothing is written until you have seen a preview.</p>
          <div class="cq-list" data-unwired="ph-health-report">
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Library</span><span class="cq-path cq-after">{sumFolder}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Mode</span><span class="cq-li__title">{sumMode}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Players</span><span class="cq-li__title">{sumPlayer}</span></div></div>
            <div class="cq-li"><div class="cq-li__main"><span class="cq-li__meta">Fingerprints</span><span class="cq-li__title">{sumKey}</span></div></div>
          </div>
        </div>
      {/if}

      <div class="cq-actions" style="justify-content: space-between;">
        {#if step > 0}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => (step = Math.max(0, step - 1))}>Back</button>{/if}
        <span></span>
        <button type="button" class="cq-btn cq-btn--primary" onclick={next}>{step === 3 ? 'Start the first check' : 'Continue'}</button>
      </div>
    </div>
  {/if}
</div>
