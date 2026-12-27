<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The music files of a folder that don't play (0105, 0113; R30-dontplay.dc.html on the canvas):
     those that can't be read, looked at again as the list opens, and those that stop early or
     are damaged, each with what is wrong with it; and one button that puts them together in one
     folder, to be looked at. -->
<script>
  import { untrack } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { andList } from '../../lib/players.svelte.js';
  import { sentence } from '../../lib/toast.svelte.js';
  import MatchSheet from '../shared/MatchSheet.svelte';
  import QuarantineSheet from '../shared/QuarantineSheet.svelte';
  import SilentRows from '../shared/SilentRows.svelte';

  /** n: how many the list of folders counts, read again as that changes. @type {{ library: number, n: number, changed: () => Promise<any> }} */
  let { library, n: counted, changed } = $props();
  /** @typedef {import('../shared/SilentRows.svelte').Silent} Silent */
  let found = $state.raw(/** @type {{ files: Silent[], well: number, mended: string[], before: number, to: string, how: 'copy' | 'move', root: string } | null} */ (null));
  let fault = $state('');
  let busy = $state(false);
  let putting = $state(false);
  let trying = $state(false);
  /** How many Try again came to, and how many there was no time for; until it is pressed again. */
  let tried = $state(/** @type {{ again: number, before: number } | null} */ (null));
  /** Those that play again, and their folders, until the list is left: it is read again by
   *  itself as they leave it. @type {{ files: number, folders: string[] }} */
  let mended = $state({ files: 0, folders: [] });
  let identifying = $state(false);
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');

  // Asked for while it is being read: once more after.
  let missed = false;

  /** again: each played whole once more, not only those that can't be read. What is listed stays
   *  as it is while the list is read once more by itself: it was taken away and drawn anew every
   *  few seconds while folders were identified (rc.32 findings). */
  async function read(again = false) {
    if (busy) {
      missed = true;
      return;
    }
    const asked = library;
    busy = true;
    trying = again;
    fault = '';
    const result = await api(`/api/libraries/${asked}/unreadable${again ? '?again=1' : ''}`);
    const more = missed || asked !== library;
    busy = trying = missed = false;
    if (asked !== library) return read();
    if (!isOk(result.status)) fault = sentence(result, 'The files couldn’t be looked at. Try once more.');
    else {
      found = /** @type {any} */ (result.data);
      if (again) tried = { again: result.data.files.length + result.data.well - result.data.before, before: result.data.before };
      if (result.data.well) {
        mended = { files: mended.files + result.data.well, folders: [...new Set([...mended.folders, ...result.data.mended])] };
        await changed();
      }
    }
    if (more) await read();
  }
  let of = untrack(() => library);
  // Another library, or another number of files: by their values, as the page works out its
  // counts anew each time any of them may have changed.
  const mark = $derived(`${library} ${counted}`);
  $effect(() => {
    void mark;
    untrack(() => {
      if (of !== library) [of, tried, mended, found] = [library, null, { files: 0, folders: [] }, null];
      read();
    });
  });
  const FEW = 4;
  /** @param {string[]} folders */
  const listed = (folders) => (folders.length > FEW ? `${folders.slice(0, FEW - 1).join(', ')} and ${n(folders.length - FEW + 1)} more` : andList(folders));
  const all = $derived(found?.files ?? []);
  // Those that play hold no tags, but they are music: they stay, and quarantine isn't for them.
  const files = $derived(all.filter((f) => !f.plays));
  const playing = $derived(all.filter((f) => f.plays));
  const disk = $derived(files.filter((f) => f.kind === 'disk').length);
</script>

{#if mended.files}
  <div class="un-all" role="status">
    <p>{#if mended.folders.length}<strong>{mended.files === 1 ? 'One file plays again:' : `${n(mended.files)} files play again:`}</strong> {listed(mended.folders)}. Identify {mended.folders.length === 1 ? 'it' : 'them'} again to count {mended.files === 1 ? 'it' : 'them'} in.{:else}<strong>{mended.files === 1 ? 'One file plays after all,' : `${n(mended.files)} files play after all,`}</strong> and {mended.files === 1 ? 'is' : 'are'} no longer listed.{/if}</p>
    {#if mended.folders.length}<button type="button" class="cq-btn cq-btn--primary" onclick={() => (identifying = true)}>Identify {mended.folders.length === 1 ? 'it' : 'them'} again</button>{/if}
  </div>
{/if}
{#if fault}
  <p class="cq-fielderr" role="alert" style="margin: 0;">{fault}</p>
  <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={() => read()}>Try again</button></div>
{/if}
{#if fault && !found}
  <!-- Nothing to show but what went wrong. -->
{:else if !found || trying}
  <p class="cq-hint" role="status" style="margin: 0;">{trying ? 'Playing each file again, from beginning to end…' : 'Looking at each file…'}</p>
{:else if !all.length}
  <div class="cq-empty" style="margin: 12px auto;">
    <h2 class="cq-h2" style="margin: 0;">Every file plays</h2>
    <p class="cq-sub" style="margin: 0;">None is left to look at.</p>
  </div>
{:else}
  {#if files.length}<div class="un-all">
    <p>
      <strong>{files.length === 1 ? 'One music file doesn’t play as it should.' : `${n(files.length)} music files don’t play as they should.`}</strong>
      {tried?.before ? `Played ${n(tried.again)} again; the other ${n(tried.before)} ${tried.before === 1 ? 'is' : 'are'} as before. Try again for the rest.` : disk ? (disk === files.length ? 'The disk failed, which may pass. If it stays so, check the disk.' : `For ${n(disk)} the disk failed, which may pass; what is wrong with the others is in the files themselves.`) : `What is wrong is in the ${files.length === 1 ? 'file itself' : 'files themselves'}, and can’t be repaired. A new copy from the original source can take ${files.length === 1 ? 'its' : 'their'} place. ${files.some((f) => !f.unread) ? 'Until then, those that can be read are identified with their albums.' : ''}`}
    </p>
    <button type="button" class="cq-btn cq-btn--ghost" onclick={() => read(true)}>Try {files.length === 1 ? 'it' : 'them'} again</button>
    <button type="button" class="cq-btn cq-btn--primary" onclick={() => (putting = true)}>Put {files.length === 1 ? 'it' : 'them'} in quarantine…</button>
  </div>{/if}
  {#if playing.length}<p class="cq-sub" style="margin: 0;">{playing.length === 1 ? 'One file plays' : `${n(playing.length)} files play`}, but {playing.length === 1 ? 'is' : 'are'} of a sort that holds no tags the curator can write. {playing.length === 1 ? 'It stays' : 'They stay'} where {playing.length === 1 ? 'it is' : 'they are'}, and {playing.length === 1 ? 'is' : 'are'} left out of identifying.</p>{/if}
  <SilentRows files={[...files, ...playing]} />
{/if}

{#if identifying}
  <MatchSheet {library} folders={mended.folders} started={() => (mended = { files: 0, folders: [] })} close={() => (identifying = false)} />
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
