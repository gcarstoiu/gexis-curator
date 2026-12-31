<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A mixed folder in Identify's list (decision 0130): one row, which says what is left in it and
     opens its own screen (MixedScreen.svelte). -->
<script>
  import { count, holdOf, holds, remaining, starting, toGo } from '../../lib/mixed.svelte.js';
  import { lib } from '../../lib/library.svelte.js';

  /** done: what its songs are once they went, copied or moved.
   *  @type {{ row: import('../../lib/folders.svelte.js').FolderRow, name: string, done: string, changed: string, identify: () => void, open: () => void }} */
  let { row, name, done, changed, identify, open } = $props();

  const l = $derived(remaining(row.proposal ?? 0, row.loose));
  const left = $derived(toGo(l));
  const going = $derived(starting(row.proposal ?? 0, row.loose));
  // What holds what is on its way: a paused job, the music folder, a service that doesn't answer.
  const held = $derived((row.loose?.going ?? []).map((g) => holdOf(lib.jobs.find((j) => j.id === g.job))).find(Boolean) ?? '');
  const faults = $derived([...(l.piles ?? []), ...(l.loose ? [l.loose] : [])].filter((p) => p.fault).length);
  const says = $derived([row.folder, count(row.files, 'file'), l.went ? `${l.went.toLocaleString('en-GB')} ${done}` : '', going ? `${going.toLocaleString('en-GB')} starting` : '', l.on ? `${l.on.toLocaleString('en-GB')} on their way` : ''].filter(Boolean).join(' · '));
</script>

<div class="id-row mr" id="mixed-{row.proposal}">
  <span class="mr-ico" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" /><circle cx="9" cy="13.4" r="1.4" /><circle cx="15" cy="13.4" r="1.4" /></svg></span>
  <div class="mr-name"><strong>{name}</strong><span class="cq-path">{says}</span></div>
  <div class="mr-holds">
    <span class="mr-st">{left ? `Mixed folder · ${count(left, 'file')} to go` : going || l.on ? 'On their way' : 'Nothing left to do'}</span>
    <span>{changed || holds(l)}</span>
    {#if held}<span class="mr-fault">{held}</span>{/if}
    {#if faults}<span class="mr-fault">{faults === 1 ? 'One of them wasn’t' : `${faults} of them weren’t`} {done}: open it to see why.</span>{/if}
    {#if row.error}<span class="mr-fault">Not {done}: {row.error}</span>{/if}
  </div>
  <div class="mr-act">
    {#if changed}<button type="button" class="cq-btn cq-btn--quiet" onclick={identify}>Identify again</button>{/if}
    <button type="button" class="cq-btn {left ? 'cq-btn--primary' : 'cq-btn--ghost'}" aria-label="Open {name}" onclick={open}>Open</button>
  </div>
</div>

<style>
  .mr { display: grid; grid-template-columns: 34px minmax(0, 1fr) minmax(0, 1.1fr) auto; gap: 6px 14px; align-items: center; padding: 12px 16px; border-top: 1px solid var(--line); }
  .mr-ico { width: 34px; height: 34px; border-radius: 50%; background: rgba(169, 212, 232, 0.16); display: grid; place-items: center; }
  .mr-ico svg { width: 20px; height: 20px; fill: none; stroke: #a9d4e8; stroke-width: 1.8; stroke-linejoin: round; }
  .mr-name, .mr-holds { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .mr-name strong { font-size: 17px; overflow-wrap: anywhere; }
  .mr-name .cq-path { font-size: 13px; overflow-wrap: anywhere; }
  .mr-holds { font-size: 15px; color: var(--ink-body); }
  .mr-st { font-weight: 700; font-size: 14px; color: #a9d4e8; }
  .mr-fault { font-size: 14px; color: var(--accent-warn); }
  .mr-act { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
  @media (max-width: 640px) {
    .mr { grid-template-columns: 34px minmax(0, 1fr); padding: 14px 12px; }
    .mr-holds, .mr-act { grid-column: 2; }
    .mr-act { justify-content: flex-start; margin-top: 4px; }
  }
</style>
