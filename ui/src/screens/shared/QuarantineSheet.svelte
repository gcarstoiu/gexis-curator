<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Putting files that can't be read together in one folder (0105; design/screens/Copying.dc.html):
     where, which the user can change, and whether they are moved there or copied; or leaving
     one as it is and no longer listed. From Identify's list, for all of them, and from the
     health report, for one. -->
<script module>
  /** @typedef {{ folder: string, name: string, kind: 'file' | 'disk', plays?: boolean, size: number, why: string }} Unread */
</script>

<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, failed, sentence } from '../../lib/toast.svelte.js';
  import { undoJob } from '../../lib/applying.svelte.js';
  import { pokeJobs } from '../../lib/library.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import Explorer from './Explorer.svelte';

  /** leave: offered for one file, to stop listing it where it is.
   *  @type {{ library: number, files: Unread[], to: string, how: 'copy' | 'move', root: string, leave?: (() => Promise<void>) | null, close: () => void }} */
  let { library, files, to, how, root, leave = null, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());
  let where = $state('');
  const folder = $derived(where || to);
  let choosing = $state(false);
  let busy = $state(false);
  let fault = $state('');
  const one = $derived(files.length === 1);
  const all = $derived(one ? files[0].name : `${files.length.toLocaleString('en-GB')} files`);
  const copy = $derived(how === 'copy');

  async function put() {
    if (busy) return;
    busy = true;
    fault = '';
    const result = await api(`/api/libraries/${library}/quarantine`, { files: files.map(({ folder, name, why }) => ({ folder, name, why })), ...(where ? { to: where } : {}) });
    if (!isOk(result.status)) {
      busy = false;
      fault = sentence(result, 'They weren’t put there. Try again.');
      return;
    }
    const job = result.data.job;
    const said = startedOf(job);
    await pokeJobs();
    close();
    say(`${said} · into ${result.data.to}`, { label: 'Undo', go: () => undoJob(job.id).then((r) => (isOk(r.status) ? say(startedOf(r.data.job)) : failed(r, 'Nothing was undone'))) });
  }
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && !busy && !choosing && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={() => !busy && close()}></button>
<div class="cq-modal cq-modal--wide" role="dialog" aria-modal="true" aria-labelledby="qu-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  {#if choosing}
    <div class="cq-stack" style="gap: 12px;">
      <h2 id="qu-title" class="cq-h2" style="margin: 0;">Where quarantine is</h2>
      <p class="cq-sub" style="margin: 0;">Any folder mounted with write access, outside the libraries.</p>
      <Explorer purpose="quarantine" start={folder.slice(0, folder.lastIndexOf('/'))} pick={(chosen) => ((where = chosen.path), (choosing = false))} cancel={() => (choosing = false)} />
    </div>
  {:else}
    <div class="cq-stack" style="gap: 14px;">
      <h2 id="qu-title" class="cq-h2" style="margin: 0; overflow-wrap: anywhere;">Put {all} in quarantine</h2>
      {#if one}<p class="cq-sub" style="margin: 0;">{files[0].why}</p>{/if}
      <p class="cq-sub" style="margin: 0;">{one ? 'It goes into a folder' : 'They are together in one folder'} outside the library, where you can look at {one ? 'it' : 'them'} and no player finds {one ? 'it' : 'them'}. {one ? 'It is' : 'Each is'} in a folder named as its album’s is now, with a list of what is wrong with each.</p>
      <div class="qu-where"><span class="cq-path">{folder}</span><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (choosing = true)}>Change…</button></div>
      <p class="cq-sub" style="margin: 0;">
        {#if copy}<strong>{one ? 'It is' : 'They are'} copied there.</strong> <span class="cq-path">{root}</span> only gives its albums to the library, and nothing in it is moved or changed. The curator stops listing {one ? 'it' : 'them'}.{:else}<strong>{one ? 'It is' : 'They are'} moved there</strong> out of <span class="cq-path">{root}</span>. Undo, or each album’s Changes, can bring {one ? 'it' : 'them'} back.{/if}
      </p>
      {#if fault}<p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>{/if}
      <div class="cq-row">
        <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={put}>{copy ? 'Copy' : 'Move'} {one ? 'it' : all} there</button>
        {#if leave}<button type="button" class="cq-btn cq-btn--quiet" disabled={busy} onclick={async () => { await leave(); close(); }}>Leave it, and stop flagging it</button>{/if}
        <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
      </div>
    </div>
  {/if}
</div>

<style>
  .qu-where { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; align-items: center; padding: 8px 8px 8px 14px; border-radius: 12px; border: 1px solid var(--line-strong); background: rgba(8, 12, 16, 0.28); }
  .qu-where .cq-path { overflow-wrap: anywhere; }
</style>
