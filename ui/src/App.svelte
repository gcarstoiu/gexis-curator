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
  import { lib, current, shownLibrary, sourcesOf, loadLibraries, loadReport, WITH_REPORT, activity, loading, stillLoading, addedSaid, newLibrary, watch, unwatch } from './lib/library.svelte.js';
  import { match, follow, unfollow, loadProposals } from './lib/matching.svelte.js';
  import { moving, sources, toIdentify, loadMoving } from './lib/moving.svelte.js';
  import { carryOn } from './lib/duplicates.svelte.js';
  import { listen, unlisten } from './lib/events.svelte.js';
  import { down, answerAt } from './lib/live.svelte.js';
  import { api, isOk } from './lib/api.js';
  import { session, told } from './lib/session.svelte.js';
  import { first } from './lib/first.svelte.js';
  import { profiles } from './lib/profiles.svelte.js';
  import { onTop } from './lib/onTop.js';
  import Home from './screens/Home.svelte';
  import Identify from './screens/Identify.svelte';
  import Library from './screens/Library.svelte';
  import Jobs from './screens/Jobs.svelte';
  import History from './screens/History.svelte';
  import Settings from './screens/Settings.svelte';
  import Plugins from './screens/Plugins.svelte';
  import Start from './screens/Start.svelte';
  import LogIn from './screens/start/LogIn.svelte';
  import LibraryPicker from './screens/shared/LibraryPicker.svelte';
  import JobsMenu from './screens/shared/JobsMenu.svelte';
  import JobsPanel from './screens/shared/JobsPanel.svelte';
  import LoadingPage from './screens/shared/LoadingPage.svelte';
  import NoLibrary from './screens/shared/NoLibrary.svelte';
  import NewLibrarySheet from './screens/library/NewLibrarySheet.svelte';

  let menuOpen = $state(false);

  // Where the browser lands: first start until a password is set, then log
  // in until this browser is logged in (decision 0019). Without an answer the page says so,
  // and asks again every few seconds.
  let unanswered = $state(false);
  // What the curator said where it answered, but not with where to start.
  const sessionSaid = $derived(answerAt('/api/session'));
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let again;
  async function begin() {
    clearTimeout(again);
    const { status, data } = await api('/api/session');
    unanswered = !isOk(status);
    if (unanswered) {
      again = setTimeout(begin, 5000);
      return;
    }
    told(data);
    if (data.state === 'setup' && route.page !== 'start') go('start', true);
    else if (data.state === 'login' && route.page !== 'login') go('login');
  }
  onMount(() => {
    begin();
    return () => clearTimeout(again);
  });
  // Logged in: the library and its checks. Where no library was ever added, first start is all
  // there is, at any address (decision 0123); once the last was removed, the curator stays open,
  // with its profiles, keys and settings (decision 0093).
  const setup = $derived(session.state === 'in' && session.first);
  $effect(() => {
    if (session.state !== 'in') return;
    // Replaced, so that the browser's Back doesn't come to a page that isn't to be seen.
    if (setup) {
      if (route.page !== 'start') untrack(() => go('start', true));
    } else if (route.page === 'start' || route.page === 'login') untrack(() => go('home', true));
  });
  let begun = $state(false);
  $effect(() => {
    if (session.state !== 'in') {
      begun = false;
      unwatch();
      unfollow();
      unlisten();
      return;
    }
    // What changes, heard at once while logged in (rc.13 findings).
    listen();
    untrack(async () => {
      await loadLibraries();
      begun = session.state === 'in';
    });
  });
  $effect(() => {
    if (!begun || setup) return;
    untrack(() => {
      watch();
      follow();
      // A delete asked for before a reload is still told when it ends (decision 0087).
      carryOn();
    });
  });
  const outside = $derived(setup || route.page === 'start' || route.page === 'login');
  const library = $derived(shownLibrary());
  // What the page is about: on Identify, the folder the library's music comes from (0092).
  const about = $derived(current());
  let picking = $state(false);
  // Another library shown, by the card or by adding one, or another folder of it on
  // Identify: its proposals, and none of the other's meanwhile.
  let shownId = $state(/** @type {number | null} */ (null));
  $effect(() => {
    // 0 where there is none, so that the first one added is read at once.
    const id = about?.id ?? (lib.loaded ? 0 : null);
    if (session.state !== 'in' || id === null) return;
    untrack(() => {
      if (shownId !== null && shownId !== id) {
        menuOpen = false;
        Object.assign(match, { proposals: [], counts: {}, identify: 0, mark: null });
        loadProposals().then(follow);
      }
      shownId = id;
    });
  });
  // The folders the shown library's music comes from, and what they hold.
  $effect(() => {
    void [library?.id, sourcesOf(library).map((l) => l.id).join()];
    if (session.state === 'in') untrack(loadMoving);
  });
  // The health report, once a page that shows it opens.
  $effect(() => {
    if (session.state === 'in' && about && lib.reportOf !== about.id && WITH_REPORT.includes(route.page)) untrack(loadReport);
  });
  const now = $derived(activity());
  const live = $derived(!!now?.running);
  // Waiting for you (decision 0079): the albums Identify holds. Not while the library loads,
  // as what it counts is still growing (decision 0093).
  const still = $derived(stillLoading());
  const waiting = $derived(!library || still ? 0 : (toIdentify() ?? match.identify ?? 0));
  // Nor on the page it opens, which holds what it counts (decision 0095).
  const toDo = $derived(route.page === 'identify' ? 0 : waiting);
  // Albums still to go into the library, said in place of its profile until they have.
  const toGo = $derived(sources().reduce((n, s) => n + s.ready + s.working, 0));
  // How many albums the library shown holds; while it loads, how many are read (rc.23 findings).
  const held = $derived.by(() => {
    const going = loading();
    if (going?.finding) return 'loading';
    if (library?.error) return 'couldn’t be read';
    const n = going ? going.read : (sources().length ? moving.own.albums : (library?.counts.albums ?? 0));
    return `${n.toLocaleString('en-GB')} ${n === 1 ? 'album' : 'albums'}${going ? ' so far' : ''}`;
  });
  const pageName = $derived((PAGES.find(([id]) => id === route.page) ?? PAGES[0])[1]);
  // The bar's icon: Identify's, as the design draws it.
  const WAIT_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="#7ed6bc" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 17.5c1-1.6 1.5-3.4 1.5-5.5a4 4 0 0 1 8 0c0 2.6-.5 5-1.6 7"/><path d="M12 12c0 3-.8 5.7-2.3 8"/><path d="M4.5 14c.3-.7.5-1.4.5-2a7 7 0 0 1 12.6-4.2"/><path d="M19 11.2c.1.3.1.5.1.8 0 1.7-.2 3.3-.6 4.8"/></svg>';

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

  /** The button beside a message, such as Undo: read before the message, and it, go. */
  function toastAct() {
    const act = toast.action;
    toast.text = '';
    toast.action = null;
    act?.go();
  }

  // The pages about the library shown: while it loads they say how far it is, and nothing
  // else; with no library, that there is none.
  const ABOUT = ['home', 'health', 'identify', 'library', 'history'];

  /** @param {{ load: 'identify' | 'load', name: string, identifies: boolean }} added what first start added */
  async function startDone(added) {
    const sure = profiles.list.find((p) => p.id === first.profile)?.sure === 'apply';
    await loadLibraries();
    say(addedSaid(`${added.name} added · loading it`, added.load, added.identifies, sure));
  }
</script>

<!-- The library shown, at the top of the sidebar; the list opens beside it (decision 0070,
     option A). Below the sections, only what runs now. -->
{#snippet libraryButton()}
  {#if library}
    <button type="button" class="ap-libbtn {picking ? 'is-open' : ''}" aria-haspopup="dialog" aria-expanded={picking ? 'true' : 'false'} onclick={() => (picking = !picking)}>
      <strong>{library.name}</strong>
      <span>{held}{toGo ? ` · ${toGo.toLocaleString('en-GB')} to ${sources()[0].mode}` : library.profile ? ` · ${library.profile.name}` : ''}</span>
    </button>
  {/if}
{/snippet}

{#snippet card()}
  {#if now && now.state !== 'finished'}
    <div class="cq-sidefoot">
      <span class="gx-label">Now</span>
      {#if now.finding}<div class="cq-finding" aria-hidden="true"><i></i></div>{:else}<div class="cq-bar {now.bar}" aria-hidden="true"><span style="width: {now.pct};"></span></div>{/if}
      <span class="cq-quiet">{now.line}</span>
    </div>
  {/if}
{/snippet}

{#snippet navlist()}
  <nav class="cq-navlist">
    {#each PAGES as [id, label] (id)}
      <button type="button" class="cq-navitem {route.page === id || (id === 'home' && route.page === 'health') ? 'is-on' : ''}" onclick={() => open(id)}
        >{label}{#if id === 'identify' && waiting}<span class="cq-count">{waiting}</span>{/if}{#if id === 'jobs' && live}<span class="cq-livedot" aria-hidden="true"></span>{/if}</button
      >
    {/each}
  </nav>
{/snippet}

<div class="cq-app" style="font-family: var(--font-ui); color: var(--ink);">
  {#if session.state === 'loading'}
    <!-- Nothing until the service says where to start, or doesn't answer. -->
    {#if unanswered}
      <div class="cq-page"><div class="cq-empty" role="alert">
        {#if sessionSaid}
          <h1 class="cq-h2" style="margin: 0;">The curator couldn’t be opened.</h1>
          <p class="cq-sub" style="margin: 0;">{sessionSaid.text ? sessionSaid.text.charAt(0).toUpperCase() + sessionSaid.text.slice(1) : 'It answered with an error.'}</p>
        {:else}
          <h1 class="cq-h2" style="margin: 0;">The curator didn’t answer.</h1>
        {/if}
        <button type="button" class="cq-btn cq-btn--primary" onclick={begin}>Try again</button>
      </div></div>
    {/if}
  {:else if outside}
    {#if route.page === 'login'}<LogIn done={() => say('Logged in')} />{:else}<Start done={startDone} />{/if}
  {:else}
    {#if down.on}<div class="ap-down" role="alert">The curator isn’t answering. What you see is from {down.since}.</div>{/if}
    <div class="cq-frame">
      <aside class="cq-side" aria-label="Sections">
        <div class="cq-brand ap-brand" style="padding: 0 12px;"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /><span>curator</span></div>
        {@render libraryButton()}
        {@render navlist()}
        {@render card()}
      </aside>

      <div style="min-width: 0;">
        <header class="cq-mtop">
          <div class="cq-brand ap-brand"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /></div>
          <!-- On a phone the top bar names the library and the page; one tap opens the list
               (decision 0070, option A). -->
          {#if library}
            <button type="button" class="ap-topname" aria-haspopup="dialog" aria-expanded={picking ? 'true' : 'false'} onclick={() => (picking = true)}
              ><span class="ap-topname__lib">{library.name}</span> <small>· {pageName}</small></button
            >
          {:else}
            <span class="cq-quiet" style="flex: 1 1 auto; text-align: center;">{pageName}</span>
          {/if}
          <JobsMenu place="top" />
          <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (menuOpen = true)}>Menu</button>
        </header>
        <!-- Waiting for you, on every page (decisions 0071, 0079): under the top bar on a
             computer, at the bottom of the screen on a phone, within reach of a thumb. -->
        {#if toDo}
          <div class="ap-wait" role="region" aria-label="Waiting for you">
            <span class="ap-waitlabel">Waiting for you</span>
            <button type="button" class="ap-pill" onclick={() => go('identify')}
              ><span class="ap-pico" style="background: #7ed6bc26;">{@html WAIT_ICON}</span><b>{waiting}</b><span>to identify</span></button
            >
            <!-- On a computer, the jobs button at the top right of every page (rc.10 findings, option D). -->
            <div class="ap-waitjobs"><JobsMenu place="desk" /></div>
          </div>
        {:else}
          <div class="ap-deskbar"><JobsMenu place="desk" /></div>
        {/if}

        {#if menuOpen}
          <button type="button" class="cq-scrim" aria-label="Close the menu" onclick={() => (menuOpen = false)}></button>
          <aside class="cq-drawer" aria-label="Sections" tabindex="-1" style="outline: none;" use:onTop={() => (menuOpen = false)}>
            <div class="cq-row" style="justify-content: space-between;">
              <div class="cq-brand ap-brand"><img class="ap-logo" src="/icon.svg" alt="gexis" width="28" height="28" /><span>curator</span></div>
              <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (menuOpen = false)}>Close</button>
            </div>
            {@render navlist()}
            {@render card()}
          </aside>
        {/if}

        {#if ABOUT.includes(route.page) && lib.loaded && !library}<NoLibrary title={pageName} />
        {:else if ABOUT.includes(route.page) && library?.error}<NoLibrary title={pageName} unread={library.error} />
        {:else if ABOUT.includes(route.page) && (still || !lib.jobsAsked)}{#if still}<LoadingPage title={pageName} />{/if}
        {:else if route.page === 'home' || route.page === 'health'}<Home report={route.page === 'health'} />
        {:else if route.page === 'identify'}<Identify />
        {:else if route.page === 'library'}<Library />
        {:else if route.page === 'jobs'}<Jobs />
        {:else if route.page === 'history'}<History />
        {:else if route.page === 'settings'}<Settings />
        {:else if route.page === 'plugins'}<Plugins />
        {/if}
        <!-- Room for the waiting bar at the bottom of a phone's screen. -->
        {#if toDo}<div class="ap-waitspace" aria-hidden="true"></div>{/if}
      </div>
    </div>
  {/if}

  <div class="cq-toasts">
    {#if toast.text}
      <div class="cq-toast" role="status">{toast.text}{#if toast.action}<button type="button" class="ap-toastbtn" onclick={toastAct}>{toast.action.label}</button>{/if}</div>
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
  {#if newLibrary.open && !outside}
    <NewLibrarySheet close={() => (newLibrary.open = false)} />
  {/if}
  <JobsPanel />
</div>

<style>
  /* The curator's icon in place of the word "gexis" (rc.10 findings): "curator" stays as it was. */
  .ap-brand { display: inline-flex; align-items: center; gap: 10px; }
  .ap-logo { width: 28px; height: 28px; border-radius: 7px; flex: none; display: block; }
  /* In the page's flow, as wide as a page, its button ending where the page's content
     ends: the page's own top padding takes most of its height, so no heading moves under it. */
  .ap-wait { position: sticky; top: 0; z-index: 11; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; padding: 10px 32px; border-bottom: 1px solid var(--line-faint); background: rgba(16, 26, 33, 0.94); backdrop-filter: blur(var(--blur-backdrop)); }
  /* The curator doesn't answer: one line above everything, which stays in view. */
  .ap-down { position: sticky; top: 0; z-index: 60; padding: 10px 32px; background: #3a2d14; border-bottom: 1px solid rgba(224, 167, 88, 0.6); color: var(--ink); font-size: 15px; font-weight: 600; }
  @media (max-width: 900px) { .ap-down { padding: 10px 16px; } }
  .ap-waitlabel { font-size: 14px; color: var(--ink-muted); margin-right: 4px; }
  .ap-pill { display: inline-flex; align-items: center; gap: 10px; min-height: 40px; padding: 0 14px 0 6px; border-radius: var(--r-pill); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; font-size: 15px; font-weight: 600; cursor: pointer; }
  .ap-pill b { font: 700 14px var(--font-mono); }
  .ap-pico { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 50%; }
  .ap-pico :global(svg) { width: 17px; height: 17px; display: block; }
  .ap-waitjobs { margin-left: auto; }
  .ap-deskbar { position: relative; z-index: 10; display: flex; justify-content: flex-end; padding: 10px 32px 0; margin-bottom: -18px; }
  .ap-libbtn { position: relative; display: flex; flex-direction: column; gap: 2px; width: 100%; padding: 12px 36px 12px 14px; border-radius: var(--r-lg); border: 1px solid var(--line-strong); background: var(--fill-card); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .ap-libbtn::after { content: ''; position: absolute; top: 50%; right: 16px; width: 7px; height: 7px; margin-top: -6px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); }
  .ap-libbtn strong { font-size: 16px; overflow-wrap: anywhere; }
  .ap-libbtn span { font-size: 13px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .ap-libbtn.is-open { border-color: var(--accent-lms); box-shadow: inset 0 0 0 1px var(--accent-lms); }
  .ap-topname { flex: 1 1 auto; min-width: 0; display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 44px; padding: 0 8px; border: 0; border-radius: var(--r-md); background: transparent; color: var(--ink); font: inherit; font-weight: 700; font-size: 16px; cursor: pointer; }
  .ap-topname::after { content: ''; flex: none; width: 7px; height: 7px; margin-top: -4px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); }
  .ap-topname__lib { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ap-topname small { flex: none; font-weight: 500; color: var(--ink-quiet); font-size: 14px; }
  @media (hover: hover) {
    .ap-libbtn:hover, .ap-topname:hover { background: var(--fill-raised); }
  }
  @media (max-width: 999px) {
    .ap-deskbar, .ap-waitjobs { display: none; }
    .ap-wait { top: 61px; padding: 10px 16px; }
  }
  @media (max-width: 640px) {
    .ap-wait { position: fixed; top: auto; left: 0; right: 0; bottom: 0; justify-content: center; padding: 10px max(16px, env(safe-area-inset-right, 0px)) calc(10px + env(safe-area-inset-bottom, 0px)) max(16px, env(safe-area-inset-left, 0px)); border-top: 1px solid var(--line-faint); border-bottom: 0; }
    .ap-waitlabel { display: none; }
    .ap-waitspace { height: 72px; }
  }
</style>
