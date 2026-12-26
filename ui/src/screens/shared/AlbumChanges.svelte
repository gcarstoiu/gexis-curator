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
  import { say, failed } from '../../lib/toast.svelte.js';
  import { COLOR, icon } from '../../lib/actions.js';

  /** @type {{ folder: string, title: string, quiet?: boolean }} */
  let { folder, title, quiet = false } = $props();

  const WHAT = /** @type {Record<string, [string, string]>} */ ({
    identify: ['identify', 'Identify · tags from MusicBrainz'],
    sort: ['identify', 'Sort out · loose tracks'],
    rename: ['rename', 'Rename · folder and file names'],
    move: ['move', 'Move · into the library'],
    copy: ['move', 'Copy · into the library'],
    covers: ['covers', 'Covers · front cover'],
    clean: ['clean', 'Clean up · old tags removed'],
    sound: ['sound', 'Sound · tempo, key and moods'],
    lyrics: ['lyrics', 'Lyrics'],
    edit: ['apply', 'Edit · tags by hand'],
    names: ['artists', 'One name · for its artist'],
    together: ['rename', 'Put together · files moved in'],
    aside: ['clean', 'Set aside · a file moved out'],
    changes: ['apply', 'Changes written'],
  });
  /** @typedef {{ job: number, folder: string, what: string, wrote?: string[], when: string, files?: number }} Change */
  /** What a write was, by the action, or by each of several whose finds were written at once. @param {Change} c */
  const labelOf = (c) => {
    const each = (c.wrote ?? []).map((w) => (WHAT[w] ?? WHAT.changes)[1].split(' · ')[0]);
    return each.length > 1 ? `${each.slice(0, -1).join(', ')} and ${each[each.length - 1]}` : (WHAT[c.what] ?? WHAT.changes)[1];
  };
  let changes = $state(/** @type {Change[]} */ ([]));
  let undoing = $state(/** @type {Change | null} */ (null));

  async function load() {
    const asked = folder;
    const library = current();
    if (!library) return;
    const { status, data } = await api(`/api/libraries/${library.id}/album/changes?${new URLSearchParams({ folder: asked })}`);
    if (asked === folder) changes = isOk(status) ? data.changes : [];
  }
  $effect(() => {
    void folder;
    changes = [];
  });
  // Again as something is written: an action's sheet over it, or one for many albums.
  const ended = $derived(lib.jobs.filter((j) => ['finished', 'cancelled', 'failed'].includes(j.state)).length);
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
  async function undoChange() {
    const c = undoing;
    undoing = null;
    if (!c) return;
    const result = await undoJob(c.job, c.folder);
    if (isOk(result.status)) say(`${startedOf(result.data.job, c.what === 'sort' ? c.folder : title)} · progress in Jobs`);
    else failed(result, `${title} wasn’t put back`);
    load();
  }
</script>

{#if changes.length || !quiet}
  <div class="cq-stack" style="gap: 8px;">
    <span class="gx-label">Changes</span>
    {#if changes.length}
      <div class="lb-acts">
        {#each changes as c (`${c.job}:${c.folder}`)}
          {@const w = WHAT[c.what] ?? WHAT.changes}
          <div class="lb-act is-done">
            <span class="lb-actico" style="background: {COLOR[w[0]]}26;">{@html icon(w[0])}</span>
            <div><strong>{labelOf(c)}</strong><span>{whenOf(c.when)}</span></div>
            <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (undoing = c)}>Undo</button>
          </div>
        {/each}
      </div>
      <p class="cq-hint" style="margin: 0;">What was written to this album, newest first, while it can still be undone. Undo asks first.</p>
    {:else}
      <p class="cq-hint" style="margin: 0;">Nothing written to this album can be undone.</p>
    {/if}
  </div>
{/if}

{#if undoing}
  <ConfirmSheet
    title="Undo {labelOf(undoing).split(' · ')[0]} for {title}?"
    lines={undoing.what === 'move'
      ? ['The album goes back to the folder it came from, with the names it had there.', 'What was written to it since then has to be undone first.']
      : undoing.what === 'copy'
        ? ['The copy is removed. The original stays where it is.', 'What was written to the copy since then has to be undone first.']
        : undoing.what === 'sort'
          ? [`All ${undoing.files ?? ''} files sorted out of ${undoing.folder} go back to it, with the tags and names they had: not only those of ${title}.`, 'What was written to any of them since then has to be undone first.']
        : [`Its files get back what they had before ${whenOf(undoing.when).replace(/^Today /, 'today at ').replace(/^Yesterday /, 'yesterday at ')}.`, 'A file changed since then is left as it is, and a message names it.']}
    confirm="Undo"
    go={undoChange}
    close={() => (undoing = null)}
  />
{/if}
