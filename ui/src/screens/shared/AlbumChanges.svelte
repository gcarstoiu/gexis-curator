<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An album's Changes (decision 0081): what was written to it, newest first, while undo
     records are kept, each with Undo, which asks first. On Library's album panel, and on an
     opened row in Identify, where an album written to before it is identified waits. -->
<script>
  import { untrack } from 'svelte';
  import ConfirmSheet from './ConfirmSheet.svelte';
  import { api, isOk } from '../../lib/api.js';
  import { current, lib } from '../../lib/library.svelte.js';
  import { albums } from '../../lib/albums.svelte.js';
  import { match } from '../../lib/matching.svelte.js';
  import { undoJob } from '../../lib/applying.svelte.js';
  import { startedOf } from '../../lib/jobNames.js';
  import { say, failed, takeBack } from '../../lib/toast.svelte.js';
  import { COLOR, icon } from '../../lib/actions.js';
  import { ofRefresh } from '../../lib/runs.svelte.js';

  /** @type {{ folder: string, title: string, quiet?: boolean }} */
  let { folder, title, quiet = false } = $props();

  const WHAT = /** @type {Record<string, [string, string]>} */ ({
    identify: ['identify', 'Identify · tags from MusicBrainz'],
    sort: ['identify', 'From a folder of several albums'],
    rename: ['rename', 'Rename · folder and file names'],
    move: ['move', 'Move · into the library'],
    copy: ['move', 'Copy · into the library'],
    covers: ['covers', 'Covers · front cover'],
    clean: ['clean', 'Clean up · old tags removed'],
    sound: ['sound', 'Sound · tempo, key and moods'],
    lyrics: ['lyrics', 'Lyrics'],
    tags: ['identify', 'Titles, credits and dates · from MusicBrainz'],
    edit: ['apply', 'Edit · tags by hand'],
    names: ['artists', 'One name · for its artist'],
    together: ['rename', 'Put together · files moved in'],
    aside: ['clean', 'Set aside · a file moved out'],
    changes: ['apply', 'Changes written'],
  });
  /** What a refresh wrote (decision 0131), after "Refresh". */
  const AGAIN = /** @type {Record<string, string>} */ ({ covers: 'front cover', lyrics: 'lyrics', tags: 'titles, credits and dates', sound: 'tempo, key, moods and styles' });
  /** copy: how many files an Undo deletes, and what they are copies of; aside: the same, of copies
   *  put in quarantine; tried: when an Undo got only so far, and why.
   *  refresh: written by one.
   *  from: the folder it came from; here: how many files of this album it brought; shared: it took other albums out of that
   *  folder too, and an Undo takes back this one alone.
   *  @typedef {{ job: number, folder: string, what: string, wrote?: string[], when: string, files?: number, refresh?: boolean,
   *    from?: string, here?: number, shared?: boolean, sorted?: boolean,
   *    copy?: { files: number, from: string }, aside?: { files: number, from: string }, tried?: { when: string, why: string } }} Change */
  /** @param {Change} c */
  const again = (c) => ((c.refresh || ofRefresh(lib.jobs.find((j) => j.id === c.job))) && AGAIN[c.what]) || '';
  /** The last part of a folder's path. @param {string} path */
  const folderName = (path) => path.split('/').filter(Boolean).pop() ?? path;
  /** What brought files into this album from a folder: Copied from, Moved from, Sorted out of. @param {Change} c */
  const fromOf = (c) => (!c.from || again(c) || c.aside ? '' : c.copy ? 'Copied from' : c.what === 'move' ? 'Moved from' : c.what === 'sort' ? 'Sorted out of' : '');
  /** What a write was, by the action, or by each of several whose finds were written at once. @param {Change} c */
  const labelOf = (c) => {
    if (again(c)) return `Refresh · ${again(c)}`;
    if (fromOf(c)) return `${fromOf(c)} ${folderName(c.from ?? '')}`;
    if (c.copy) return `Copy · from ${c.copy.from}`;
    if (c.aside) return `Set aside · ${c.aside.files === 1 ? 'a file' : files(c.aside.files)} copied out`;
    const each = (c.wrote ?? []).map((w) => (WHAT[w] ?? WHAT.changes)[1].split(' · ')[0]);
    return each.length > 1 ? `${each.slice(0, -1).join(', ')} and ${each[each.length - 1]}` : (WHAT[c.what] ?? WHAT.changes)[1];
  };
  let changes = $state(/** @type {Change[]} */ ([]));
  /** Where several jobs brought files into this album, each says how many. */
  const several = $derived(changes.filter((c) => c.here && fromOf(c)).length > 1);
  // No answer isn't none: 'reading' until the first comes, 'failed' where it didn't.
  let phase = $state(/** @type {'reading' | 'read' | 'failed'} */ ('reading'));
  let undoing = $state(/** @type {Change | null} */ (null));
  /** The Undo job each entry's press made, by entry: the entry's Undo is off until that job has ended. */
  let pressed = $state(/** @type {Record<string, number>} */ ({}));
  const keyOf = (/** @type {Change} */ c) => `undo:${c.job}:${c.folder}`;
  const working = (/** @type {Change} */ c) => {
    const job = lib.jobs.find((j) => j.id === pressed[keyOf(c)]);
    return !!job && ['queued', 'running', 'paused'].includes(job.state);
  };

  async function load() {
    const asked = folder;
    const library = current();
    if (!library) return;
    const { status, data } = await api(`/api/libraries/${library.id}/album/changes?${new URLSearchParams({ folder: asked })}`);
    if (asked !== folder) return;
    if (isOk(status)) [changes, phase] = [data.changes, 'read'];
    else if (phase !== 'read') phase = 'failed'; // what was read before still holds
  }
  function readAgain() {
    phase = 'reading';
    load();
  }
  $effect(() => {
    void folder;
    [changes, phase] = [[], 'reading'];
  });
  // Again as something is written: an action's sheet over it, or one for many albums.
  const ended = $derived(lib.facts.ended.finished + lib.facts.ended.cancelled);
  $effect(() => {
    void folder;
    void ended;
    void albums.list;
    void match.mark;
    untrack(() => load());
  });
  /** @param {string} iso */
  const whenOf = (iso) => {
    const d = new Date(iso);
    const today = new Date();
    const time = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    if (d.toDateString() === today.toDateString()) return `Today ${time}`;
    const y = new Date(today);
    y.setDate(today.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return `Yesterday ${time}`;
    return d.toLocaleDateString([], { day: 'numeric', month: 'short' });
  };
  /** A day and a time, inside a sentence. @param {string} iso */
  const dayOf = (iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }).replace(' at ', ', ');
  const files = (/** @type {number} */ n) => `${n.toLocaleString('en-GB')} ${n === 1 ? 'file' : 'files'}`;
  /** What an Undo does, said before it starts. @param {Change} c */
  const asks = (c) => {
    if (c.copy && c.shared) {
      return [
        `${files(c.copy.files)} of ${title} are deleted from the library. The originals stay in ${c.copy.from}.`,
        `${title} is in Identify again after it. Other albums copied from that folder stay.`,
        'What was written to the copy since then has to be undone first.',
      ];
    }
    if (c.copy) {
      return [
        `The copy is deleted from the library: ${files(c.copy.files)}. The original stays in ${c.copy.from}.`,
        'What was written to the copy since then has to be undone first.',
      ];
    }
    if (c.aside) return [`${c.aside.files === 1 ? 'The copy' : 'The copies'} in quarantine ${c.aside.files === 1 ? 'is' : 'are'} deleted: ${files(c.aside.files)}. ${c.aside.files === 1 ? 'The original stays' : 'The originals stay'} in ${c.aside.from}.`];
    if (c.shared && (c.what === 'move' || c.what === 'sort')) {
      return [
        `${files(c.here ?? 0)} of ${title} go back to ${c.from}, with the tags and names they had.`,
        `${title} is in Identify again after it. Other albums taken from that folder stay.`,
        'What was written to this album since then has to be undone first.',
      ];
    }
    if (c.what === 'move') return [`${title} leaves the library and goes back to ${c.from ? folderName(c.from) : 'the folder it came from'}, with the names it had there.`, 'What was written to it since then has to be undone first.'];
    if (c.what === 'sort') return [`The files taken out of ${c.folder} go back to it, with the tags and names they had.`, 'What was written to any of them since then has to be undone first.'];
    return [`Its files get back what they had before ${whenOf(c.when).replace(/^Today /, 'today at ').replace(/^Yesterday /, 'yesterday at ')}.`, 'A file changed since then is left as it is, and a message names it.'];
  };
  /** The question's heading. @param {Change} c */
  const undoTitle = (c) => {
    if (again(c)) return `Undo the refreshed ${again(c)} for ${title}?`;
    if (c.shared && c.copy) return `Remove the copy of ${title}?`;
    if (c.shared && c.what === 'move') return `Undo the move of ${title}?`;
    if (c.shared && c.what === 'sort') return `Put ${title} back in ${folderName(c.from ?? c.folder)}?`;
    return `Undo ${labelOf(c).split(' · ')[0]} for ${title}?`;
  };
  async function undoChange() {
    const c = undoing;
    undoing = null;
    if (!c) return;
    // Why it wasn't put back the last time is out of date once it is asked for again.
    const key = `undo:${c.job}:${c.folder}`;
    takeBack(key);
    const library = current();
    const result = await undoJob(c.job, c.folder, (c.shared || c.sorted) && library ? { library: library.id, folder } : undefined);
    if (isOk(result.status)) {
      if (typeof result.data?.job?.id === 'number') pressed[key] = result.data.job.id;
      say(`${startedOf(result.data.job, c.what === 'sort' && !c.shared ? c.folder : title)} · progress in Jobs`);
    }
    else failed(result, `${title} wasn’t put back`, key);
    load();
  }
</script>

{#if changes.length || !quiet || phase === 'failed'}
  <div class="cq-stack" style="gap: 8px;">
    <span class="gx-label">Changes</span>
    {#if changes.length}
      <div class="lb-acts">
        {#each changes as c (`${c.job}:${c.folder}`)}
          {@const ico = again(c) ? 'refresh' : (WHAT[c.what] ?? WHAT.changes)[0]}
          <div class="lb-act is-done">
            <span class="lb-actico" style="background: {COLOR[ico]}26;">{@html icon(ico)}</span>
            <div><strong style="overflow-wrap: anywhere;" title={fromOf(c) ? c.from : undefined}>{labelOf(c)}{#if several && c.here && fromOf(c)} · {files(c.here)}{/if}</strong><span>{whenOf(c.when)}</span></div>
            <button type="button" class="cq-btn cq-btn--quiet" disabled={working(c)} onclick={() => (undoing = c)}>{working(c) ? 'Undoing…' : 'Undo'}</button>
            {#if c.tried}<p class="ac-tried">Put back only in part on {dayOf(c.tried.when)}: {c.tried.why}. Undo tries the rest again.</p>{/if}
          </div>
        {/each}
      </div>
      <p class="cq-hint" style="margin: 0;">What was written to this album, newest first, while it can still be undone. Undo asks first.</p>
    {:else if phase === 'reading'}
      <p class="cq-hint" role="status" style="margin: 0;">Reading what was written…</p>
    {:else if phase === 'failed'}
      <p class="cq-hint" role="alert" style="margin: 0;">What was written to this album couldn’t be read.</p>
      <div class="cq-row"><button type="button" class="cq-btn cq-btn--quiet" onclick={readAgain}>Try again</button></div>
    {:else}
      <p class="cq-hint" style="margin: 0;">Nothing written to this album can be undone.</p>
    {/if}
  </div>
{/if}

{#if undoing}
  <ConfirmSheet
    title={undoTitle(undoing)}
    lines={asks(undoing)}
    confirm={undoing.copy || undoing.aside?.files === 1 ? 'Delete the copy' : undoing.aside ? 'Delete the copies' : 'Undo'}
    go={undoChange}
    close={() => (undoing = null)}
  />
{/if}

<style>
  .ac-tried { grid-column: 1 / -1; margin: 0; font-size: 13px; color: var(--accent-warn); overflow-wrap: anywhere; }
</style>
