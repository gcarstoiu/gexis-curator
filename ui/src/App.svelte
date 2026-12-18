<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The shell, from design/screens/App.dc.html: the sections menu (a sidebar
     on wide screens, a drawer on narrow ones), the screen, and the toast. The
     design's dashed "Mock-up only" strip is not part of the product. Each
     screen in the design has its own cq-app root, because each frame stood
     alone on the canvas; here only the shell has it. A second one inside
     would paint its fixed background over the sidebar. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { PAGES, route, go } from './lib/router.svelte.js';
  import { toast, say, failure, dismiss } from './lib/toast.svelte.js';
  import { diagView } from './lib/diagnostics.svelte.js';
  import { lib, current, loadLibraries, loadReport, activity, watch, unwatch, describeLibrary } from './lib/library.svelte.js';
  import { match, follow, unfollow, loadProposals } from './lib/matching.svelte.js';
  import { listen, unlisten } from './lib/events.svelte.js';
  import { api } from './lib/api.js';
  import { session } from './lib/session.svelte.js';
  import Home from './screens/Home.svelte';
  import Library from './screens/Library.svelte';
  import Review from './screens/Review.svelte';
  import Preview from './screens/Preview.svelte';
  import Jobs from './screens/Jobs.svelte';
  import Settings from './screens/Settings.svelte';
  import Plugins from './screens/Plugins.svelte';
  import Start from './screens/Start.svelte';
  import LibraryPicker from './screens/shared/LibraryPicker.svelte';
  import JobsMenu from './screens/shared/JobsMenu.svelte';

  let menuOpen = $state(false);

  // Where the browser lands: first start until a password is set, then log
  // in until this browser is logged in (decision 0019).
  onMount(() => {
    api('/api/session').then(({ data }) => {
      session.state = data.state;
      session.wait = data.wait ?? 0;
      session.home = data.home ?? false;
      session.askAtHome = data.askAtHome ?? true;
      if (data.state === 'setup' && route.page !== 'start') go('start');
      else if (data.state === 'login' && route.page !== 'login') go('login');
    });
  });
  // Logged in: the library and its checks. Without a library, first start carries on
  // at its library step (Phase 4).
  $effect(() => {
    if (session.state !== 'in') {
      unwatch();
      unfollow();
      unlisten();
      return;
    }
    // What changes, heard at once while logged in (rc.13 findings).
    listen();
    untrack(async () => {
      await loadLibraries();
      if (!current()) {
        if (route.page !== 'start') go('start');
        return;
      }
      if (route.page === 'start' || route.page === 'login') go('home');
      watch();
      follow();
      loadReport();
    });
  });
  const outside = $derived(route.page === 'start' || route.page === 'login');
  const library = $derived(current());
  // With two libraries or more, the sidebar's card picks the one every page shows (ph-first-release).
  const several = $derived(lib.libraries.length > 1);
  let picking = $state(false);
  // Another library shown, by the card or by adding one: its proposals and report.
  let shownId = $state(/** @type {number | null} */ (null));
  $effect(() => {
    const id = library?.id ?? null;
    if (session.state !== 'in' || id === null) return;
    untrack(() => {
      if (shownId !== null && shownId !== id) {
        menuOpen = false;
        loadProposals().then(follow);
        loadReport();
      }
      shownId = id;
    });
  });
  const now = $derived(activity());
  const live = $derived(!!now?.running);
  const described = $derived(library ? describeLibrary(library) : null);
  const waiting = $derived((match.counts.review ?? 0) + (match.counts.working ?? 0) + (match.counts.failed ?? 0));
  const ready = $derived((match.counts.sure ?? 0) + (match.counts.picked ?? 0) + (match.counts.edited ?? 0));
  const pageName = $derived((PAGES.find(([id]) => id === route.page) ?? PAGES[0])[1]);

  /** An error's Show in log: Settings → Diagnostics at its entry (decision 0061). */
  function showInLog() {
    diagView.ref = failure.ref;
    dismiss();
    go('settings');
  }

  /** @param {import('./lib/router.svelte.js').Page} page */
  function open(page) {
    menuOpen = false;
    go(page);
  }

  /** @param {'open' | 'check' | 'login'} how */
  async function startDone(how) {
    if (how !== 'login') {
      await loadLibraries();
      watch();
    }
    go('home');
    say(how === 'check' ? 'First check started · nothing is changed' : how === 'open' ? 'Library added · nothing read yet · check it whenever you like' : 'Logged in');
  }
</script>

{#snippet cardBody(/** @type {boolean} */ full)}
  <span class="gx-label">Library{several ? ` · ${lib.libraries.findIndex((l) => l.id === library?.id) + 1} of ${lib.libraries.length}` : ''}</span>
  {#if library && described}
    <strong style="color: var(--ink); font-size: {full ? '16px' : 'inherit'};">{library.name}</strong>
    {#if full}<span>{library.counts.albums} {library.counts.albums === 1 ? 'album' : 'albums'} · {described.mode} · {library.player_names.join(', ')}</span>{/if}
  {/if}
  {#if now}
    <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
    <span class="cq-quiet">{now.line}</span>
  {/if}
{/snippet}

{#snippet card(/** @type {boolean} */ full)}
  {#if several}
    <button type="button" class="cq-sidefoot cq-sidefoot--pick" aria-label="Show another library" onclick={() => (picking = true)}>{@render cardBody(full)}</button>
  {:else}
    <div class="cq-sidefoot">{@render cardBody(full)}</div>
  {/if}
{/snippet}

{#snippet navlist()}
  <nav class="cq-navlist">
    {#each PAGES as [id, label] (id)}
      <button type="button" class="cq-navitem {route.page === id || (id === 'home' && route.page === 'health') ? 'is-on' : ''}" onclick={() => open(id)}
        >{label}{#if id === 'review' && waiting}<span class="cq-count">{waiting}</span>{:else if id === 'preview' && ready}<span
            class="cq-count">{ready}</span
          >{/if}{#if id === 'jobs' && live}<span class="cq-livedot" aria-hidden="true"></span>{/if}</button
      >
    {/each}
  </nav>
{/snippet}

<div class="cq-app" style="font-family: var(--font-ui); color: var(--ink);">
  {#if session.state === 'loading'}
    <!-- Nothing until the service says where to start. -->
  {:else if outside}
    <Start mode={route.page === 'login' ? 'login' : 'first'} from={session.state === 'in' ? 1 : 0} done={startDone} />
  {:else}
    <div class="cq-frame">
      <aside class="cq-side" aria-label="Sections">
        <div class="cq-brand ap-brand" style="padding: 0 12px;"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /><span>curator</span></div>
        {@render navlist()}
        {@render card(true)}
      </aside>

      <div style="min-width: 0;">
        <header class="cq-mtop">
          <div class="cq-brand ap-brand"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /><span>curator</span></div>
          <span class="cq-quiet" style="flex: 1 1 auto; text-align: center;">{pageName}</span>
          <JobsMenu place="top" />
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (menuOpen = true)}>Menu</button>
        </header>
        <!-- On a computer, the jobs button at the top right of every page (rc.10 findings, option D). -->
        <div class="ap-deskbar"><JobsMenu place="desk" /></div>

        {#if menuOpen}
          <button type="button" class="cq-scrim" aria-label="Close the menu" onclick={() => (menuOpen = false)}></button>
          <aside class="cq-drawer" aria-label="Sections">
            <div class="cq-row" style="justify-content: space-between;">
              <div class="cq-brand ap-brand"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /><span>curator</span></div>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (menuOpen = false)}>Close</button>
            </div>
            {@render navlist()}
            {@render card(false)}
          </aside>
        {/if}

        {#if route.page === 'home' || route.page === 'health'}<Home report={route.page === 'health'} />
        {:else if route.page === 'library'}<Library />
        {:else if route.page === 'review'}<Review />
        {:else if route.page === 'preview'}<Preview />
        {:else if route.page === 'jobs'}<Jobs />
        {:else if route.page === 'settings'}<Settings />
        {:else if route.page === 'plugins'}<Plugins />
        {/if}
      </div>
    </div>
  {/if}

  <div class="cq-toasts">
    {#if toast.text}
      <div class="cq-toast" role="status">{toast.text}</div>
    {/if}
    {#if failure.lines.length}
      <div class="cq-errtoast" role="alert">
        <span class="cq-errtoast__mark" aria-hidden="true">!</span>
        <div class="cq-errtoast__text">
          {#each failure.lines as line, i (i)}<span>{#if line.head}<strong>{line.head}</strong>{' '}{/if}{line.text}</span>{/each}
          {#if failure.ref}<span class="cq-errtoast__ref">Reference {failure.ref}</span>{/if}
        </div>
        <div class="cq-errtoast__acts">
          {#if failure.ref}<button type="button" class="cq-btn cq-btn--quiet" onclick={showInLog}>Show in log</button>{/if}
          <button type="button" class="cq-btn cq-btn--ghost" onclick={dismiss}>Close</button>
        </div>
      </div>
    {/if}
  </div>
  {#if picking}
    <LibraryPicker close={() => (picking = false)} />
  {/if}
</div>

<style>
  /* The curator's icon in place of the word "gexis" (rc.10 findings): "curator" stays as it was. */
  .ap-brand { display: inline-flex; align-items: center; gap: 10px; }
  .ap-logo { width: 28px; height: 28px; border-radius: 7px; flex: none; display: block; }
  /* In the page's flow, as wide as a page, its button ending where the page's content
     ends: the page's own top padding takes most of its height, so no heading moves under it. */
  .ap-deskbar { position: relative; z-index: 10; display: flex; justify-content: flex-end; padding: 16px 32px 0; margin-bottom: -28px; max-width: 1240px; }
  @media (max-width: 999px) {
    .ap-deskbar { display: none; }
  }
</style>
