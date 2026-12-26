<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The music files of a folder that don't play (0105, 0113; R30-dontplay.dc.html on the canvas):
     those that can't be read, looked at again as the list opens, and those that stop early or
     are damaged, each with what is wrong with it; and one button that puts them together in one
     folder, to be looked at. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';
  import SilentRows from '../shared/SilentRows.svelte';

  /** n: how many the list of folders counts, read again as that changes. @type {{ library: number, n: number, changed: () => Promise<any> }} */
  let { library, n: counted, changed } = $props();
  /** @typedef {import('../shared/SilentRows.svelte').Silent} Silent */
  let found = $state.raw(/** @type {{ files: Silent[], well: number, to: string, how: 'copy' | 'move', root: string } | null} */ (null));
  let fault = $state('');
  let busy = $state(false);
  let putting = $state(false);
  let trying = $state(false);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');

  /** again: each played whole once more, not only those that can't be read. */
  async function read(again = false) {
    if (busy) return;
    busy = true;
    trying = again;
    fault = '';
    const result = await api(`/api/libraries/${library}/unreadable${again ? '?again=1' : ''}`);
    busy = false;
    if (!isOk(result.status)) {
      fault = sentence(result, 'The files couldn’t be looked at. Try once more.');
      return;
    }
    found = /** @type {any} */ (result.data);
    if (result.data.well) await changed();
  }
  $effect(() => {
    void counted;
    void library;
    untrack(() => read());
  });
  const all = $derived(found?.files ?? []);
  // Those that play hold no tags, but they are music: they stay, and quarantine isn't for them.
  const files = $derived(all.filter((f) => !f.plays));
  const playing = $derived(all.filter((f) => f.plays));
  const disk = $derived(files.filter((f) => f.kind === 'disk').length);
</script>

{#if fault}
  <p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>
  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => read()}>Try again</button></div>
{:else if !found || busy}
  <p class="cq-hint" role="status" style="margin: 0;">{trying ? 'Playing each file again, from beginning to end…' : 'Looking at each file…'}</p>
{:else if !all.length}
  <div class="cq-empty" style="margin: 12px auto;">
    <h2 class="cq-h2" style="margin: 0;">Every file plays</h2>
    <p class="cq-sub" style="margin: 0;">{found.well ? `${found.well === 1 ? 'One file plays' : `${n(found.well)} files play`} that didn’t before. Identify ${found.well === 1 ? 'its folder' : 'their folders'} again to count ${found.well === 1 ? 'it' : 'them'} in.` : 'None is left to look at.'}</p>
  </div>
{:else}
  {#if files.length}<div class="un-all">
    <p>
      <strong>{files.length === 1 ? 'One music file doesn’t play as it should.' : `${n(files.length)} music files don’t play as they should.`}</strong>
      {disk ? (disk === files.length ? 'The disk failed, which may pass. If it stays so, check the disk.' : `For ${n(disk)} the disk failed, which may pass; what is wrong with the others is in the files themselves.`) : `What is wrong is in the ${files.length === 1 ? 'file itself' : 'files themselves'}, and can’t be repaired. A new copy from the original source can take ${files.length === 1 ? 'its' : 'their'} place. ${files.some((f) => !f.unread) ? 'Until then, those that can be read are identified with their albums.' : ''}`}
      {found.well ? ` ${n(found.well)} ${found.well === 1 ? 'plays' : 'play'} again.` : ''}
    </p>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={() => read(true)}>Try {files.length === 1 ? 'it' : 'them'} again</button>
    <button type="button" class="cq-btn cq-btn--primary" onclick={() => (putting = true)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button>
  </div>{/if}
  {#if playing.length}<p class="cq-sub" style="margin: 0;">{playing.length === 1 ? 'One file plays' : `${n(playing.length)} files play`}, but {playing.length === 1 ? 'is' : 'are'} of a sort that holds no tags the curator can write. {playing.length === 1 ? 'It stays' : 'They stay'} where {playing.length === 1 ? 'it is' : 'they are'}, and {playing.length === 1 ? 'is' : 'are'} left out of identifying.</p>{/if}
  <SilentRows files={[...files, ...playing]} />
{/if}

{#if putting && found}
  <QuarantineSheet library={library} files={files} to={found.to} how={found.how} root={found.root} close={() => (putting = false)} />
{/if}

<style>
  .un-all { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; padding: 14px 16px; border-radius: var(--r-lg); border: 1px solid rgba(224, 167, 88, 0.45); background: rgba(224, 167, 88, 0.08); }
  .un-all p { flex: 1 1 320px; margin: 0; font-size: 15px; color: var(--ink-body); }
  .un-all strong { color: var(--ink); }
  @media (max-width: 640px) {
    .un-all .cq-btn { flex: 1 1 100%; }
  }
</style>
