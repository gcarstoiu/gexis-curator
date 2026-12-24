<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Before albums go into the library from the folder its music comes from (decision 0092;
     Find24.dc.html): each one's folder now and after, by the library's names, what goes with
     it, how much there is to copy, and why some stayed the last time. One album, from its row
     in Identify, or every one that is ready. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, sentence } from '../../lib/toast.svelte.js';
  import { shownLibrary } from '../../lib/library.svelte.js';
  import { movePlan, moveAlbums, staysSay } from '../../lib/moving.svelte.js';
  import LeftList from './LeftList.svelte';
  import { albums as inLibrary } from '../../lib/albums.svelte.js';
  import { namedFolder } from '../../lib/actions.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { size } from '../../lib/applying.svelte.js';

  /** folders: these albums; without, every one that is ready.
   *  @type {{ source: { library: number, folder: string, copy_to: string, mode: 'move' | 'copy' }, stayed?: boolean, folders?: string[] | null, close: () => void }} */
  let { source, stayed = false, folders = null, close } = $props();
  const STEP = 100;
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  let plan = $state(/** @type {import('../../lib/moving.svelte.js').Plan | null} */ (null));
  let names = $state(/** @type {Map<string, import('../../lib/albums.svelte.js').Album>} */ (new Map()));
  let cap = $state(8);
  let busy = $state(false);
  let fault = $state('');

  onMount(async () => {
    dialog?.focus();
    const [found, listed] = await Promise.all([movePlan(source.library), api(`/api/libraries/${source.library}/albums`)]);
    if (!found || !isOk(listed.status)) {
      fault = 'What would go couldn’t be read. Close this and try again.';
      return;
    }
    names = new Map(listed.data.albums.map((/** @type {any} */ a) => [a.folder, a]));
    plan = found;
  });

  const copy = $derived(source.mode === 'copy');
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const albums = (/** @type {number} */ x) => `${n(x)} ${x === 1 ? 'album' : 'albums'}`;
  const template = $derived(shownLibrary()?.template);
  const rows = $derived.by(() => {
    if (!plan) return [];
    const why = new Map(plan.stayed.map((s) => [s.folder, s.reason]));
    // Folders of the library's that are there already, as far as its list is here: an album
    // is never put into one, nor two of these into one.
    const home = shownLibrary();
    const taken = new Set(inLibrary.library === home?.id && home?.folder === plan.to ? inLibrary.list.map((a) => a.folder) : []);
    const list = folders ?? (stayed ? plan.stayed.map((s) => s.folder) : plan.ready);
    return list.map((from) => {
      const a = names.get(from);
      const to = a ? namedFolder(a, template) : from;
      const stays = !stayed && taken.has(to);
      taken.add(to);
      return { from, to, same: to === from, stays, why: stayed ? (why.get(from) ?? '') : '' };
    });
  });
  // Whether the library's own list is here, to know which folders are there already.
  const known = $derived(inLibrary.library === shownLibrary()?.id && shownLibrary()?.folder === plan?.to);
  // The music files of these albums that stay, each known from the check (0101).
  const going = $derived(new Set(rows.map((r) => r.from)));
  const behind = $derived((plan?.behind ?? []).filter((l) => going.has(l.folder)));
  let which = $state(false);
  const stays = $derived(rows.filter((r) => r.stays).length);
  const renamed = $derived(rows.filter((r) => !r.same && !r.stays).length);
  const act = $derived(copy ? 'Copy' : 'Move');
  const title = $derived(stayed ? `${albums(rows.length)} stayed in the old folder` : folders?.length === 1 ? `${act} ${names.get(folders[0])?.title || 'this album'}` : `${act} ${albums(rows.length)}`);
  const keep = $derived(rows.length - renamed - stays);
  // Every byte is written again when copying, and between two mounts when moving.
  const written = $derived(!!plan && (copy || !plan.renames));
  const room = $derived(!plan || !written || plan.free === null || folders !== null || plan.free > plan.bytes);

  async function start() {
    if (busy || !plan || !rows.length) return;
    busy = true;
    fault = '';
    const result = await moveAlbums(source.library, folders !== null || stayed ? rows.map((r) => r.from) : undefined);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, `Nothing was ${copy ? 'copied' : 'moved'}. Try again.`);
      return;
    }
    // Worded before the sheet closes: once closed, it no longer has its source.
    const said = startedOf({ name: { act, what: `${albums(result.data.albums)} into the library` } });
    close();
    say(`${said} · progress in Jobs`);
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && !busy && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--wide cq-modal--tall" role="dialog" aria-modal="true" aria-labelledby="ms-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 14px;">
    <h2 id="ms-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">{title}</h2>
    {#if plan}
      {#if stayed}
        <p class="cq-sub" style="margin: 0;">Nothing of {rows.length === 1 ? 'it' : 'them'} was changed. Put right what is in the way, then {source.mode} {rows.length === 1 ? 'it' : 'them'} again.</p>
      {:else}
        <p class="cq-sub" style="margin: 0;">
          From <span class="cq-path">{plan.folder}</span> into <span class="cq-path">{plan.to}</span>, {rows.length === 1 ? 'in a folder' : 'each in a folder'} named by the library’s pattern.
          {rows.length === 1 ? (stays ? 'That folder is there already, so it would stay where it is.' : renamed ? 'It gets a new name.' : 'It keeps its name.') : [renamed ? `${n(renamed)} ${renamed === 1 ? 'gets' : 'get'} a new name` : '', keep ? `${n(keep)} ${keep === 1 ? 'keeps its name' : 'keep theirs'}` : '', stays ? `${n(stays)} ${stays === 1 ? 'stays' : 'stay'}, as ${stays === 1 ? 'its folder is' : 'their folders are'} there already` : ''].filter(Boolean).join(', ') + '.'}
          {plan.waiting && folders === null ? '' : 'No tag is changed.'}
        </p>
      {/if}
      <div class="ms-list">
        <div class="ms-row is-head"><span>Now, in {plan.folder}</span><span>{stayed ? 'Why it stayed' : `After, in ${plan.to}`}</span></div>
        {#each rows.slice(0, cap) as r (r.from)}
          <div class="ms-row"><span class="cq-path">{r.from}</span>{#if stayed}<span class="is-stay">{r.why}</span>{:else}<span class="cq-path {r.same || r.stays ? 'is-same' : ''}">{r.stays ? `stays: ${r.to} is there already` : r.same ? 'same name' : r.to}</span>{/if}</div>
        {/each}
      </div>
      {#if rows.length > cap}
        <p class="cq-hint" style="margin: 0;">The first {n(cap)} of {n(rows.length)}. <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" onclick={() => (cap += STEP)}>Show {n(Math.min(STEP, rows.length - cap))} more</button></p>
      {/if}
      {#if !stayed}
        {#if plan.waiting && folders === null}
          <p class="ms-note">What an action found for {plan.waiting === 1 ? '1 of them' : `${n(plan.waiting)} of them`} waits to be written: it is written as {plan.waiting === 1 ? 'the album goes' : 'they go'}.</p>
        {/if}
        <p class="cq-sub" style="margin: 0;">
          {#if copy}Every file is copied and checked, and the originals are left as they are.{:else if plan.renames}Both folders are on one mount, so each album takes a moment.{:else}The two folders are mounted separately, so each file is copied and checked before the old one goes.{/if}
          {written && folders === null ? ` That is ${size(plan.bytes)}${plan.free !== null ? `, with ${size(plan.free)} free there` : ''}.` : ''}
          Covers, booklets and whatever else an album’s folder holds go with it.
          {#if !known && rows.length > 1}An album whose folder is in <span class="cq-path">{plan.to}</span> already stays where it is.{/if}
        </p>
        {#if behind.length}
          <div class="ms-behind">
            <p><strong>{staysSay(behind.filter((l) => l.why === 'unread').length, behind.filter((l) => l.why === 'extra').length)}</strong> <button type="button" class="cq-btn cq-btn--ghost" style="min-height: 32px;" aria-expanded={which ? 'true' : 'false'} onclick={() => (which = !which)}>{which ? 'Hide' : 'Show which'}</button></p>
            {#if which}<LeftList files={behind} />{/if}
          </div>
        {/if}
        <p class="cq-hint" style="margin: 0;">Each album’s Changes, in Library, can {copy ? 'remove the copy again' : 'move it back'}.</p>
        {#if !room}<p class="cq-fielderr" role="alert" style="margin: 0;">There isn’t room for them all in {plan.to}. Make some first, or {source.mode} a few at a time from Identify.</p>{/if}
      {/if}
    {:else if !fault}
      <p class="cq-hint" role="status" style="margin: 0;">Working out where each album goes…</p>
    {/if}
    {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !plan || !rows.length || !room} onclick={start}>{busy ? 'Starting…' : stayed ? `${act} ${rows.length === 1 ? 'it' : 'them'} again` : `${act} ${albums(rows.length || 1)}`}</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>{stayed ? 'Close' : 'Cancel'}</button>
    </div>
  </div>
</div>

<style>
  .ms-list {
    display: flex;
    flex-direction: column;
    border-radius: 12px;
    border: 1px solid var(--line-strong);
    overflow: hidden;
  }
  .ms-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 14px;
    padding: 9px 14px;
    border-top: 1px solid var(--line);
    font-size: 14px;
  }
  .ms-row:first-child {
    border-top: 0;
  }
  .ms-row span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .ms-row.is-head {
    background: rgba(8, 12, 16, 0.28);
    color: var(--ink-quiet);
    font-size: 13px;
  }
  .ms-row .is-same {
    color: var(--ink-quiet);
    font-family: var(--font-ui);
  }
  .ms-row .is-stay {
    color: var(--ink-body);
  }
  .ms-behind { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; border-radius: 12px; background: rgba(224, 167, 88, 0.1); border: 1px solid rgba(224, 167, 88, 0.4); }
  .ms-behind p { margin: 0; }
  .ms-behind strong { font-weight: 600; }
  .ms-note {
    margin: 0;
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(143, 196, 216, 0.1);
    border: 1px solid rgba(143, 196, 216, 0.4);
  }
  @media (max-width: 640px) {
    .ms-row {
      grid-template-columns: minmax(0, 1fr);
      gap: 4px;
    }
    .ms-row.is-head span:last-child {
      display: none;
    }
    .ms-row:not(.is-head) > span.cq-path:last-child::before {
      content: '→ ';
      color: var(--ink-quiet);
    }
  }
</style>
