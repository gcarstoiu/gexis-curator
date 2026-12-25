<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The music files of a folder that can't be read (0105; design/screens/Copying.dc.html): each
     read again as the list opens, with what is wrong with it, and one button that puts them
     together in one folder, to be looked at. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { size } from '../../lib/applying.svelte.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';

  /** n: how many the list of folders counts, read again as that changes. @type {{ library: number, n: number, changed: () => Promise<any> }} */
  let { library, n: counted, changed } = $props();
  /** @typedef {import('../shared/QuarantineSheet.svelte').Unread} Unread */
  let found = $state.raw(/** @type {{ files: Unread[], well: number, to: string, how: 'copy' | 'move', root: string } | null} */ (null));
  let fault = $state('');
  let busy = $state(false);
  let putting = $state(false);
  let cap = $state(100);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');

  async function read() {
    if (busy) return;
    busy = true;
    fault = '';
    const result = await api(`/api/libraries/${library}/unreadable`);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The files couldn’t be read again. Try once more.');
      return;
    }
    found = /** @type {any} */ (result.data);
    if (result.data.well) await changed();
  }
  $effect(() => {
    void counted;
    void library;
    untrack(read);
  });
  const all = $derived(found?.files ?? []);
  // Those that play hold no tags, but they are music: they stay, and quarantine isn't for them.
  const files = $derived(all.filter((f) => !f.plays));
  const playing = $derived(all.filter((f) => f.plays));
  const disk = $derived(files.filter((f) => f.kind === 'disk').length);
</script>

{#if fault}
  <p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>
  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={read}>Try again</button></div>
{:else if !found || busy}
  <p class="cq-hint" role="status" style="margin: 0;">Reading each file again, from beginning to end…</p>
{:else if !all.length}
  <div class="cq-empty" style="margin: 12px auto;">
    <h2 class="cq-h2" style="margin: 0;">Every file can be read</h2>
    <p class="cq-sub" style="margin: 0;">{found.well ? `${found.well === 1 ? 'One file can be read again' : `${n(found.well)} files can be read again`} that couldn’t before. Identify ${found.well === 1 ? 'its folder' : 'their folders'} again to count ${found.well === 1 ? 'it' : 'them'} in.` : 'None is left to look at.'}</p>
  </div>
{:else}
  {#if files.length}<div class="un-all">
    <p>
      <strong>{files.length === 1 ? 'One music file' : `${n(files.length)} music files`} can’t be read.</strong>
      {files.length === 1 ? 'It was' : 'Each was'} read again just now: {disk ? (disk === files.length ? 'the disk failed, which may pass. If it stays so, check the disk.' : `for ${n(disk)} the disk failed, which may pass; what is wrong with the others is in the files themselves.`) : `what is wrong is in the ${files.length === 1 ? 'file itself, and it' : 'files themselves, and they'} can’t be repaired. A new copy from the original source can take ${files.length === 1 ? 'its' : 'their'} place.`}
      {found.well ? ` ${n(found.well)} can be read again.` : ''}
    </p>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={read}>Read {files.length === 1 ? 'it' : 'them'} again</button>
    <button type="button" class="cq-btn cq-btn--primary" onclick={() => (putting = true)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button>
  </div>{/if}
  {#if playing.length}<p class="cq-sub" style="margin: 0;">{playing.length === 1 ? 'One file plays' : `${n(playing.length)} files play`}, but {playing.length === 1 ? 'is' : 'are'} of a sort that holds no tags the curator can write. {playing.length === 1 ? 'It stays' : 'They stay'} where {playing.length === 1 ? 'it is' : 'they are'}, and {playing.length === 1 ? 'is' : 'are'} left out of identifying.</p>{/if}
  <div class="un">
    {#each [...files, ...playing].slice(0, cap) as f (f.folder + '/' + f.name)}
      <div class="un-row"><div>{f.name}<small>{f.folder}</small></div><span class={f.kind === 'disk' ? 'cq-warn' : ''}>{f.why}</span><small>{f.size >= 1024 ? size(f.size) : f.size ? `${f.size} bytes` : ''}</small></div>
    {/each}
  </div>
  {#if all.length > cap}<div class="cq-row"><button type="button" class="cq-btn cq-btn--ghost" onclick={() => (cap += 200)}>Show more · {n(all.length - cap)} not shown yet</button></div>{/if}
{/if}

{#if putting && found}
  <QuarantineSheet library={library} files={files} to={found.to} how={found.how} root={found.root} close={() => (putting = false)} />
{/if}

<style>
  .un-all { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); }
  .un-all p { flex: 1 1 320px; margin: 0; font-size: 15px; color: var(--ink-body); }
  .un-all strong { color: var(--ink); }
  .un { display: flex; flex-direction: column; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); overflow: hidden; }
  .un-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr) auto; gap: 4px 18px; align-items: center; padding: 11px 16px; border-bottom: 1px solid var(--line); font-size: 15px; }
  .un-row:last-child { border-bottom: 0; }
  .un-row > * { min-width: 0; overflow-wrap: anywhere; }
  .un-row small { display: block; font: 13px var(--font-mono); color: var(--ink-quiet); }
  .un-row > span { color: var(--ink-body); }
  @media (max-width: 640px) {
    .un-row { grid-template-columns: minmax(0, 1fr); }
    .un-all .cq-btn { flex: 1 1 100%; }
  }
</style>
