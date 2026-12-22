<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A recipe, opened from the Actions page (design/screens/Proto.dc.html; decision 0071, take
     3): its steps, each ticked, which can be left out, then what starting it does. Each step
     is an action the curator already has: matching, new names, a check, old tags cleared, the
     sound, lyrics, artist pictures. Nothing is written until the preview is applied. -->
<script>
  import { onMount } from 'svelte';
  import { api, isOk } from '../../lib/api.js';
  import { say, fail, why } from '../../lib/toast.svelte.js';
  import { current, pokeJobs, checkLibrary } from '../../lib/library.svelte.js';
  import { matchReasons } from '../../lib/matching.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { COLOR, PATHS, RECIPES, STEP_NOTE, TOOLS } from './actions.js';

  /** @type {{ recipe: string, folders: { all: string[], fresh: string[], bare: string[] },
   *   plan: { checked: boolean, albums: number, reasons: Record<string, number> } | null, close: () => void }} */
  let { recipe, folders, plan, close } = $props();
  // svelte-ignore state_referenced_locally
  const r = RECIPES.find(([id]) => id === recipe) ?? RECIPES[0];
  let on = $state(/** @type {Record<string, boolean>} */ (Object.fromEntries(r[3].map((id) => [id, true]))));
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  /** @param {number} n @param {string} one */
  const count = (n, one) => `${n} ${n === 1 ? one : one + 's'}`;
  const name = (/** @type {string} */ id) => (TOOLS.find(([t]) => t === id) ?? [id, id])[1];
  // Which albums each step takes, said before it starts (decision 0035).
  // Tidy new music takes what Identify would (its sheet's plan): nothing to start before a
  // check, or once every album is matched.
  const idle = $derived(recipe === 'new' && !(plan?.checked && plan.albums));
  const lead = $derived(
    recipe === 'new'
      ? !plan
        ? 'Working out which albums are new…'
        : !plan.checked
          ? 'Check the library first: Identify takes the albums a check finds, and this library hasn’t been checked yet.'
          : !plan.albums
            ? 'Every album the check found is matched already. New or changed albums are taken next time.'
            : `For ${count(plan.albums, 'album')}: ${matchReasons(plan.reasons)}. Untick a step to leave it out.`
      : recipe === 'pretty'
        ? `Covers for the ${count(folders.bare.length, 'album')} without one, and pictures for the artists. Untick a step to leave it out.`
        : `For all ${count(folders.all.length, 'album')}. Untick a step to leave it out.`,
  );
  const steps = $derived(r[3].filter((id) => on[id]));

  async function start() {
    if (busy || idle || !steps.length) return;
    busy = true;
    let started = 0;
    const library = current()?.id;
    /** @type {{ title: string, result: { status: number, data: Record<string, any> } }[]} */
    const refused = [];
    /** @param {string} title @param {string} path @param {Record<string, any>} body */
    const post = async (title, path, body) => {
      const result = await api(`/api/libraries/${library}/${path}`, body);
      if (!isOk(result.status)) refused.push({ title, result });
      else started += 1;
    };
    if (recipe === 'new' && (on.identify || on.covers)) {
      // Matching proposes the release, the cover and the names together; left out, they aren't.
      await post('identify', 'match', { covers: !!on.covers, names: !!on.rename });
    } else if (on.rename) {
      const which = recipe === 'new' ? folders.fresh : folders.all;
      if (which.length) await post('rename', 'edit', { folders: which, album: {}, rename: true });
    }
    if (recipe === 'pretty') {
      if (on.covers && folders.bare.length) await post('covers', 'match', { folders: folders.bare });
      if (on.artists) await post('artist pictures', 'artists/look-up', { folders: folders.all });
    }
    if (on.sound) await post('sound', 'sound', { folders: folders.all });
    if (on.lyrics) await post('lyrics', 'lyrics', { folders: folders.all });
    if (on.check) {
      if (await checkLibrary()) started += 1;
      else refused.push({ title: 'check', result: { status: 409, data: { message: 'a check of this library is already under way.' } } });
    }
    if (on.clean) {
      // The old tags a player uses stay, but for those it shows over the curator's (0065).
      const read = await api(`/api/libraries/${library}/old-tags`, { folders: folders.all });
      if (!isOk(read.status)) refused.push({ title: 'clean up', result: read });
      else {
        const tags = /** @type {{ name: string, read_by?: string[], over?: boolean }[]} */ (read.data.tags ?? []);
        const keep = [...(read.data.keep ?? []), ...tags.filter((t) => t.read_by?.length && !t.over).map((t) => t.name)];
        const clean = tags.map((t) => t.name).filter((n) => !keep.includes(n));
        if (clean.length) await post('clean up', 'edit', { folders: folders.all, album: {}, clean, keep });
      }
    }
    busy = false;
    await pokeJobs();
    close();
    if (!refused.length && !started) {
      say('Nothing to start: no album needs these steps now');
      return;
    }
    if (!refused.length) {
      say(`Started: ${r[1].toLowerCase()} · progress in Jobs`);
      go('jobs');
      return;
    }
    const lines = refused.map((x) => ({ head: `Didn’t start: ${x.title}.`, text: why(x.result).text }));
    fail(lines, refused.map((x) => why(x.result).ref).find(Boolean) ?? null);
  }

  /** @param {string} id */
  const icon = (id) => `<svg viewBox="0 0 24 24" fill="none" stroke="${COLOR[id]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${PATHS[id]}</svg>`;
</script>

<svelte:window onkeydown={(event) => event.key === 'Escape' && close()} />

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="rc-title" tabindex="-1" style="outline: none;" bind:this={dialog}>
  <div class="cq-stack" style="gap: 16px;">
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 style="min-width: 0;" id="rc-title" class="cq-h2">{r[1]}</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={close}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">{lead}</p>
    <div class="cq-stack" role="group" aria-label="Steps" style="gap: 10px;">
      {#each r[3] as id (id)}
        <button type="button" role="checkbox" aria-checked={on[id] ? 'true' : 'false'} class="cq-choice rc-step {on[id] ? 'is-on' : ''}" disabled={busy} onclick={() => (on[id] = !on[id])}>
          <span class="cq-check__box" aria-hidden="true"></span>
          <span class="rc-ico" style="background: {COLOR[id]}26;">{@html icon(id)}</span>
          <span style="display: flex; flex-direction: column; gap: 2px; min-width: 0;"><strong>{name(id)}</strong><span class="cq-hint">{STEP_NOTE[id]}</span></span>
        </button>
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">Everything found waits in the preview; albums it isn’t sure of wait in Review.</p>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || idle || !steps.length} onclick={start}>{steps.length ? `Start · ${count(steps.length, 'step')}` : 'Choose a step'}</button>
    </div>
  </div>
</div>

<style>
  .rc-step {
    align-items: center;
  }
  .rc-ico {
    flex: none;
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: 10px;
  }
  .rc-ico :global(svg) {
    width: 18px;
    height: 18px;
  }
</style>
