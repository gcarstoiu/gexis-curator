<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Refresh (decision 0131): the sources asked again for what is there already, over the whole
     library, some albums, one album or one artist. One sheet: what to ask for and how long it
     takes; how far it is, with what came so far; then each change as before and after with its
     Undo, and what the user chose or typed, which stayed, with what the sources have instead. -->
<script>
  import { lasting } from '../../lib/lasting.js';
  import { onMount, tick, untrack } from 'svelte';
  import { onTop } from '../../lib/onTop.js';
  import { isOk } from '../../lib/api.js';
  import { failed } from '../../lib/toast.svelte.js';
  import { initials } from '../../lib/artists.svelte.js';
  import { KINDS, refresh, planned, startRefresh, stopRefresh, sawRefresh, undoOne, undoAll, useOne, askAgain, over, news, percent, unsaid } from '../../lib/refresh.svelte.js';
  import { loadAlbums } from '../../lib/albums.svelte.js';
  import FindArtSheet from '../shared/FindArtSheet.svelte';
  import ListWait from '../shared/ListWait.svelte';
  import { lib } from '../../lib/library.svelte.js';
  import { holdOnLibrary } from '../../lib/jobs.svelte.js';

  /** @typedef {import('../../lib/refresh.svelte.js').Entry} Entry */
  /** @typedef {import('../../lib/refresh.svelte.js').Came} Came */
  /** @typedef {import('../../lib/refresh.svelte.js').Said} Said */
  /** of: what to refresh, and its name; without it, the refresh going on or just ended.
   * @type {{ of?: { scope: import('../../lib/refresh.svelte.js').Scope, name: string } | null, started?: () => void, close: () => void }} */
  let { of = null, started = () => {}, close } = $props();
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();

  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  /** @param {number} x @param {string} one */
  const count = (x, one) => `${n(x)} ${x === 1 ? one : one + 's'}`;
  const NAME = Object.fromEntries(KINDS);

  // One going on is shown in place of asking for another.
  let asking = $state(untrack(() => !!of && refresh.run?.state !== 'going'));
  const run = $derived(asking ? null : refresh.run);
  const phase = $derived(asking ? 'ask' : !run ? 'reading' : run.state === 'going' ? 'going' : 'done');
  // What holds the refresh's job while it goes: a service that doesn't answer, the music folder.
  const hold = $derived(phase === 'going' ? holdOnLibrary(refresh.library, refresh.group) : '');

  // ---- What to ask for
  let plan = $state.raw(/** @type {import('../../lib/refresh.svelte.js').Planned[] | null} */ (null));
  let lost = $state(false);
  let ticked = $state(/** @type {Record<string, boolean>} */ ({}));
  let mine = $state(false);
  let busy = $state(false);
  async function read() {
    if (!of) return;
    lost = false;
    const { status, data } = await planned(of.scope);
    lost = !isOk(status);
    if (lost) return;
    plan = data.kinds;
    // The sound takes the longest by far, and changes the least.
    ticked = Object.fromEntries(data.kinds.map((/** @type {import('../../lib/refresh.svelte.js').Planned} */ k) => [k.kind, k.kind !== 'sound' && can(k)]));
  }
  /** @param {import('../../lib/refresh.svelte.js').Planned} k */
  const can = (k) => !k.off && k.n > 0;
  /** @param {import('../../lib/refresh.svelte.js').Planned} k */
  const asks = (k) => k.off || (k.kind === 'sound' ? 'Worked out on your server' : k.from.join(', then ') + (k.kind === 'tags' ? ', for the same release' : ''));
  const chosen = $derived((plan ?? []).filter((k) => ticked[k.kind]));
  // Side by side, so as long as the longest; an artist's picture and biography come together.
  const takes = $derived.by(() => {
    /** @param {string[]} kinds */
    const of = (...kinds) => chosen.filter((k) => kinds.includes(k.kind)).reduce((s, k) => s + k.seconds, 0);
    const seconds = Math.max(of('covers'), of('pictures', 'biographies'), of('lyrics'), of('tags'), of('sound'));
    return lasting(seconds);
  });
  async function start() {
    if (busy || !of || !chosen.length) return;
    busy = true;
    const result = await startRefresh(of.scope, chosen.map((k) => k.kind), mine);
    busy = false;
    if (!isOk(result.status)) return failed(result, 'Refresh didn’t start');
    asking = false;
    started();
  }

  // ---- What came
  const title = $derived.by(() => {
    if (asking && of) return `Refresh ${of.name}`;
    if (!run) return 'Refresh';
    const all = news(run);
    const not = run.kinds.reduce((sum, k) => sum + k.failed.reduce((x, f) => x + f.n, 0), 0);
    // Albums a service couldn't be asked about, and those it found nothing usable for.
    const away = unsaid(run, 'away');
    const nothing = unsaid(run, 'none', 'unused');
    if (run.state === 'going') return `Refreshing ${over(run)}`;
    if (run.state === 'stopped') return `Stopped with ${all ? n(all) : 'nothing'} new`;
    const first = all ? `${n(all)} new` : 'Nothing new';
    if (not || away) return `${first}, ${n(not + away)} couldn’t be refreshed`;
    if (nothing) return `${first}, ${n(nothing)} without a cover to use`;
    if (all) return `${n(all)} new, the rest was up to date`;
    return run.kinds.some((k) => k.kept) ? 'Nothing new but what you chose yourself' : 'Everything was up to date';
  });
  // The album a cover is looked for by hand, from what a refresh said of it.
  let finding = $state(/** @type {{ folder: string, title: string, artist: string } | null} */ (null));
  /** What a group of albums is headed by. @param {Said} g */
  const said = (g) =>
    g.state === 'none'
      ? `No cover found for ${count(g.n, 'album')}${g.has ? ' that ' + (g.n === 1 ? 'has a cover' : 'have covers') + `. ${g.n === 1 ? 'Its own stays' : 'Their own stay'}.` : ''}`
      : g.state === 'unused'
        ? `Found for ${count(g.n, 'album')}${g.has ? ' that ' + (g.n === 1 ? 'has a cover' : 'have covers') : ''}, not used: ${g.why}${g.has ? `. ${g.n === 1 ? 'Its own stays' : 'Their own stay'}.` : ''}`
        : `${count(g.n, 'album')} couldn’t be asked. ${g.why}`;
  const FIRST = 5;
  /** What a kind came to, beside what is new. @param {Came} k */
  const rest = (k) => {
    if (k.state === 'going') return 'Asking…';
    if (k.state === 'waiting') return run?.state === 'going' ? 'To come' : 'Not asked';
    if (k.state === 'stopped' && !k.done) return 'Not asked';
    const parts = [k.same ? `${n(k.same)} the same` : '', k.larger ? `${n(k.larger)} of yours ${k.larger === 1 ? 'is' : 'are'} larger, and stay${k.larger === 1 ? 's' : ''}` : '', k.kept ? `${n(k.kept)} kept` : '', k.state === 'stopped' ? 'stopped' : ''].filter(Boolean);
    return parts.join(' · ').replace(/^s/, 'S') || (k.total ? '' : 'Nothing to ask for');
  };
  const NONE = /** @type {Record<string, string>} */ ({ covers: 'No cover', pictures: 'No picture', biographies: 'No biography', lyrics: 'No lyrics' });
  /** @param {Entry} e */
  const none = (e) => (isBackground(e) ? 'No background' : (NONE[e.kind] ?? 'Not there'));
  /** @param {Entry} e */
  const isPicture = (e) => e.kind === 'covers' || e.kind === 'pictures';
  /** @param {Entry} e */
  const isBackground = (e) => e.kind === 'pictures' && /background/i.test(e.rows[0]?.field ?? '');
  // Whose it is, where several albums' are listed.
  const wide = $derived(run?.of === 'all' || run?.of === 'some');
  /** The line under a picture's name. @param {Entry} e @param {boolean} own */
  const pictureLine = (e, own) => {
    const { was = '', to = '' } = e.rows[0] ?? {};
    const before = own ? ['Chosen by you', was].filter(Boolean).join(', ') : was || none(e);
    return `${isBackground(e) ? 'Background · ' : ''}${before} → ${[to, e.source].filter(Boolean).join(', ')}`;
  };
  /** The line under a text's name: which tag, or for one of the user's own, what it is. @param {Entry} e @param {boolean} own */
  const textLine = (e, own) => {
    const field = e.rows.length === 1 ? e.rows[0].field : '';
    if (e.kind === 'biographies') return own ? NAME.biographies.replace(/ies$/, 'y') : e.source ? `From ${e.source}` : '';
    return field || (own ? NAME[e.kind] : '');
  };
  const sections = $derived(KINDS.map(([kind, name]) => ({ kind, name, all: (run?.changes ?? []).filter((e) => e.kind === kind) })).filter((s) => s.all.length));
  const standing = $derived(run?.standing ?? 0);
  const undoing = $derived(Object.keys(refresh.waits).length > 0);

  // How many of a list show, and which long texts show whole.
  const STEP = 20;
  let caps = $state(/** @type {Record<string, number>} */ ({}));
  const ROWS = 4;
  const LONG = 320;
  let whole = $state(/** @type {Record<string, boolean>} */ ({}));
  /** @param {string} text @param {string} id */
  const cut = (text, id) => (whole[id] || text.length <= LONG ? text : `${text.slice(0, LONG).replace(/\s+\S*$/, '')}…`);
  /** @param {Entry} e */
  const isLong = (e) => e.rows.length > ROWS || e.rows.some((r) => r.was.length > LONG || r.to.length > LONG);
  /** @param {string} key @param {number} to */
  async function showMore(key, to) {
    caps[key] = to;
    await tick();
    refocus();
  }
  /** The button that had the focus may be gone. */
  function refocus() {
    if (dialog && !dialog.contains(document.activeElement)) dialog.focus({ preventScroll: true });
  }
  let broken = $state(/** @type {Record<string, boolean>} */ ({}));

  function shut() {
    sawRefresh();
    close();
  }
  onMount(() => {
    refresh.open = true;
    if (asking) read();
    return () => (refresh.open = false);
  });
  // The button that had the focus goes with its phase.
  $effect(() => {
    void phase;
    tick().then(refocus);
  });
</script>

{#snippet picture(/** @type {string | null} */ url, /** @type {Entry} */ e, /** @type {string} */ alt, /** @type {boolean} */ out)}
  <span class={out ? 'is-out' : ''}>
    {#if url && !broken[url]}<img src={url} {alt} loading="lazy" onerror={() => (broken[url] = true)} />
    {:else}<span class="rf-none" role="img" aria-label="{alt}: {url ? 'not shown' : none(e).toLowerCase()}">{e.kind === 'pictures' && !isBackground(e) ? initials(e.title) : 'None'}</span>{/if}
  </span>
{/snippet}

{#snippet button(/** @type {Entry} */ e, /** @type {boolean} */ own)}
  {@const waits = e.id in refresh.waits}
  {@const label = waits ? (refresh.waits[e.id] ? 'Writing…' : 'Undoing…') : e.stands ? 'Undo' : own ? 'Use this instead' : 'Use it again'}
  {#if run?.kinds.find((k) => k.kind === e.kind)?.state === 'going'}<!-- Its job is at work: undone once that has ended. -->{:else if e.stands && !e.can && !waits}<span class="cq-hint rf-act">Can’t be undone any more</span>{:else}<button type="button" class="cq-btn cq-btn--quiet rf-act" aria-disabled={waits ? 'true' : undefined} aria-label="{label}: {e.title}" onclick={() => !waits && (e.stands ? undoOne(e) : useOne(e))}>{label}</button>{/if}
{/snippet}

{#snippet named(/** @type {Entry} */ e)}
  <b>{e.title}{#if wide && e.artist && e.artist !== e.title}{' '}<span>· {e.artist}</span>{/if}</b>
{/snippet}

{#snippet change(/** @type {Entry} */ e, /** @type {boolean} */ own)}
  {#if isPicture(e)}
    <li class="rf-ch">
      <div class="rf-two {isBackground(e) ? 'is-wide' : e.kind === 'pictures' ? 'is-who' : ''}">
        {@render picture(e.before, e, own ? 'Yours' : 'Before', e.stands)}<i aria-hidden="true"></i>{@render picture(e.after, e, own ? 'The source’s' : 'New', !e.stands)}
      </div>
      <div class="rf-name">{@render named(e)}<small>{pictureLine(e, own)}</small>{#if e.note}<small>{e.note}</small>{/if}</div>
      {@render button(e, own)}
    </li>
  {:else}
    {@const line = textLine(e, own)}
    <li class="rf-ch is-text {e.stands || own ? '' : 'is-off'}">
      <div class="rf-name">{@render named(e)}{#if line}<small>{line}</small>{/if}</div>
      {@render button(e, own)}
      <div class="rf-well">
        {#each whole[e.id] ? e.rows : e.rows.slice(0, ROWS) as r, i (i)}
          <dl>
            {#if e.rows.length > 1 && r.field}<dt class="rf-field">{r.field}</dt>{/if}
            <dt>{own ? 'Yours' : 'Before'}</dt><dd>{cut(r.was || none(e), e.id)}</dd>
            <dt>{own ? 'Source' : 'New'}</dt><dd class="is-new">{cut(r.to || none(e), e.id)}</dd>
          </dl>
        {/each}
        {#if isLong(e)}<button type="button" class="rf-more" aria-expanded={whole[e.id] ? 'true' : 'false'} onclick={() => (whole[e.id] = !whole[e.id])}>{whole[e.id] ? 'Show less' : e.rows.length > ROWS ? `Show all ${n(e.rows.length)}` : 'Show all of it'}<span class="cq-visually-hidden">: {e.title}</span></button>{/if}
      </div>
    </li>
  {/if}
{/snippet}

{#snippet list(/** @type {string} */ key, /** @type {Entry[]} */ all, /** @type {boolean} */ own)}
  {@const cap = caps[key] ?? STEP}
  <ul>{#each all.slice(0, cap) as e (e.id)}{@render change(e, own)}{/each}</ul>
  {#if all.length > cap}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => showMore(key, cap + 5 * STEP)}>Show {n(Math.min(5 * STEP, all.length - cap))} more of {n(all.length)}</button>{/if}
{/snippet}

<button type="button" class="cq-scrim" aria-label="Close" onclick={shut}></button>
<div class="cq-modal rf-sheet" role="dialog" aria-modal="true" aria-labelledby="rf-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={shut}>
  <h2 id="rf-title" class="cq-h2 rf-head">{title}</h2>
  <div class="rf-in">
    {#if phase === 'ask'}
      <p class="rf-rule">Asks your sources again for what is already there, and writes what is new.</p>
      {#if plan}
        <div class="rf-ks" role="group" aria-label="What to refresh">
          {#each plan as k (k.kind)}
            <label class="rf-k {can(k) ? '' : 'is-off'}">
              <input type="checkbox" checked={!!ticked[k.kind]} disabled={!can(k)} onchange={(event) => (ticked[k.kind] = event.currentTarget.checked)} />
              <span><b>{NAME[k.kind]}</b><small>{asks(k)}</small></span>
              <em>{count(k.n, k.unit)}</em>
            </label>
          {/each}
        </div>
      {:else}
        <ListWait line what="sources" failed={lost} again={read} />
      {/if}
      <label class="rf-k rf-own">
        <input type="checkbox" bind:checked={mine} />
        <span><b>Replace what I chose or typed myself too</b><small>Left off, it stays, and you see what the sources have instead.</small></span>
      </label>
      <p class="rf-rule">Where a source has nothing, or only a smaller picture, yours stays. Undo puts everything back.</p>
    {:else if !run}
      {#if refresh.group}<ListWait line what="refresh" />{:else}<p class="cq-hint" style="margin: 0;">This refresh isn’t kept any more. Each album’s Changes says what was written to it.</p>{/if}
    {:else}
      {#if phase === 'going'}
        <div class="rf-bar" role="progressbar" aria-label="How far it is" aria-valuemin="0" aria-valuemax="100" aria-valuenow={percent(run)}><i style="width: {percent(run)}%;"></i></div>
        {#if hold}<p class="cq-hint cq-warn" role="status" style="margin: 0;">{hold}</p>{/if}
      {/if}
      <ul class="rf-sum">
        {#each run.kinds as k (k.kind)}
          <li>
            <span>{NAME[k.kind]}</span><b>{k.new ? `${n(k.new)} new` : ''}</b><em>{rest(k)}</em>
            {#each k.failed as f (f.why)}<small>{n(f.n)} couldn’t be refreshed: {f.why.replace(/\.$/, '')}.</small>{/each}
            {#each k.said as g (g.state + g.why)}
              {@const key = `said:${k.kind}:${g.state}:${g.why}`}
              {@const cap = caps[key] ?? FIRST}
              <div class="rf-said is-{g.state}">
                <p>{said(g)}</p>
                <ul>
                  {#each g.albums.slice(0, cap) as a (a.folder)}
                    <li><span>{a.title}{#if a.artist && a.artist !== a.title}{' '}<i>· {a.artist}</i>{/if}</span>{#if phase === 'done' && g.state !== 'away'}<button type="button" class="cq-btn cq-btn--quiet rf-act" aria-label="Find a cover: {a.title}" onclick={() => (finding = a)}>Find a cover</button>{/if}</li>
                  {/each}
                </ul>
                {#if g.albums.length > cap}<button type="button" class="rf-more" onclick={() => showMore(key, cap + 5 * FIRST)}>Show {n(Math.min(5 * FIRST, g.albums.length - cap))} more of {n(g.albums.length)}</button>{/if}
                {#if g.n > g.albums.length && g.albums.length <= cap}<p class="cq-hint">And {n(g.n - g.albums.length)} more.</p>{/if}
                {#if g.state === 'away' && phase === 'done'}<button type="button" class="cq-btn cq-btn--quiet rf-act" aria-label="Ask these again: {count(g.n, 'album')}" onclick={askAgain}>Ask these again</button>{/if}
              </div>
            {/each}
          </li>
        {/each}
      </ul>
      {#each sections as s (s.kind)}
        <section class="rf-sec"><h3>{s.name}</h3>{@render list(s.kind, s.all, false)}</section>
      {/each}
      {#if run.kept.length}
        <section class="rf-sec"><h3>Yours, kept</h3><p>You chose or typed these. The sources have something else.</p>{@render list('kept', run.kept, true)}</section>
      {/if}
      {#if run.more}<p class="cq-hint rf-rule">And {n(run.more)} more, not listed here.{phase === 'done' ? ' Undo all puts them back too.' : ''}</p>{/if}
    {/if}
  </div>
  <div class="rf-foot">
    {#if phase === 'ask'}
      <p>{!plan ? '' : chosen.length ? `Takes ${takes}.` : 'Choose at least one.'}</p>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={shut}>Cancel</button>
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy || !chosen.length} onclick={start}>Refresh</button>
    {:else if phase === 'going'}
      <p>You can close this. It carries on.</p>
      <button type="button" class="cq-btn cq-btn--quiet" disabled={refresh.stopping} onclick={stopRefresh}>{refresh.stopping ? 'Stopping…' : 'Stop'}</button>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={shut}>Close</button>
    {:else}
      {#if phase === 'done' && standing > 1}<button type="button" class="cq-btn cq-btn--quiet" aria-disabled={undoing ? 'true' : undefined} onclick={() => !undoing && undoAll()}>Undo all</button>{/if}
      <button type="button" class="cq-btn cq-btn--primary" onclick={shut}>Done</button>
    {/if}
  </div>
  <p class="cq-visually-hidden" role="status">{phase === 'done' ? title : ''}</p>
</div>
{#if finding}
  <FindArtSheet kind="cover" folder={finding.folder} name={finding.title} sub={[finding.artist, 'every service asked at once'].filter(Boolean).join(' · ')} close={() => (finding = null)} done={loadAlbums} />
{/if}

<style>
  /* What it says scrolls between its name and its buttons, which stay in reach. */
  .rf-sheet { width: min(680px, calc(100% - 32px)); max-height: min(880px, calc(100dvh - 32px)); padding: 0; gap: 0; overflow: hidden; }
  .rf-head { flex: none; padding: 22px 24px 14px; }
  .rf-in { flex: 0 1 auto; min-height: 0; padding: 0 24px 16px; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: var(--line-strong) transparent; }
  .rf-foot { flex: none; display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 10px 12px; padding: 14px 24px; border-top: 1px solid var(--line-strong); }
  .rf-foot p { flex: 1 1 200px; margin: 0; font-size: 15px; color: var(--ink-body); }
  .cq-btn[aria-disabled='true'] { opacity: 0.45; cursor: default; }
  .rf-rule { margin: 14px 2px 0; font-size: 15px; color: var(--ink-body); }
  .rf-rule:first-child { margin: 0 2px 12px; }
  .rf-ks { border: 1px solid var(--line-strong); border-radius: var(--r-lg); overflow: hidden; }
  .rf-k { display: grid; grid-template-columns: 24px minmax(0, 1fr) auto; gap: 2px 14px; align-items: center; min-height: 58px; padding: 9px 14px; cursor: pointer; }
  .rf-k + .rf-k { border-top: 1px solid var(--line); }
  .rf-k.is-off { cursor: default; }
  .rf-k.is-off b, .rf-k.is-off em { color: var(--ink-quiet); }
  .rf-k input { width: 22px; height: 22px; margin: 0; accent-color: var(--accent-lms); }
  .rf-k b { display: block; line-height: 1.3; }
  .rf-k small, .rf-k em { font-size: 14px; font-style: normal; color: var(--ink-quiet); }
  .rf-k em { text-align: right; white-space: nowrap; }
  .rf-own { margin-top: 12px; border: 1px solid var(--line-strong); border-radius: var(--r-lg); }
  .rf-bar { height: 8px; margin-bottom: 14px; border-radius: 4px; background: var(--track); overflow: hidden; }
  .rf-bar i { display: block; height: 100%; border-radius: 4px; background: var(--accent-lms); transition: width var(--dur-slow) var(--ease); }
  .rf-in ul { margin: 0; padding: 0; list-style: none; }
  .rf-in .rf-sum { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 0 18px; }
  .rf-sum li { display: grid; grid-column: 1 / -1; grid-template-columns: subgrid; padding: 7px 0; border-top: 1px solid var(--line); }
  .rf-sum li:first-child { border-top: 0; }
  .rf-sum b, .rf-sum em { font-style: normal; text-align: right; }
  .rf-sum b { color: var(--accent-lms); }
  .rf-sum em { color: var(--ink-quiet); }
  .rf-sum small { grid-column: 1 / -1; font-size: 14px; color: var(--accent-warn); overflow-wrap: anywhere; }
  .rf-said { grid-column: 1 / -1; margin: 4px 0 6px; padding: 10px 12px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.3); font-size: 15px; }
  .rf-said > p { margin: 0 0 4px; overflow-wrap: anywhere; }
  .rf-said.is-away > p { color: var(--accent-warn); }
  .rf-said ul li { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; border-top: 1px solid var(--line); }
  .rf-said ul li:first-child { border-top: 0; }
  .rf-said ul li span { min-width: 0; overflow-wrap: anywhere; }
  .rf-said ul li i { font-style: normal; color: var(--ink-quiet); }
  .rf-said > .rf-act { margin-top: 6px; min-height: 44px; }
  .rf-sec { margin-top: 24px; }
  .rf-sec h3 { margin: 0; font-size: 17px; }
  .rf-sec > p { margin: 2px 0 4px; font-size: 15px; color: var(--ink-quiet); }
  .rf-ch { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 6px 16px; align-items: center; padding: 12px 0; border-top: 1px solid var(--line); }
  .rf-ch:first-child { border-top: 0; }
  .rf-ch b { display: block; line-height: 1.3; overflow-wrap: anywhere; }
  .rf-ch b span { font-weight: 400; color: var(--ink-muted); }
  .rf-ch small { display: block; font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .rf-act { padding: 0 16px; font-size: 15px; }
  .rf-two { display: grid; grid-template-columns: 76px 10px 76px; gap: 10px; align-items: center; }
  .rf-two > span { display: block; aspect-ratio: 1; border-radius: 9px; overflow: hidden; }
  .rf-two.is-who > span { border-radius: 50%; }
  .rf-two.is-wide > span { aspect-ratio: 16 / 9; }
  .rf-two > .is-out { opacity: 0.4; }
  .rf-two > i { width: 10px; height: 10px; border: solid var(--ink-quiet); border-width: 2px 2px 0 0; transform: rotate(45deg); }
  .rf-two img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .rf-none { display: grid; place-items: center; width: 100%; height: 100%; background: var(--track); font-weight: 700; color: var(--ink-quiet); }
  .rf-ch.is-text { grid-template-columns: minmax(0, 1fr) auto; }
  .rf-well { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 10px; margin-top: 2px; padding: 10px 14px; border-radius: var(--r-md); background: rgba(8, 12, 16, 0.3); font-size: 15px; }
  .rf-well dl { display: grid; grid-template-columns: 58px minmax(0, 1fr); gap: 4px 12px; margin: 0; }
  .rf-well dl + dl { padding-top: 10px; border-top: 1px solid var(--line); }
  .rf-well dt { color: var(--ink-quiet); }
  .rf-well .rf-field { grid-column: 1 / -1; font-weight: 600; color: var(--ink-body); }
  .rf-well dd { margin: 0; overflow-wrap: anywhere; white-space: pre-line; }
  .rf-well .is-new { color: var(--accent-lms); }
  .is-off .is-new { color: var(--ink-quiet); text-decoration: line-through; }
  .rf-more { align-self: flex-start; min-height: 32px; padding: 0; border: 0; background: none; color: var(--accent-lms); font-size: 14px; font-weight: 700; cursor: pointer; }
  @media (hover: hover) { .rf-k:not(.is-off):hover { background: var(--fill); } }
  @media (max-width: 640px) {
    .rf-sheet { top: auto; bottom: 0; left: 0; transform: none; width: 100%; max-height: 94dvh; border-radius: var(--r-card) var(--r-card) 0 0; }
    .rf-head { padding: 18px 16px 12px; }
    .rf-in { padding: 0 16px 14px; }
    .rf-foot { padding: 12px 16px calc(12px + env(safe-area-inset-bottom, 0px)); }
    .rf-foot p { flex-basis: 100%; }
    .rf-foot p:empty { display: none; }
    .rf-foot .cq-btn { flex: 1 1 auto; }
    .rf-k { padding: 9px 12px; gap: 2px 12px; }
  }
  @media (max-width: 480px) {
    .rf-ch:not(.is-text) { grid-template-columns: auto minmax(0, 1fr); }
    .rf-ch:not(.is-text) > .rf-act { grid-column: 2; justify-self: start; }
    .rf-two { grid-template-columns: 58px 8px 58px; gap: 8px; }
  }
  @media (pointer: coarse) { .rf-more { min-height: 44px; } }
  @media (prefers-reduced-motion: reduce) { .rf-bar i { transition: none; } }
</style>
