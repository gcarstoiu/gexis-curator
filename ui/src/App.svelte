<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The shell, from design/screens/App.dc.html: the sections menu (a sidebar
     on wide screens, a drawer on narrow ones), the screen, and the toast. The
     design's dashed "Mock-up only" strip is not part of the product. Each
     screen in the design has its own cq-app root, because each frame stood
     alone on the canvas; here only the shell has it. A second one inside
     would paint its fixed background over the sidebar. -->
<script>
  import { onMount } from 'svelte';
  import { PAGES, route, go } from './lib/router.svelte.js';
  import { toast, say } from './lib/toast.svelte.js';
  import { JOB, job } from './lib/mock.svelte.js';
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
      if (data.state === 'setup' && route.page !== 'start') go('start');
      else if (data.state === 'login' && route.page !== 'login') go('login');
      else if (data.state === 'in' && (route.page === 'start' || route.page === 'login')) go('home');
    });
  });
  const outside = $derived(route.page === 'start' || route.page === 'login');
  const live = $derived(job.state === 'running' || job.state === 'busy');
  const now = $derived(JOB[job.state]);
  const pageName = $derived((PAGES.find(([id]) => id === route.page) ?? PAGES[0])[1]);

  /** @param {import('./lib/router.svelte.js').Page} page */
  function open(page) {
    menuOpen = false;
    go(page);
  }

  /** @param {boolean} fromFirst */
  function startDone(fromFirst) {
    if (fromFirst) job.state = 'running';
    go('home');
    say(fromFirst ? 'First check started · nothing is changed' : 'Logged in');
  }
</script>

{#snippet navlist()}
  <nav class="cq-navlist">
    {#each PAGES as [id, label] (id)}
      <button type="button" class="cq-navitem {route.page === id ? 'is-on' : ''}" onclick={() => open(id)}
        >{label}{#if id === 'review'}<span class="cq-count" data-unwired="ph-matching">6</span>{:else if id === 'preview'}<span
            class="cq-count"
            data-unwired="ph-matching">54</span
          >{/if}{#if id === 'jobs' && live}<span
            class="cq-livedot {job.state === 'busy' ? 'cq-livedot--warn' : ''}"
            aria-hidden="true"
            data-unwired="ph-health-report"
          ></span>{/if}</button
      >
    {/each}
  </nav>
{/snippet}

<div class="cq-app" style="font-family: var(--font-ui); color: var(--ink);">
  {#if session.state === 'loading'}
    <!-- Nothing until the service says where to start. -->
  {:else if outside}
    <Start mode={route.page === 'login' ? 'login' : 'first'} done={startDone} />
  {:else}
    <div class="cq-frame">
      <aside class="cq-side" aria-label="Sections">
        <div class="cq-brand" style="padding: 0 12px;">gexis <span>curator</span></div>
        {@render navlist()}
        <div class="cq-sidefoot">
          <span class="gx-label">Library</span>
          <strong style="color: var(--ink); font-size: 16px;" data-unwired="ph-health-report">Music</strong>
          <span data-unwired="ph-health-report">76 albums · cleaned in place · Lyrion, Plex</span>
          <div class="cq-bar {now.bar}" aria-hidden="true" data-unwired="ph-health-report"><span style="width: {now.pct};"></span></div>
          <span class="cq-quiet" data-unwired="ph-health-report">{now.line}</span>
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
              <strong style="color: var(--ink);" data-unwired="ph-health-report">Music</strong>
              <div class="cq-bar {now.bar}" aria-hidden="true" data-unwired="ph-health-report"><span style="width: {now.pct};"></span></div>
              <span class="cq-quiet" data-unwired="ph-health-report">{now.line}</span>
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
