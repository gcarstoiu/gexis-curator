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
  import { toast, say } from './lib/toast.svelte.js';
  import { lib, current, loadLibraries, loadReport, activity, watch, unwatch, describeLibrary } from './lib/library.svelte.js';
  import { match, follow, unfollow } from './lib/matching.svelte.js';
  import { api } from './lib/api.js';
  import { session } from './lib/session.svelte.js';
  import Home from './screens/Home.svelte';
  import Review from './screens/Review.svelte';
  import Preview from './screens/Preview.svelte';
  import Jobs from './screens/Jobs.svelte';
  import Health from './screens/Health.svelte';
  import Settings from './screens/Settings.svelte';
  import Plugins from './screens/Plugins.svelte';
  import Start from './screens/Start.svelte';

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
      return;
    }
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
  const library = $derived(lib.libraries[0] ?? null);
  const now = $derived(activity());
  const live = $derived(!!now?.running);
  const described = $derived(library ? describeLibrary(library) : null);
  const waiting = $derived((match.counts.review ?? 0) + (match.counts.working ?? 0) + (match.counts.failed ?? 0));
  const ready = $derived((match.counts.sure ?? 0) + (match.counts.picked ?? 0));
  const pageName = $derived((PAGES.find(([id]) => id === route.page) ?? PAGES[0])[1]);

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

{#snippet navlist()}
  <nav class="cq-navlist">
    {#each PAGES as [id, label] (id)}
      <button type="button" class="cq-navitem {route.page === id ? 'is-on' : ''}" onclick={() => open(id)}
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
        <div class="cq-brand" style="padding: 0 12px;">gexis <span>curator</span></div>
        {@render navlist()}
        <div class="cq-sidefoot">
          <span class="gx-label">Library</span>
          {#if library && described}
            <strong style="color: var(--ink); font-size: 16px;">{library.name}</strong>
            <span>{library.counts.albums} albums · {described.mode} · {library.player_names.join(', ')}</span>
          {/if}
          {#if now}
            <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
            <span class="cq-quiet">{now.line}</span>
          {/if}
        </div>
      </aside>

      <div style="min-width: 0;">
        <header class="cq-mtop">
          <div class="cq-brand">gexis <span>curator</span></div>
          <span class="cq-quiet" style="flex: 1 1 auto; text-align: center;">{pageName}</span>
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (menuOpen = true)}>Menu</button>
        </header>

        {#if menuOpen}
          <button type="button" class="cq-scrim" aria-label="Close the menu" onclick={() => (menuOpen = false)}></button>
          <aside class="cq-drawer" aria-label="Sections">
            <div class="cq-row" style="justify-content: space-between;">
              <div class="cq-brand">gexis <span>curator</span></div>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (menuOpen = false)}>Close</button>
            </div>
            {@render navlist()}
            <div class="cq-sidefoot">
              {#if library}<strong style="color: var(--ink);">{library.name}</strong>{/if}
              {#if now}
                <div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>
                <span class="cq-quiet">{now.line}</span>
              {/if}
            </div>
          </aside>
        {/if}

        {#if route.page === 'home'}<Home />
        {:else if route.page === 'review'}<Review />
        {:else if route.page === 'preview'}<Preview />
        {:else if route.page === 'jobs'}<Jobs />
        {:else if route.page === 'health'}<Health />
        {:else if route.page === 'settings'}<Settings />
        {:else if route.page === 'plugins'}<Plugins />
        {/if}
      </div>
    </div>
  {/if}

  {#if toast.text}
    <div class="cq-toast" role="status">{toast.text}</div>
  {/if}
</div>
