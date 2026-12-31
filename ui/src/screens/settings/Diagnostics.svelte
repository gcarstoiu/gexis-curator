<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Settings → Diagnostics (decision 0061; Diagnostics.dc.html, canvas version 158): how the
     curator is doing, what needs a look first; the Debugging switch; the log, by level, with
     search and entries that open; and a zip of both to download. The log names albums and
     artists by number only. -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, fail, failed } from '../../lib/toast.svelte.js';
  import { go } from '../../lib/router.svelte.js';
  import { lib } from '../../lib/library.svelte.js';
  import { onTop } from '../../lib/onTop.js';
  import NotRead from './NotRead.svelte';
  import { jobsView } from '../../lib/jobs.svelte.js';
  import { KEEP, diag, diagView, loadStatus, loadLog, setDebug, openAlbum, size } from '../../lib/diagnostics.svelte.js';

  /** @typedef {import('../../lib/diagnostics.svelte.js').Entry} Entry */

  let open = $state(/** @type {number | null} */ (null));
  let sheet = $state(false);
  let switching = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let log = $state();
  /** Whether what Show older brought is on the screen: nothing moves while it is read. */
  const reading = () => (log?.children[KEEP]?.getBoundingClientRect().top ?? Infinity) < innerHeight;

  onMount(() => {
    // From an error's Show in log: that entry, whatever its level.
    const ref = untrack(() => diagView.ref);
    if (ref) {
      diag.q = ref;
      diag.level = 'debug';
      diagView.ref = null;
    }
    loadStatus();
    loadLog().then(() => {
      if (ref) open = diag.entries.find((e) => e.ref === ref)?.seq ?? null;
    });
    // Live: the newest entries every 5 seconds, the status every 15.
    const live = setInterval(() => reading() || loadLog(), 5000);
    const status = setInterval(loadStatus, 15000);
    return () => {
      clearInterval(live);
      clearInterval(status);
    };
  });

  // The search, a moment after typing stops; the level at once.
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  let first = true;
  $effect(() => {
    void diag.q;
    void diag.level;
    if (first) {
      first = false;
      return;
    }
    clearTimeout(timer);
    timer = setTimeout(() => {
      diag.entries = [];
      diag.loaded = diag.noLog = false;
      loadLog();
    }, 300);
  });

  const at = (/** @type {string | null | undefined} */ iso) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '–');
  /** A message with any machine time in it as the reader's own time. @param {string} text */
  const said = (text) =>
    text.replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?/g, (iso) =>
      new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
    );
  /** Newest first by time, then number. @template {{ time: string, seq: number }} T @param {T[]} list */
  const newestFirst = (list) => [...list].sort((a, b) => (a.time < b.time ? 1 : a.time > b.time ? -1 : b.seq - a.seq));
  const entries = $derived(newestFirst(diag.entries));
  /** An entry's time: today's by the second, older ones with their day. @param {string} iso */
  function when(iso) {
    const d = new Date(iso);
    const today = new Date();
    if (d.toDateString() === today.toDateString()) return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    return `${d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} ${d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`;
  }
  /** @param {number} seconds */
  function lasted(seconds) {
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const part = (/** @type {number} */ n, /** @type {string} */ unit) => `${n} ${unit}${n === 1 ? '' : 's'}`;
    if (days) return `${part(days, 'day')}, ${part(hours, 'hour')}`;
    if (hours) return `${part(hours, 'hour')}, ${part(minutes, 'minute')}`;
    return part(Math.max(1, minutes), 'minute');
  }
  /** A library's name by its number: a watched folder by its folder. @param {number | undefined} id */
  function libraryName(id) {
    const found = lib.libraries.find((l) => l.id === id);
    if (!found) return id == null ? 'Data folder' : `Library ${id}`;
    // The folder a library's music comes from by its own name, not the library's it is shown under.
    return found.watched_for ? 'Watched folder' : (found.own ?? found.name);
  }

  /** @typedef {{ label: string, value: string, note?: string, warn?: boolean, off?: boolean, says?: string }} Row */
  const blocks = $derived.by(() => {
    const s = diag.status;
    if (!s) return [];
    const workers = /** @type {{ queue: string, alive: boolean }[]} */ (s.workers ?? []);
    const dead = workers.filter((w) => !w.alive).length;
    const queues = /** @type {{ library: number, running: number, waiting: number }[]} */ (s.queues ?? []);
    const running = queues.reduce((n, q) => n + q.running, 0);
    const waiting = queues.reduce((n, q) => n + q.waiting, 0);
    /** @type {Row[]} */
    const curator = [
      { label: 'Version', value: String(s.version ?? ''), note: `Running for ${lasted(Number(s.uptime ?? 0))}` },
      {
        label: 'Workers',
        value: workers.length ? `${workers.length - dead} running` : 'none needed now',
        note: dead ? `${dead} stopped; it starts again with the next job` : workers.length ? 'They do the jobs, one for each queue' : 'One starts with a library’s next job',
        warn: dead > 0,
        says: dead ? 'a worker stopped' : '',
      },
      {
        label: 'Queues',
        value: running || waiting ? `${running} running · ${waiting} waiting` : 'idle',
        note: queues.filter((q) => q.running || q.waiting).map((q) => `${libraryName(q.library)}: ${q.running} running, ${q.waiting} waiting`).join('. ') || 'Nothing runs or waits',
      },
      { label: 'Database', value: size(Number(s.database?.bytes ?? 0)), note: `Schema ${s.database?.schema ?? '–'}` },
    ];
    const RESULT = /** @type {Record<string, [string, string, string]>} */ ({
      ok: ['answered', '', ''],
      busy: ['busy at', 'Refused as busy; asked again later', 'is busy'],
      refused: ['refused at', 'It refused a request', 'refused a request'],
      unreachable: ['unreachable at', 'It couldn’t be reached', 'can’t be reached'],
    });
    /** @type {Row[]} */
    const services = (s.services ?? []).map((/** @type {any} */ v) => {
      const last = v.last;
      const pace = v.every ? `1 request every ${v.every < 1 ? v.every.toFixed(1) : Math.round(v.every)} s` : 'No gap between requests';
      if (!last) return { label: v.name, value: 'not asked yet', note: pace, off: true };
      const [word, note, says] = RESULT[last.result] ?? RESULT.ok;
      const key = last.result === 'refused' && (last.status === 401 || last.status === 403) ? 'Its key was refused: check it in Services and keys' : '';
      return { label: v.name, value: `${word} ${at(last.at)}`, note: key || (note ? `${note}${last.status ? ` (HTTP ${last.status})` : ''}` : pace), warn: last.result !== 'ok', says: last.result !== 'ok' ? `${v.name} ${key ? 'refused its key' : says}` : '' };
    });
    /** @type {Row[]} */
    const storage = (s.storage ?? []).map((/** @type {any} */ d) => {
      const low = d.total && (d.free < 1e9 || d.free / d.total < 0.05);
      const name = d.what === 'data' ? 'Data folder' : libraryName(d.library);
      return {
        label: name,
        value: `${size(d.free)} free`,
        note: `of ${size(d.total)} · ${d.writable ? 'can be written' : 'can’t be written'}`,
        warn: !d.writable || low,
        says: !d.writable ? `${name} can’t be written` : low ? `${name} is low on space` : '',
      };
    });
    /** @type {Row[]} */
    const background = [
      ...(s.watched ?? []).map((/** @type {any} */ w) => ({
        label: 'Watched folder',
        value: w.last_look ? `looked at ${at(w.last_look)}` : 'not looked at yet',
        note: `${w.found ? `Found ${w.found} ${w.found === 1 ? 'album' : 'albums'}` : 'Nothing new'}${w.next ? ` · next look at ${at(w.next)}` : ''}`,
      })),
      { label: 'Mood and style models', value: s.models === 'ready' ? 'downloaded' : s.models === 'downloading' ? 'downloading' : 'not downloaded', off: s.models !== 'ready' },
      { label: 'Log', value: size(Number(s.log?.bytes ?? 0)), note: s.log?.oldest ? `From ${new Date(s.log.oldest).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}` : '' },
    ];
    return [
      { title: 'The curator', rows: curator },
      { title: 'Outside services', rows: services.length ? services : [{ label: 'None asked yet', value: '', note: 'Since the curator started, no job has asked an outside service.', off: true }] },
      { title: 'Space and access', rows: storage },
      { title: 'Background', rows: background },
    ];
  });
  // What needs a look, first.
  const summary = $derived.by(() => {
    const says = blocks.flatMap((b) => b.rows.map((r) => r.says)).filter(Boolean);
    if (!says.length) return 'Everything answers.';
    const list = says.length === 1 ? says[0] : `${says.slice(0, -1).join(', ')} and ${says[says.length - 1]}`;
    return `${says.length === 1 ? '1 thing needs' : `${says.length} things need`} a look: ${list}.`;
  });

  const debugUntil = $derived(diag.status?.debug_until ? new Date(diag.status.debug_until) : null);
  const debugOn = $derived(!!debugUntil && debugUntil.getTime() > Date.now());
  async function toggleDebug() {
    if (switching) return;
    switching = true;
    const on = !debugOn;
    const result = await setDebug(on);
    switching = false;
    if (isOk(result.status)) say(on ? 'Debugging on · it switches itself off in 24 hours' : 'Debugging off');
    else failed(result, on ? 'Debugging wasn’t switched on' : 'Debugging wasn’t switched off');
  }
  const untilText = $derived.by(() => {
    if (!debugUntil) return '';
    const tomorrow = debugUntil.toDateString() !== new Date().toDateString();
    return `On until ${tomorrow ? 'tomorrow ' : ''}${at(debugUntil.toISOString())}`;
  });

  const LEVEL_NAMES = { error: 'Error', warning: 'Warning', info: 'Info', debug: 'Debug' };
  const LEVEL_BUTTONS = /** @type {const} */ ([
    ['error', 'Errors'],
    ['warning', '+ Warnings'],
    ['info', '+ Info'],
    ['debug', '+ Debug'],
  ]);

  /** @param {Entry} e */
  function fields(e) {
    return [
      e.ref ? ['Reference', e.ref] : null,
      e.job != null ? ['Job', String(e.job)] : null,
      e.library != null ? ['Library', libraryName(e.library)] : null,
      e.album != null ? ['Album', String(e.album)] : null,
      e.artist != null ? ['Artist', String(e.artist)] : null,
    ].filter((f) => f !== null);
  }
  /** @param {Entry} e */
  async function showAlbum(e) {
    if (e.library == null || e.album == null) return;
    if (!(await openAlbum(e.library, e.album))) fail([{ head: 'The album didn’t open:', text: 'it has moved or gone since; it isn’t in the library now.' }]);
  }
  /** Whether the job of an entry still runs or waits: Jobs lists no other. @param {number | null | undefined} id */
  const goesOn = (id) => lib.jobs.some((j) => j.id === id && ['running', 'queued', 'paused'].includes(j.state));
  /** @param {number} job */
  function showJob(job) {
    jobsView.focus = job;
    go('jobs');
  }
</script>

<div class="cq-stack" style="gap: 16px;">
  <!-- Status -->
  <section class="cq-card dg-card" aria-label="Status">
    <div class="dg-head">
      <div style="min-width: 0;">
        <h2 class="cq-h2">How the curator is doing</h2>
        {#if diag.status}
          <p class="cq-hint">{summary}</p>
        {:else}
          <div class="cq-stack" style="gap: 10px; margin-top: 4px;"><NotRead failed={diag.noStatus} again={() => ((diag.noStatus = false), loadStatus())} /></div>
        {/if}
      </div>
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (sheet = true)}>Download diagnostics</button>
    </div>
    <div class="dg-status">
      {#each blocks as b (b.title)}
        <div class="dg-block">
          <p class="dg-label">{b.title}</p>
          {#each b.rows as r, i (r.label + i)}
            <div class="dg-srow {r.warn ? 'is-warn' : ''}">
              <span class="dg-dot {r.warn ? 'is-warn' : r.off ? 'is-off' : ''}"></span>
              <strong>{r.label}</strong>
              <span class="dg-srow__val">{r.value}</span>
              {#if r.note}<span class="dg-srow__note">{r.note}</span>{/if}
            </div>
          {/each}
        </div>
      {/each}
    </div>
  </section>

  <!-- Debugging -->
  <section class="cq-setrow" aria-label="Debugging">
    <div class="cq-setrow__text">
      <span class="cq-setrow__label">Debugging</span>
      <span class="cq-setrow__note">Adds Debug entries to the log: each album’s step, each request to an outside service, slow requests. Switches itself off after 24 hours.</span>
    </div>
    {#if debugOn}<span class="dg-until">{untilText}</span>{/if}
    <button type="button" class="dg-toggle {debugOn ? 'is-on' : ''}" role="switch" aria-checked={debugOn ? 'true' : 'false'} aria-label="Debugging" disabled={switching || !diag.status} onclick={toggleDebug}></button>
  </section>

  <!-- Log -->
  <section class="cq-card dg-card" aria-label="Log">
    <div class="dg-head">
      <div style="min-width: 0;">
        <h2 class="cq-h2">Log</h2>
        <p class="cq-hint">Albums and artists show by number; nothing about the music, keys or addresses is kept. 14 days, at most 50 MB.</p>
      </div>
      {#if !diag.noLog}<span class="dg-live"><span class="cq-livedot" aria-hidden="true"></span>Live</span>{/if}
    </div>
    <div class="dg-tools">
      <div class="cq-seg" role="group" aria-label="Levels shown">
        {#each LEVEL_BUTTONS as [id, label] (id)}
          <button type="button" class={diag.level === id ? 'is-on' : ''} aria-pressed={diag.level === id ? 'true' : 'false'} onclick={() => (diag.level = id)}>{label}</button>
        {/each}
      </div>
      <input class="cq-input dg-search" type="search" placeholder="Search the log" aria-label="Search the log" bind:value={diag.q} />
    </div>
    <div class="dg-entries" bind:this={log}>
      {#each entries as e (e.seq)}
        {@const isOpen = open === e.seq}
        {@const more = fields(e).length > 0 || !!e.detail}
        <div class="dg-entry {isOpen ? 'is-open' : ''}">
          {#if more}
            <button type="button" class="dg-erow" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => (open = isOpen ? null : e.seq)}>
              <span class="dg-time">{when(e.time)}</span>
              <span class="dg-lvl is-{e.level}"><i></i>{LEVEL_NAMES[e.level] ?? e.level}</span>
              <span class="dg-msg">{said(e.message)}<span>{e.area}</span></span>
              <span class="dg-chev" aria-hidden="true"></span>
            </button>
          {:else}
            <div class="dg-erow is-plain">
              <span class="dg-time">{when(e.time)}</span>
              <span class="dg-lvl is-{e.level}"><i></i>{LEVEL_NAMES[e.level] ?? e.level}</span>
              <span class="dg-msg">{said(e.message)}<span>{e.area}</span></span>
            </div>
          {/if}
          {#if isOpen && more}
            <div class="dg-detail">
              {#if fields(e).length}
                <div class="dg-fields">
                  {#each fields(e) as [k, v] (k)}<span><b>{k}</b>{v}</span>{/each}
                </div>
              {/if}
              {#if e.detail}<pre class="dg-trace">{e.detail}</pre>{/if}
              {#if (e.album != null && e.library != null) || goesOn(e.job)}
                <div class="cq-row" style="gap: 8px;">
                  {#if e.album != null && e.library != null}<button type="button" class="cq-btn cq-btn--quiet dg-small" onclick={() => showAlbum(e)}>Open the album</button>{/if}
                  {#if goesOn(e.job)}<button type="button" class="cq-btn cq-btn--quiet dg-small" onclick={() => e.job != null && showJob(e.job)}>Open Jobs</button>{/if}
                </div>
              {/if}
            </div>
          {/if}
        </div>
      {:else}
        <div class="cq-stack" style="gap: 10px; margin: 12px 4px;">
          {#if diag.loaded && !diag.noLog}
            <p class="cq-hint" style="margin: 0;">{diag.q.trim() ? 'Nothing in the log matches.' : 'Nothing at these levels yet.'}</p>
          {:else}
            <NotRead failed={diag.noLog} again={() => ((diag.noLog = false), loadLog())} />
          {/if}
        </div>
      {/each}
    </div>
    {#if diag.more}
      <button type="button" class="cq-btn cq-btn--ghost" style="align-self: flex-start;" onclick={() => loadLog(true)}>Show older</button>
    {/if}
  </section>
</div>

{#if sheet}
  <button type="button" class="cq-scrim" aria-label="Close" onclick={() => (sheet = false)}></button>
  <div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="dg-title" tabindex="-1" style="outline: none;" use:onTop={() => (sheet = false)}>
    <div class="cq-row" style="justify-content: space-between; flex-wrap: nowrap; align-items: flex-start;">
      <h2 class="cq-h2" id="dg-title" style="margin: 0;">Download diagnostics</h2>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (sheet = false)}>Close</button>
    </div>
    <p class="cq-sub" style="margin: 0;">A zip to keep or send when asking for help. Nothing leaves this server unless you send it.</p>
    <p class="dg-label">In it</p>
    <ul class="dg-list">
      <li>The log of the last 14 days</li>
      <li>The versions of the curator and what it runs on</li>
      <li>The settings, with keys only as set or not set</li>
      <li>Each library’s mode and counts, by number</li>
      <li>The last 200 jobs and how they went, without their albums</li>
      <li>The plugins and the status above</li>
    </ul>
    <p class="dg-label">Not in it</p>
    <ul class="dg-list">
      <li>Names of artists, albums, tracks, files or folders, and tags</li>
      <li>Keys, tokens, passwords, addresses</li>
    </ul>
    <div class="cq-row" style="gap: 10px;">
      <a class="cq-btn cq-btn--primary" href="/api/diagnostics/zip" download onclick={() => setTimeout(() => (sheet = false), 300)}>Download{diag.status?.log?.bytes ? ` · log ${size(Number(diag.status.log.bytes))} before zipping` : ''}</a>
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => (sheet = false)}>Cancel</button>
    </div>
  </div>
{/if}

<style>
  .dg-card { gap: 14px; }
  .dg-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px 16px; }
  .dg-head .cq-h2 { margin: 0; }
  .dg-head .cq-hint { margin: 4px 0 0; }
  .dg-label { margin: 0; font: 600 12px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
  .dg-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--accent-lms); }
  .dg-dot.is-warn { background: var(--accent-warn); }
  .dg-dot.is-off { background: transparent; box-shadow: inset 0 0 0 2px var(--ink-quiet); }
  .dg-status { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 28px; }
  .dg-block { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .dg-srow { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 2px 10px; align-items: center; padding: 8px 12px; border-radius: 10px; background: var(--fill); font-size: 14px; }
  .dg-srow strong { min-width: 0; overflow-wrap: anywhere; }
  .dg-srow__val { font: 600 13px var(--font-mono); color: var(--ink-muted); text-align: right; }
  .dg-srow__note { grid-column: 2 / -1; color: var(--ink-quiet); font-size: 13px; overflow-wrap: anywhere; }
  .dg-srow.is-warn .dg-srow__val { color: var(--accent-warn); }
  .dg-toggle { position: relative; width: 48px; height: 28px; flex: none; border-radius: 14px; border: 0; background: var(--track); cursor: pointer; }
  .dg-toggle::after { content: ''; position: absolute; top: 3px; left: 3px; width: 22px; height: 22px; border-radius: 50%; background: var(--ink-muted); transition: transform var(--dur-press) var(--ease); }
  .dg-toggle.is-on { background: var(--accent-lms); }
  .dg-toggle.is-on::after { transform: translateX(20px); background: #0c1418; }
  .dg-toggle:disabled { opacity: 0.6; cursor: default; }
  .dg-until { font: 600 13px var(--font-mono); color: var(--accent-lms); }
  .dg-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 12px; }
  .dg-search { flex: 1 1 220px; min-width: 0; }
  .dg-live { display: inline-flex; align-items: center; gap: 8px; font-size: 14px; color: var(--ink-muted); }
  .dg-entries { display: flex; flex-direction: column; border-top: 1px solid var(--line); }
  .dg-entry { border-bottom: 1px solid var(--line); }
  .dg-erow.is-plain { cursor: default; }
  .dg-erow { display: grid; grid-template-columns: 6.6em 5.6em minmax(0, 1fr) auto; gap: 4px 12px; align-items: baseline; width: 100%; padding: 10px 4px; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .dg-time { font: 600 13px var(--font-mono); color: var(--ink-quiet); }
  .dg-lvl { justify-self: start; display: inline-flex; align-items: center; gap: 6px; font: 700 11px var(--font-mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--ink-muted); }
  .dg-lvl i { width: 9px; height: 9px; border-radius: 50%; display: block; background: var(--ink-quiet); }
  .dg-lvl.is-error, .dg-lvl.is-warning { color: var(--accent-warn); }
  .dg-lvl.is-error i { background: var(--accent-warn); }
  .dg-lvl.is-warning i { background: transparent; box-shadow: inset 0 0 0 2px var(--accent-warn); }
  .dg-lvl.is-debug i { background: transparent; box-shadow: inset 0 0 0 2px var(--ink-quiet); }
  .dg-msg { display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: 15px; overflow-wrap: anywhere; }
  .dg-msg span { font-size: 13px; color: var(--ink-quiet); }
  .dg-chev { width: 8px; height: 8px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); margin: 0 6px; align-self: center; }
  .dg-entry.is-open .dg-chev { transform: rotate(225deg); }
  .dg-detail { display: flex; flex-direction: column; gap: 10px; margin: 0 4px 14px calc(12.2em + 24px); padding: 12px 14px; border-radius: 12px; background: var(--fill); }
  .dg-fields { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 14px; color: var(--ink-body); }
  .dg-fields b { font: 600 13px var(--font-mono); color: var(--ink-muted); margin-right: 6px; }
  .dg-trace { margin: 0; padding: 10px 12px; border-radius: 10px; background: rgba(8, 12, 16, 0.5); font: 13px/1.5 var(--font-mono); color: var(--ink-muted); white-space: pre-wrap; overflow-wrap: anywhere; }
  .dg-small { min-height: 36px; padding: 0 12px; font-size: 14px; }
  .dg-list { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 4px; color: var(--ink-body); font-size: 15px; }
  @media (hover: hover) {
    button.dg-erow:hover { background: var(--fill); }
  }
  @media (max-width: 1100px) {
    .dg-status { grid-template-columns: minmax(0, 1fr); }
  }
  @media (max-width: 760px) {
    .dg-erow { grid-template-columns: auto minmax(0, 1fr) auto; }
    .dg-time { grid-column: 1; grid-row: 1; }
    .dg-lvl { grid-column: 2; grid-row: 1; }
    .dg-msg { grid-column: 1 / 3; grid-row: 2; }
    .dg-chev { grid-column: 3; grid-row: 1 / 3; }
    .dg-detail { margin-left: 4px; }
  }
</style>
