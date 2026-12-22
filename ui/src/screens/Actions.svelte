<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Actions, as the whole-app prototype draws it (design/screens/Proto.dc.html; decision
     0071, take 3): "What would you like to do?", recipes first, then every action on its own,
     each with its icon and what it would take now. A recipe opens on its steps; an action
     opens the sheet that says what it does before it starts. -->
<script>
  import { onMount, untrack } from 'svelte';
  import CheckSheet from './shared/CheckSheet.svelte';
  import MatchSheet from './shared/MatchSheet.svelte';
  import LookUpSheet from './shared/LookUpSheet.svelte';
  import RecipeSheet from './actions/RecipeSheet.svelte';
  import { api, isOk } from '../lib/api.js';
  import { say } from '../lib/toast.svelte.js';
  import { match } from '../lib/matching.svelte.js';
  import { current, latestCheck, checkLibrary, when } from '../lib/library.svelte.js';
  import { albums, loadAlbums } from '../lib/albums.svelte.js';
  import { artists, loadArtists } from '../lib/artists.svelte.js';
  import { COLOR, PATHS, RECIPES, TOOLS } from './actions/actions.js';

  const library = $derived(current());
  onMount(() => {
    loadAlbums();
    loadArtists();
  });
  $effect(() => {
    void library?.id;
    untrack(() => (loadAlbums(), loadArtists()));
  });
  const check = $derived(latestCheck());
  // What Identify takes now, as its sheet and Home count it: albums not matched before,
  // changed since, or left by a busy service.
  let plan = $state(/** @type {{ checked: boolean, albums: number, reasons: Record<string, number> } | null} */ (null));
  $effect(() => {
    const id = library?.id;
    void check?.finished;
    void match.proposals;
    if (!id) return;
    untrack(async () => {
      const { status, data } = await api(`/api/libraries/${id}/match/plan`);
      if (isOk(status) && current()?.id === id) plan = /** @type {any} */ (data);
    });
  });

  /** @param {number} n @param {string} one @param {string} [many] */
  const count = (n, one, many) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : (many ?? one + 's')}`;
  const all = $derived(albums.list.map((a) => a.folder));
  // Not matched yet (what Rename takes in Tidy new music without Identify), without a front
  // cover, not analysed, lyrics not looked for.
  const fresh = $derived(albums.list.filter((a) => !a.state).map((a) => a.folder));
  const bare = $derived(albums.list.filter((a) => !a.cover_file && !a.embedded).map((a) => a.folder));
  const unheard = $derived(albums.list.filter((a) => !a.analysed).length);
  const unworded = $derived(albums.list.filter((a) => !a.looked).length);
  const faceless = $derived(artists.list.filter((a) => a.folder && !a.has.includes('picture')).length);
  const checked = $derived(check?.finished ?? null);

  // What each action would take now.
  const says = $derived(
    /** @type {Record<string, string>} */ ({
      check: checked ? `Checked ${when(checked)}` : 'Not checked yet',
      identify: !plan ? '' : !plan.checked ? 'Check the library first' : plan.albums ? `${count(plan.albums, 'album')} to identify` : 'None to identify',
      rename: 'By this library’s names',
      covers: bare.length ? `${count(bare.length, 'album')} without a cover` : 'Every album has one',
      clean: 'Tags other programs left',
      sound: unheard ? `${count(unheard, 'album')} not analysed` : 'Every album analysed',
      lyrics: unworded ? `${count(unworded, 'album')} not looked up` : 'Every album looked up',
      artists: faceless ? `${count(faceless, 'artist')} without a picture` : 'Every artist has one',
    }),
  );
  const recipeSays = $derived(
    /** @type {Record<string, string>} */ ({
      new: !plan ? '' : plan.checked ? count(plan.albums, 'album') : 'Check the library first',
      rename: count(all.length, 'album'),
      pretty: `${count(bare.length, 'album')} · ${count(faceless, 'artist')}`,
      extras: count(all.length, 'album'),
      deep: count(all.length, 'album'),
    }),
  );

  let sheet = $state('');
  // The look-ups an action opens, with the albums it is for.
  const KINDS = /** @type {Record<string, string>} */ ({ rename: 'names', clean: 'clean', sound: 'sound', lyrics: 'lyrics', artists: 'artists' });
  /** @param {string} id */
  const icon = (id) => `<svg viewBox="0 0 24 24" fill="none" stroke="${COLOR[id]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${PATHS[id]}</svg>`;
  async function checkNow() {
    if (await checkLibrary()) say('Checking the library · it reads every file and changes nothing');
  }
</script>

<div class="cq-page ac-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <h1 class="cq-h1" style="margin: 0;">What would you like to do?</h1>
      <p class="cq-sub" style="margin: 4px 0 0;">Pick a recipe, or one action on its own. Everything found waits in the preview until you apply it.</p>
    </div>
  </div>

  {#if !checked}
    <div class="ac-new">
      <span class="ac-ico is-sm" style="background: {COLOR.check}26;">{@html icon('check')}</span>
      <span><strong>New here?</strong> Start with Check: it reads your files, changes nothing, and tells you which recipe your library needs.</span>
    </div>
  {/if}

  <span class="gx-label">Recipes</span>
  <div class="ac-recipes">
    {#each RECIPES as [id, title, what, ids] (id)}
      <button type="button" class="ac-recipe" onclick={() => (sheet = `recipe:${id}`)}>
        <span class="ac-icons">
          {#each ids as i (i)}<span class="ac-ico is-sm" style="background: {COLOR[i]}26;">{@html icon(i)}</span>{/each}
        </span>
        <strong>{title}</strong>
        <span>{what}</span>
        <span class="ac-count">{recipeSays[id]}</span>
      </button>
    {/each}
  </div>

  <span class="gx-label">Or one at a time</span>
  <div class="ac-tools">
    {#each TOOLS as [id, title] (id)}
      <button type="button" class="ac-tool" onclick={() => (sheet = `tool:${id}`)}>
        <span class="ac-ico" style="background: {COLOR[id]}26;">{@html icon(id)}</span>
        <strong>{title}</strong>
        <span>{says[id]}</span>
      </button>
    {/each}
  </div>
</div>

{#if sheet.startsWith('recipe:')}
  <RecipeSheet recipe={sheet.slice(7)} folders={{ all, fresh, bare }} {plan} close={() => (sheet = '')} />
{:else if sheet === 'tool:check'}
  <CheckSheet go={checkNow} close={() => (sheet = '')} />
{:else if sheet === 'tool:identify' && library}
  <MatchSheet library={library.id} close={() => (sheet = '')} />
{:else if sheet === 'tool:covers' && library}
  <!-- Covers come with a match: albums without one are matched again, and the cover found
       waits in the preview with what else the match proposes. -->
  <MatchSheet library={library.id} folders={bare} close={() => (sheet = '')} />
{:else if sheet.startsWith('tool:') && KINDS[sheet.slice(5)]}
  <LookUpSheet
    folders={all}
    kinds={[KINDS[sheet.slice(5)]]}
    title={`${(TOOLS.find(([t]) => t === sheet.slice(5)) ?? ['', ''])[1]} · ${count(all.length, 'album')}`}
    close={() => (sheet = '')}
  />
{/if}

<style>
  .ac-new { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: var(--r-lg); border: 1px dashed rgba(126, 214, 188, 0.55); color: var(--ink-body); font-size: 14px; }
  .ac-recipes { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 14px; }
  .ac-recipe { display: flex; flex-direction: column; gap: 10px; padding: 18px; border-radius: var(--r-xl); border: 1px solid var(--line-strong); background: var(--fill-card); text-align: left; color: var(--ink); font: inherit; cursor: pointer; min-width: 0; }
  .ac-recipe:hover, .ac-tool:hover { background: var(--fill-raised); }
  .ac-recipe strong { font-size: 17px; }
  .ac-recipe span { font-size: 14px; color: var(--ink-quiet); }
  .ac-recipe .ac-count { color: var(--ink-body); }
  .ac-icons { display: flex; }
  .ac-icons .ac-ico { margin-right: -8px; box-shadow: 0 0 0 3px var(--bg-panel, #16222b); }
  .ac-tools { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .ac-tool { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; padding: 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; min-width: 0; }
  .ac-tool strong { font-size: 15px; }
  .ac-tool span { font-size: 13px; color: var(--ink-quiet); }
  .ac-ico { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 14px; }
  .ac-ico :global(svg) { width: 24px; height: 24px; display: block; }
  .ac-ico.is-sm { width: 32px; height: 32px; border-radius: 10px; }
  .ac-ico.is-sm :global(svg) { width: 18px; height: 18px; }
  @media (max-width: 640px) {
    .ac-tools { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .ac-recipes { grid-template-columns: minmax(0, 1fr); }
  }
</style>
