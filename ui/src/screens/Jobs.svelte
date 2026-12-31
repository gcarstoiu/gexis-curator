<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The Jobs page as one timeline of groups (rc.11 findings, option A on the canvas page
     "rc.11 findings", version 151; the timeline itself from rc.10's option A, version 147):
     one group for each thing started, by a person or by a watched folder, with every job it
     took. What runs now, what waits, then what finished today, yesterday and earlier, newest
     first. A group opens one report for all its jobs, then its jobs, each of which opens its
     own: an apply's (Phase 6), a match's (Phase 8, M11), and for the other jobs what their
     units came to. -->
<script>
  import { tick, untrack } from 'svelte';
  import { isOk } from '../lib/api.js';
  import ConfirmSheet from './shared/ConfirmSheet.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say, failed } from '../lib/toast.svelte.js';
  import { lib, shownLibrary, showLibrary, identifyIn, pokeJobs } from '../lib/library.svelte.js';
  import { undo, loadUndo, undoJob, jobReport, albumName, OWNER, stayedTiles } from '../lib/applying.svelte.js';
  import {
    jobsView, jobGroups, groupTitle, groupLine, groupStamp, groupTroubled, chain, cancelGroup,
    jobName, liveLine, nowLine, outcome, troubled, canCancel, act, day, stamp, pct, watchLine,
    whose, pressed, asksToWait, clock,
  } from '../lib/jobs.svelte.js';
  import { startedOf } from '../lib/jobNames.js';
  import { carriedTiles, carriedLine } from '../lib/moving.svelte.js';
  import { change } from './home/home.js';
  import { actionOf, runOfJob } from '../lib/runs.svelte.js';
  import RunCame from './shared/RunCame.svelte';
  import ListWait from './shared/ListWait.svelte';
  import HealthCame from './shared/HealthCame.svelte';

  /** @typedef {import('../lib/library.svelte.js').Job} Job */
  /** @typedef {import('../lib/jobs.svelte.js').Group} Group */
  /** @typedef {import('../lib/applying.svelte.js').Unit} Unit */

  const groups = $derived(jobGroups());
  // Albums asked for that wait for what another action found to be written (rc.21 findings).
  // Only what runs and what waits to run (decision 0081): what was written is in each
  // album's Changes, in Library, with Undo.
  const sections = $derived(
    [
      { id: 'now', label: 'Now', items: groups.live },
      { id: 'next', label: 'Up next', items: groups.waiting },
    ].filter((s) => s.items.length),
  );
  /** When a finished group ended, in words. @param {Group} g */
  const endedSays = (g) => ({ today: 'at', yesterday: 'yesterday at', earlier: 'on' })[day(g.end)] + ' ' + groupStamp(g);
  const everyGroup = $derived([...groups.live, ...groups.waiting]);
  const watching = $derived(watchLine());

  // One group open at a time, and within it one of its jobs' own reports.
  let open = $state(/** @type {number | null} */ (null));
  let step = $state(/** @type {number | null} */ (null));
  /** @param {number} id */
  function toggle(id) {
    open = open === id ? null : id;
    step = null;
  }
  // The drop-down's Report opens the page at that group's report.
  $effect(() => {
    const focus = jobsView.focus;
    if (focus === null) return;
    untrack(async () => {
      jobsView.focus = null;
      const group = everyGroup.find((g) => g.id === focus || g.jobs.some((j) => j.id === focus));
      if (!group) return;
      open = group.id;
      step = null;
      await tick();
      document.getElementById(`job-${group.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });

  // What each unit of the open group's jobs returned: their reports' lists.
  /** @type {Record<number, Unit[]>} */
  let units = $state.raw({});
  /** What went with a copy's or a move's albums, and why others didn't go. @type {Record<number, Awaited<ReturnType<typeof jobReport>>>} */
  let reports = $state.raw({});
  /** How far each job was when its report was read, and when: one that runs is read again as it goes on. @type {Map<number, { done: number, at: number }>} */
  const asked = new Map();
  const AGAIN = 5000;
  /** A copy or a move of albums into the library. @param {Job} j */
  const carries = (j) => j.kind === 'apply' && !j.params?.quarantine && !!(j.params?.copies || j.params?.moves);
  const opened = $derived(open === null ? null : (everyGroup.find((g) => g.id === open) ?? null));
  $effect(() => {
    const g = opened;
    if (!g) return;
    for (const j of g.jobs) {
      if (!(['apply', 'undo', 'match'].includes(j.kind) || j.units.failed > 0)) continue;
      const done = j.units.done + j.units.failed;
      const before = asked.get(j.id);
      if (before && (before.done === done || Date.now() - before.at < AGAIN)) continue;
      asked.set(j.id, { done, at: Date.now() });
      const id = j.id;
      jobReport(id).then((found) => {
        units = { ...units, [id]: found.units };
        reports = { ...reports, [id]: found };
      });
    }
  });
  $effect(() => {
    if (groups.done.some((g) => g.jobs.some((j) => j.kind === 'apply'))) untrack(loadUndo);
  });

  const plural = (/** @type {number} */ x) => `${x.toLocaleString('en-GB')} ${x === 1 ? 'album' : 'albums'}`;
  /** @param {number} id @param {string} state */
  const count = (id, state) => (units[id] ?? []).filter((u) => u.result?.state === state).length;
  /** @param {number} id */
  const failedUnits = (id) => (units[id] ?? []).filter((u) => u.state === 'failed');

  /** Open Library or Identify on a job's own library: a watched folder's albums are its own. @param {Job} j @param {'library' | 'identify'} page */
  function openFor(j, page) {
    const id = Number(String(j.library).split(':')[0]);
    const of = lib.libraries.find((l) => l.id === id);
    if (of && (of.source_for ?? id) !== shownLibrary()?.id) showLibrary(id);
    if (of) identifyIn.id = id;
    go(page);
  }

  // Why albums weren't copied, moved or written, by the word the service gives (jobs.WHY).
  const WHY = /** @type {Record<string, [string, string]>} */ ({
    there: ['is in the library already', 'are in the library already, from another folder'],
    changed: ['has a file that changed since it was identified', 'have a file that changed since they were identified'],
    gone: ['has a file that is gone', 'have a file that is gone'],
    names: ['can’t be named by the library’s pattern', 'can’t be named by the library’s pattern'],
    name: ['has a file beside its tracks whose name can’t be read', 'have a file beside their tracks whose name can’t be read'],
    file: ['has a file that can’t be written', 'have a file that can’t be written'],
    disk: ['has a file the disk failed for', 'have a file the disk failed for'],
    room: ['had no room left on the disk', 'had no room left on the disk'],
    service: ['waited for a service that didn’t answer', 'waited for a service that didn’t answer'],
    other: ['wasn’t, for another reason', 'weren’t, for another reason'],
  });
  /** @param {Unit} u */
  function written(u) {
    const r = u.result ?? {};
    const files = `${r.written || r.renamed || 0} ${(r.written || r.renamed) === 1 ? 'file' : 'files'}`;
    if (r.cover_only) return [files, 'the new cover embedded', r.cover ? `${r.cover} saved` : ''].filter(Boolean).join(' · ');
    const where = r.to && r.to !== r.from ? `now in /${r.to}/` : 'tags only';
    const cover = r.cover ? 'cover saved' : r.cover_note ? r.cover_note.replace(/\.$/, '') : '';
    return [files, where, cover].filter(Boolean).join(' · ');
  }

  /** Files another user put there, the curator's since. @param {number} n */
  const ownerTile = (n) => (n ? [{ num: n, label: n === 1 ? 'file changed owner' : 'files changed owner', hint: OWNER }] : []);

  /**
   * A job's report, from what its units came to: a lead, its figures, and the jobs that
   * wrote nothing or more say so first.
   * @param {Job} j
   * @returns {{ lead: string, tiles: { num: number, label: string, hint?: string, warn?: boolean }[] }}
   */
  function summary(j) {
    const o = j.outcomes ?? {};
    const sofar = j.state === 'running' || j.state === 'paused' ? 'So far. ' : '';
    const failed = j.units.failed ? [{ num: j.units.failed, label: 'failed', hint: 'listed below, with why', warn: true }] : [];
    if (j.kind === 'scan' && j.params?.listing) return { lead: 'Looking through the library’s folders; nothing written.', tiles: [{ num: j.found ?? 0, label: 'folders found so far' }] };
    if (j.kind === 'scan') return { lead: `${sofar}Every file read; nothing written.`, tiles: [{ num: j.units.done, label: j.units.done === 1 ? 'album read' : 'albums read' }, ...failed] };
    if (j.kind === 'undo') {
      return {
        lead: 'Albums put back as they were before they were written.',
        tiles: [{ num: o.undone ?? 0, label: 'put back' }, ...(o['partly undone'] ? [{ num: o['partly undone'], label: 'put back in part', hint: 'a file changed since was left as it is', warn: true }] : []), ...(o['not undone'] ? [{ num: o['not undone'], label: 'not put back', hint: 'they stay as they were written', warn: true }] : []), ...failed],
      };
    }
    if (j.kind === 'artist-files') return { lead: change(j)?.title ?? '', tiles: [{ num: (o.written ?? 0) + (o.removed ?? 0) + (o.undone ?? 0), label: ['remove', 'undo'].includes(j.params?.action) ? 'artists put back' : 'artists written' }, ...(o.refused ? [{ num: o.refused, label: 'refused', warn: true }] : []), ...failed] };
    if (j.kind === 'edit') return { lead: `${sofar}${change(j)?.meta ?? ''}`, tiles: [{ num: o.edited ?? 0, label: 'written next' }, ...failed] };
    if (j.kind === 'models') return { lead: j.units.failed ? 'Some files couldn’t be downloaded.' : 'The mood and style models are downloaded.', tiles: failed };
    return { lead: outcome(j), tiles: failed };
  }

  /** Whether an album it couldn't write couldn't be put back whole either. @param {Job | undefined} j */
  const halfWritten = (j) => !!j && (units[j.id] ?? []).some((u) => u.result?.part);

  /**
   * A group's own report, for a match and the apply of its sure matches (with a watched
   * folder's check before them): what they came to together.
   * @param {Group} g
   */
  function together(g) {
    const c = chain(g);
    const sofar = g.state !== 'done' ? 'So far. ' : '';
    const folder = g.watched?.folder ?? '';
    // The sure ones are written as soon as the last folder is identified, as the profile says.
    const writes = !!c.match?.params?.apply && !['finished', 'cancelled'].includes(c.match.state);
    const sure = c.apply ? (g.watched ? ` Those with a match were tagged and moved into ${c.into}.` : ' Those with a match had their tags written when it ended, as the library’s profile says.') : writes ? ' Those with a match are written when it ends. Pause it to look at them first.' : c.waiting ? ' Those with a match wait in Identify for Use.' : '';
    const lead = g.watched
      ? `${sofar}New albums in ${folder}, checked and identified on MusicBrainz.${sure}${c.review || c.retry || c.notApplied || c.waiting ? ` The others stay in ${folder}.` : ''}`
      : `${sofar}Folders identified on MusicBrainz.${sure} Nothing else is written until you use a release.`;
    /** @type {{ num: number, label: string, hint?: string, warn?: boolean }[]} */
    const tiles = [
      g.watched ? { num: c.came, label: 'came in' } : { num: c.matched, label: 'identified' },
      ...(c.apply ? [{ num: c.written, label: g.watched ? `moved into ${c.into}` : 'written', hint: g.watched ? 'tags, covers and names' : 'their tags' }] : []),
      ...(c.waiting ? [{ num: c.waiting, label: 'with a match, in Identify', hint: writes ? 'written when it ends' : 'written when you use them' }] : []),
      { num: c.review, label: 'to pick a release', hint: 'no candidate sure enough' },
      ...(!g.watched && c.current ? [{ num: c.current, label: 'already up to date' }] : []),
      ...(c.retry ? [{ num: c.retry, label: 'to try again', hint: 'no answer; tried again in the next match', warn: true }] : []),
      ...(c.notApplied ? [{ num: c.notApplied, label: 'not written', hint: halfWritten(c.apply) ? 'listed below, with why' : 'nothing written to them', warn: true }] : []),
    ];
    const done = (/** @type {Job | undefined} */ j) => (j ? (units[j.id] ?? []) : []);
    return {
      c,
      lead,
      tiles,
      moved: g.watched ? done(c.apply).filter((u) => u.result?.state === 'applied') : [],
      notApplied: done(c.apply).filter((u) => u.state === 'failed' || u.result?.state === 'not applied'),
      review: done(c.match).filter((u) => u.result?.state === 'review'),
      retry: done(c.match).filter((u) => u.state === 'failed'),
    };
  }

  /** The job whose own report is the group's: a check's, or the only job's; none for a match and its apply. @param {Group} g */
  const reportOf = (g) => g.jobs.find(carries) ?? (g.jobs.length === 1 ? g.root : chain(g).match ? null : g.root.kind === 'report' ? (g.jobs.find((j) => j.kind === 'scan') ?? g.root) : g.root);
  /** Whether one of a group's jobs opens a report of its own under it. @param {Job} j @param {Group} g */
  const ownReport = (j, g) => j !== reportOf(g) && (['match', 'apply', 'undo'].includes(j.kind) || j.units.failed > 0);
  /** An album by its tags, else by its folder. @param {Unit} u */
  const titled = (u) => u.name ?? albumName(u.subject);

  /** The latest check's report, which only the latest check can open. @param {Job} j */
  const latestScan = (j) => j.kind === 'scan' && j.library === String(shownLibrary()?.id) && lib.jobs.find((x) => x.kind === 'scan' && x.library === j.library)?.id === j.id;
  const found = $derived((lib.report?.sections ?? []).filter((s) => s.findings.length).map((s) => ({ title: s.title, n: new Set(s.findings.map((f) => f.album)).size })));

  // Putting back asks first, saying what changes (George, 16 December 2026).
  /** @typedef {{ job: Job, folder?: string, label?: string }} Back */
  let back = $state(/** @type {Back | null} */ (null));
  /** @param {Job} job @param {string} [folder] @param {string} [label] */
  const askBack = (job, folder, label) => (back = { job, folder, label });
  const backAt = (/** @type {Job} */ j) => new Date(j.started ?? j.created).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  const backHow = $derived(back ? (back.folder ? (back.label ?? albumName(back.folder)) : plural(undo.jobs[back.job.id]?.albums ?? count(back.job.id, 'applied'))) : '');

  /** @param {Job} j @param {string} [folder] @param {string} [label] */
  async function undoApply(j, folder, label) {
    const at = backAt(j);
    const result = await undoJob(j.id, folder);
    if (!isOk(result.status)) {
      failed(result, folder ? `${label ?? albumName(folder)} wasn’t put back` : 'Nothing was put back');
      return;
    }
    const n = undo.jobs[j.id]?.albums ?? count(j.id, 'applied');
    // One album goes back to its tags; several go back to theirs (rc.15 walk).
    const what = folder ? `${label ?? albumName(folder)} goes back to its tags, cover and names` : n === 1 ? `${plural(n)} goes back to its tags, cover and names` : `${plural(n)} go back to their tags, covers and names`;
    say(`${startedOf(result.data.job)} · ${what} from before ${at}`);
  }

  /** A length of time as the job's services say it. @param {number} seconds */
  function span(seconds) {
    if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
    if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.round((seconds % 3600) / 60);
    return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
  }
  /** How often the limiter lets a request go to a service. @param {number} every */
  function pace(every) {
    if (every <= 0) return 'no limit';
    if (every < 1) return `${Math.round(1 / every)} a second`;
    if (every === 1) return '1 a second';
    return `1 every ${Number.isInteger(every) ? every : every.toFixed(1)} s`;
  }
  /** Each outside service a running match or apply asks, with its pace (Phase 8). @param {Job} j */
  const services = (j) =>
    (j.services ?? []).map((s) => ({
      name: s.name,
      done: s.done,
      left: s.left ?? '–',
      pace: j.state === 'paused' ? 'paused' : s.until ? `asks to wait until ${clock(s.until)}` : s.busy ? (s.every >= 1 ? `busy · retry every ${Math.round(s.every)} s` : 'busy') : s.waiting ? 'waiting for an answer' : pace(s.every),
      paceCls: j.state !== 'paused' && (s.busy || s.waiting) ? 'cq-warn' : '',
      time: j.state === 'paused' ? '–' : s.left === 0 ? 'done' : s.busy || s.waiting ? 'unknown' : s.seconds_left == null ? '–' : span(s.seconds_left),
    }));
  /** @param {Job} j */
  const slowed = (j) => (j.state === 'paused' ? [] : (j.services ?? []).filter((s) => s.busy && !s.until).map((s) => s.name));
  /** @param {Job} j */
  const dot = (j) => (j.state === 'running' ? 'is-run' : j.state === 'queued' || j.state === 'paused' ? 'is-wait' : troubled(j) ? 'is-warn' : 'is-ok');
  /** @param {Group} g */
  const groupDot = (g) => (g.state === 'live' ? (g.now?.state === 'running' ? 'is-run' : 'is-wait') : g.state === 'waiting' ? 'is-wait' : groupTroubled(g) ? 'is-warn' : 'is-ok');
</script>

{#snippet live(/** @type {Job} */ j, /** @type {boolean} */ isOpen)}
  <div class="jb-live">
    <div class="cq-bar {j.state === 'paused' ? 'cq-bar--idle' : slowed(j).length || asksToWait(j).length ? 'cq-bar--warn' : ''}" aria-hidden="true"><span style="width: {pct(j)}%;"></span></div>
    {#if j.state === 'running' && nowLine(j)}<span class="jb-live__now">{nowLine(j)}</span>{/if}
    {#if slowed(j).length}
      <div class="cq-banner" style="margin: 0;">
        <span class="cq-dot" aria-hidden="true"></span>
        <span>{slowed(j).join(' and ')} {slowed(j).length > 1 ? 'are' : 'is'} refusing requests as busy. The job sends nothing faster, waits, and tries again every 30 seconds at most. Albums it can’t finish are retried in the next pass, never marked as unmatched.</span>
      </div>
    {/if}
    {#if isOpen && services(j).length}
      <div class="cq-tablebox">
        <table class="cq-t" style="min-width: 600px;">
          <thead>
            <tr>
              <th scope="col" style="width: 24%;">Service</th>
              <th scope="col" style="width: 16%;">Done</th>
              <th scope="col" style="width: 16%;">Left</th>
              <th scope="col" style="width: 22%;">Pace</th>
              <th scope="col" style="width: 22%;">Time left</th>
            </tr>
          </thead>
          <tbody>
            {#each services(j) as s (s.name)}
              <tr>
                <td>{s.name}</td>
                <td><span class="cq-mono">{s.done}</span></td>
                <td><span class="cq-mono">{s.left}</span></td>
                <td><span class={s.paceCls}>{s.pace}</span></td>
                <td><span class="cq-mono">{s.time}</span></td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
    <div class="cq-row jb-acts">
      <button type="button" class="cq-btn cq-btn--quiet jb-small" disabled={pressed.ids.includes(j.id)} onclick={() => act(j, j.state === 'paused' ? 'resume' : 'pause')}>{j.state === 'paused' ? 'Resume' : 'Pause'}</button>
      {#if canCancel(j)}<button type="button" class="cq-btn cq-btn--ghost jb-small" disabled={pressed.ids.includes(j.id)} onclick={() => act(j, 'cancel')}>Cancel</button>{/if}
    </div>
  </div>
{/snippet}

{#snippet tiles(/** @type {{ num: number, label: string, hint?: string, warn?: boolean }[]} */ list)}
  <div class="jb-tiles">
    {#each list as t (t.label)}
      <div class="cq-tile jb-tile {t.warn ? 'is-warn' : ''}"><span class="cq-tile__num">{t.num.toLocaleString('en-GB')}</span><span class="cq-tile__label">{t.label}</span>{#if t.hint}<span class="cq-hint">{t.hint}</span>{/if}</div>
    {/each}
  </div>
{/snippet}

<!-- One job's own report. -->
{#snippet report(/** @type {Job} */ j)}
  {#if actionOf(j)}
    <!-- One of Library's actions, found and written in one go (0107). -->
    {#if j.kind === 'health'}<HealthCame run={runOfJob(j)} library={Number(String(j.library).split(':')[0])} />{:else}<RunCame run={runOfJob(j)} />{/if}
    <div class="cq-row jb-acts">
      {#if undo.jobs[j.id] && !['running', 'queued', 'paused'].includes(j.state)}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => askBack(j)}>Undo</button>{/if}
      <button type="button" class="cq-btn cq-btn--ghost" onclick={() => openFor(j, 'library')}>Open Library</button>
    </div>
  {:else if carries(j)}
    <!-- What goes with the albums' tracks, by kind, and why others didn't go (0104, 0105; design/screens/Copying.dc.html). -->
    {@const r = reports[j.id]}
    {@const verb = j.params?.moves ? 'moved' : 'copied'}
    {@const gone = (r?.units ?? []).filter((u) => u.result?.state === 'applied')}
    {@const not = (r?.units ?? []).filter((u) => u.state === 'failed' || u.result?.state === 'not applied')}
    {#if j.state === 'queued' && !gone.length}
      <p class="jb-lead">It waits for the job before it. Each album goes with everything its folder holds: covers, booklets, lyrics and the artist’s own picture.</p>
    {:else}
      <p class="jb-lead"><strong>{verb === 'copied' ? 'Copied' : 'Moved'}{j.state === 'finished' ? '' : ' so far'}.</strong> Everything an album’s folder holds goes with its tracks. These covers, booklets and pictures were in the old folder already: they are {verb} as they are, and none is looked for.</p>
      {#if r?.carried}{@render tiles([{ num: r.carried.albums, label: r.carried.albums === 1 ? 'album' : 'albums' }, ...carriedTiles(r.carried).filter((t) => t.num), ...stayedTiles(r, verb === 'copied'), ...ownerTile(r.carried.owners ?? 0)])}{:else}<p class="cq-hint" style="margin: 0;">Reading the report…</p>{/if}
    {/if}
    {#if not.length}
      <div class="jb-lines">
        <p class="jb-label">Not {verb}, and why</p>
        {#each r?.whys ?? [] as w (w.code)}
          <div class="jb-line"><strong>{plural(w.n)}</strong><span>{(WHY[w.code] ?? WHY.other)[w.n === 1 ? 0 : 1]}</span></div>
        {/each}
        <div class="cq-row jb-acts"><button type="button" class="cq-btn cq-btn--quiet jb-small" onclick={() => ((identifyIn.show = 'stuck'), openFor(j, 'identify'))}>See them in Identify</button></div>
      </div>
    {/if}
    {#if gone.length}
      <div class="jb-lines">
        <p class="jb-label">{verb}, the last first</p>
        {#each gone.slice(-30).reverse() as u (u.seq)}
          <div class="jb-line"><strong>{albumName(u.result?.to || u.subject)}</strong><span>{carriedLine(u.result)}</span>{#if undo.jobs[j.id] && j.state === 'finished'}<button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => askBack(j, u.subject, albumName(u.result?.to || u.subject))}>Undo</button>{/if}</div>
        {/each}
        {#if gone.length > 30}<p class="cq-hint" style="margin: 0;">And {(gone.length - 30).toLocaleString('en-GB')} before them, in Library. Each album’s Changes there can undo it.</p>{/if}
      </div>
    {/if}
  {:else if j.kind === 'apply'}
    {@const not = count(j.id, 'not applied') + failedUnits(j.id).length}
    {#if j.params?.cover_only}
      <!-- A cover chosen by hand, written at once (decision 0064). -->
      <p class="jb-lead">A cover chosen by hand, written into the album’s files and its cover file. Nothing else waiting for the album was written. The undo record keeps what each file had.</p>
      {@render tiles([
        { num: count(j.id, 'applied'), label: count(j.id, 'applied') === 1 ? 'album with its new cover' : 'albums with their new cover' },
        ...(not ? [{ num: not, label: 'not written', hint: 'listed below, with why', warn: true }] : []),
      ])}
    {:else}
      <p class="jb-lead">What was checked, written to the files: tags, covers and names. The undo record keeps what each file had.</p>
      {@render tiles([
        { num: count(j.id, 'applied'), label: `${count(j.id, 'applied') === 1 ? 'album' : 'albums'} written`, hint: 'tags, covers and names' },
        { num: not, label: 'not written', hint: halfWritten(j) ? 'listed below, with why' : j.params?.tags_only ? 'nothing written to them; they stay in Identify' : 'nothing written to them; they wait on Library', warn: not > 0 },
        { num: (units[j.id] ?? []).filter((u) => u.result?.cover).length, label: 'covers saved' },
        ...ownerTile((units[j.id] ?? []).reduce((n, u) => n + (u.result?.owners ?? 0), 0)),
      ])}
    {/if}
    {#if not}
      <div class="jb-lines">
        <p class="jb-label">Not written, and why</p>
        {#each (units[j.id] ?? []).filter((u) => u.result?.state !== 'applied') as u (u.seq)}
          <div class="jb-line"><strong>{albumName(u.subject)}</strong><span>{u.result?.reason ?? u.error ?? 'The worker stopped.'}</span></div>
        {/each}
      </div>
    {/if}
    <div class="jb-lines">
      <p class="jb-label">Written</p>
      {#each (units[j.id] ?? []).filter((u) => u.result?.state === 'applied') as u (u.seq)}
        <div class="jb-line">
          <strong>{albumName(u.result?.to || u.subject)}</strong>
          <span>{written(u)}</span>
          {#if undo.jobs[j.id] && count(j.id, 'applied') > 1}<button type="button" class="cq-btn cq-btn--ghost jb-small" onclick={() => askBack(j, u.subject, albumName(u.result?.to || u.subject))}>Undo</button>{/if}
        </div>
      {:else}
        <p class="cq-hint" style="margin: 0;">{units[j.id] ? 'No album was written.' : 'Reading the report…'}</p>
      {/each}
    </div>
    <div class="cq-row jb-acts">
      {#if undo.jobs[j.id]}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => askBack(j)}>Undo</button>{/if}
      {#if not}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => openFor(j, 'library')}>Open Library</button>{/if}
    </div>
    {#if undo.jobs[j.id]}{@const n = undo.jobs[j.id]?.albums ?? count(j.id, 'applied')}<p class="cq-hint" style="margin: 0;">Undo puts {n === 1 ? 'the album’s files' : `the ${plural(n)}’ files`} back as they were before this job: tags, covers and names. It asks first.</p>{/if}
  {:else if j.kind === 'match'}
    {@const skipped = failedUnits(j.id)}
    {@const writes = !!j.params?.apply}
    <p class="jb-lead">Folders identified on MusicBrainz. {writes ? 'Those with a match are written when it ends. Pause it to look at them first.' : 'Nothing is written until you use a release in Identify.'}</p>
    {@render tiles([
      { num: count(j.id, 'sure') + count(j.id, 'picked'), label: 'with a match, in Identify', hint: writes ? 'written when it ends' : 'written when you use them' },
      { num: count(j.id, 'review'), label: 'to pick a release', hint: 'no candidate sure enough' },
      { num: count(j.id, 'up to date'), label: 'already up to date' },
      ...(skipped.length ? [{ num: skipped.length, label: 'no answer', hint: 'tried again in the next match', warn: true }] : []),
    ])}
    {#if skipped.length}
      <div class="jb-lines">
        <p class="jb-label">No answer, and why</p>
        {#each skipped.slice(0, 50) as u (u.seq)}
          <div class="jb-line"><strong>{titled(u)}</strong><span>{u.error ?? 'An outside service didn’t answer'}. Tried again in the next match.</span></div>
        {/each}
        {#if skipped.length > 50}<p class="cq-hint" style="margin: 0;">And {skipped.length - 50} more, tried again in the next match too.</p>{/if}
      </div>
    {/if}
    <div class="cq-row jb-acts">
      <button type="button" class="cq-btn cq-btn--quiet" onclick={() => openFor(j, 'identify')}>Open Identify</button>
    </div>
  {:else}
    {@const r = summary(j)}
    {@const fails = failedUnits(j.id)}
    <p class="jb-lead">{r.lead}</p>
    {#if r.tiles.length}{@render tiles(r.tiles)}{/if}
    {#if latestScan(j) && found.length}
      <div class="jb-lines">
        <p class="jb-label">The health report found</p>
        {#each found as s (s.title)}
          <div class="jb-line"><strong>{s.title}</strong><span>{s.n}</span></div>
        {/each}
      </div>
    {/if}
    {#if fails.length}
      <div class="jb-lines">
        <p class="jb-label">Failed, and why</p>
        {#each fails.slice(0, 50) as u (u.seq)}
          <div class="jb-line"><strong>{j.kind === 'artists' || j.kind === 'artist-files' || j.kind === 'models' || j.kind === 'report' ? u.subject : albumName(u.subject)}</strong><span>{u.error ?? 'The worker stopped.'}</span></div>
        {/each}
        {#if fails.length > 50}<p class="cq-hint" style="margin: 0;">And {fails.length - 50} more.</p>{/if}
      </div>
    {/if}
    <div class="cq-row jb-acts">
      {#if latestScan(j) && j.state === 'finished'}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('health')}>Open the health report</button>{/if}
      {#if j.kind === 'edit' && j.outcomes?.edited}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => openFor(j, 'library')}>Open Library</button>{/if}
    </div>
  {/if}
{/snippet}

<!-- A match and the apply of its sure matches, with a watched folder's check: one report. -->
{#snippet chained(/** @type {Group} */ g)}
  {@const t = together(g)}
  {@const anchor = t.c.match ?? t.c.apply ?? g.root}
  <p class="jb-lead">{t.lead}</p>
  {@render tiles(t.tiles)}
  {#if t.moved.length}
    <div class="jb-lines">
      <p class="jb-label">Moved into {t.c.into}</p>
      {#each t.moved.slice(0, 50) as u (u.seq)}
        <div class="jb-line"><strong>{albumName(u.result?.to || u.subject)}</strong><span>{u.result?.to ? `now in /${u.result.to}/` : written(u)}</span></div>
      {/each}
      {#if t.moved.length > 50}<p class="cq-hint" style="margin: 0;">And {t.moved.length - 50} more, listed in Write sure releases below.</p>{/if}
    </div>
  {/if}
  {#if t.review.length}
    <div class="jb-lines">
      <p class="jb-label">To pick a release, in Identify</p>
      {#each t.review.slice(0, 50) as u (u.seq)}
        <div class="jb-line"><strong>{titled(u)}</strong><span>no candidate sure enough</span></div>
      {/each}
      {#if t.review.length > 50}<p class="cq-hint" style="margin: 0;">And {t.review.length - 50} more, in Identify.</p>{/if}
    </div>
  {/if}
  {#if t.notApplied.length}
    <div class="jb-lines">
      <p class="jb-label">Not written, and why</p>
      {#each t.notApplied as u (u.seq)}
        <div class="jb-line"><strong>{albumName(u.subject)}</strong><span>{u.result?.reason ?? u.error ?? 'The worker stopped.'}</span></div>
      {/each}
    </div>
  {/if}
  {#if t.retry.length}
    <div class="jb-lines">
      <p class="jb-label">No answer, and why</p>
      {#each t.retry.slice(0, 50) as u (u.seq)}
        <div class="jb-line"><strong>{titled(u)}</strong><span>{u.error ?? 'An outside service didn’t answer'}. Tried again in the next match.</span></div>
      {/each}
      {#if t.retry.length > 50}<p class="cq-hint" style="margin: 0;">And {t.retry.length - 50} more, tried again in the next match too.</p>{/if}
    </div>
  {/if}
  <div class="cq-row jb-acts">
    {#if t.c.review || t.c.waiting || t.c.notApplied}<button type="button" class="cq-btn cq-btn--quiet" onclick={() => openFor(anchor, 'identify')}>Open Identify</button>{/if}
    {#if t.c.apply && undo.jobs[t.c.apply.id]}<button type="button" class="cq-btn cq-btn--ghost" onclick={() => t.c.apply && askBack(t.c.apply)}>Undo</button>{/if}
  </div>
  {#if t.c.apply && undo.jobs[t.c.apply.id]}{@const n = undo.jobs[t.c.apply.id]?.albums ?? t.c.written}<p class="cq-hint" style="margin: 0;">Undo puts {n === 1 ? 'the album’s files' : `the ${plural(n)}’ files`} back as they were before they were written: tags, covers and names{g.watched ? `, in ${g.watched.folder}` : ''}. It asks first.</p>{/if}
{/snippet}

<div class="cq-page">
  <div class="cq-pagehead">
    <div style="min-width: 0;">
      <h1 class="cq-h1">Jobs</h1>
      <p class="cq-sub" style="margin: 4px 0 0;">What runs now, and what waits to run. What was written is in each album’s Changes, in Library, with Undo.</p>
    </div>
    {#if watching}
      <p class="jb-watch"><span class="jb-dot is-run"></span><span>Watching <span class="cq-path">{watching.folder}</span> {watching.every}</span></p>
    {/if}
  </div>

  {#if !lib.jobsLoaded}
    <ListWait what="list of jobs" path="/api/jobs" failed={lib.jobsAsked} again={pokeJobs} />
  {/if}
  {#if lib.jobsLoaded && !sections.length}
    <section class="cq-card">
      <h2 class="cq-h2">Nothing runs now</h2>
      <p class="cq-hint" style="margin: 0;">Checks, identifying, look-ups and writing show here while they run.{#if groups.done[0]}{' '}The last one, {groupTitle(groups.done[0])}, ended {endedSays(groups.done[0])}. What it wrote is in each album’s Changes, in Library.{/if}</p>
    </section>
  {/if}

  <section class="jb-tl" aria-label="Jobs">
    {#each sections as sec (sec.id)}
      <div class="jb-group">
        <p class="jb-label">{sec.label} <span class="cq-count cq-count--quiet">{sec.items.length}</span></p>
        <div class="cq-card jb-gcard">
          {#each sec.items as g (g.id)}
            {@const isOpen = open === g.id}
            {@const many = g.jobs.length > 1}
            {@const own = reportOf(g)}
            <div class="jb-item {isOpen ? 'is-open' : ''}" id="job-{g.id}">
              <button type="button" class="jb-row" aria-expanded={isOpen ? 'true' : 'false'} onclick={() => toggle(g.id)}>
                <span class="jb-dot {groupDot(g)}"></span>
                <span class="jb-row__main">
                  <span class="jb-row__title">{#if g.watched}{groupTitle(g)}<span class="jb-who">Watched folder</span>{:else}{@const who = g.root.kind === 'models' ? '' : whose(g.root.library)}{g.root.name?.act ?? groupTitle(g)} <i>{g.root.name?.what ?? ''}</i>{who ? ` · ${who}` : ''}{/if}</span>
                  <span class="jb-row__meta">{groupLine(g)}</span>
                  {#if many}
                    <span class="jb-steps">
                      {#each g.jobs as j (j.id)}<span class="jb-step {j.state === 'running' ? 'is-run' : ''}"><span class="jb-dot {dot(j)}"></span>{jobName(j, true)}</span>{/each}
                    </span>
                  {/if}
                </span>
                <span class="jb-row__time">{groupStamp(g)}</span>
                <span class="jb-chev" aria-hidden="true"></span>
              </button>

              {#if g.now && (g.now.state === 'running' || g.now.state === 'paused')}
                {@render live(g.now, isOpen)}
              {:else if g.state === 'waiting'}
                <div class="jb-live">
                  <div class="cq-row jb-acts">
                    {#if !many && g.root.kind === 'sound'}<button type="button" class="cq-btn cq-btn--ghost jb-small" disabled={pressed.ids.includes(g.root.id)} onclick={() => act(g.root, 'pause')}>Pause</button>{/if}
                    {#if g.jobs.some((j) => canCancel(j))}<button type="button" class="cq-btn cq-btn--ghost jb-small" disabled={g.jobs.some((j) => pressed.ids.includes(j.id))} onclick={() => cancelGroup(g)}>Cancel</button>{/if}
                  </div>
                </div>
              {/if}

              {#if isOpen}
                <div class="jb-report">
                  {#if own}
                    {@render report(own)}
                  {:else}
                    {@render chained(g)}
                  {/if}
                  {#if many}
                    <div class="jb-lines">
                      <p class="jb-label">Its jobs</p>
                      {#each g.jobs as j (j.id)}
                        {@const opens = ownReport(j, g)}
                        {@const stepOpen = step === j.id}
                        <div class="jb-stepitem {stepOpen ? 'is-open' : ''}">
                          {#if opens}
                            <button type="button" class="jb-stepline jb-stepline--btn" aria-expanded={stepOpen ? 'true' : 'false'} onclick={() => (step = stepOpen ? null : j.id)}>
                              <span class="jb-dot {dot(j)}"></span>
                              <span class="jb-stepline__main"><strong>{jobName(j, true)}</strong><span>{j.state === 'queued' || j.state === 'running' || j.state === 'paused' ? liveLine(j) : outcome(j)}</span></span>
                              <span class="jb-row__time">{stamp(j)}</span>
                              <span class="jb-chev" aria-hidden="true"></span>
                            </button>
                          {:else}
                            <div class="jb-stepline">
                              <span class="jb-dot {dot(j)}"></span>
                              <span class="jb-stepline__main"><strong>{jobName(j, true)}</strong><span>{j.state === 'queued' || j.state === 'running' || j.state === 'paused' ? liveLine(j) : j.kind === 'report' ? (j.state === 'finished' ? 'Written' : outcome(j)) : outcome(j)}</span></span>
                              <span class="jb-row__time">{stamp(j)}</span>
                            </div>
                          {/if}
                          {#if stepOpen}
                            <div class="jb-subreport">{@render report(j)}</div>
                          {/if}
                        </div>
                      {/each}
                    </div>
                  {/if}
                </div>
              {/if}
            </div>
          {/each}
        </div>
      </div>
    {/each}
  </section>
</div>

{#if back}
  <ConfirmSheet
    title={`Put back ${backHow}?`}
    lines={[back.job.params?.copies ? `${back.folder ? 'The copy is' : 'The copies are'} deleted from the library. ${back.folder ? 'The original stays where it is' : 'The originals stay where they are'}.` : `${back.folder ? 'Its files get' : 'Their files get'} back the tags, covers and names they had before ${backAt(back.job)}.`]}
    note={back.job.params?.copies ? 'A copy whose original isn’t there any more stays.' : 'A file changed since then is left as it is, and the report says which.'}
    confirm={`Put back ${backHow}`}
    go={async () => {
      if (back) await undoApply(back.job, back.folder, back.label);
    }}
    close={() => (back = null)}
  />
{/if}

<style>
  .jb-watch { display: flex; gap: 10px; align-items: center; margin: 0; padding: 10px 12px; border-radius: 12px; background: var(--fill); font-size: 14px; color: var(--ink-body); min-width: 0; overflow-wrap: anywhere; }
  .jb-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--ink-quiet); }
  .jb-dot.is-ok { background: var(--accent-lms); }
  .jb-dot.is-warn { background: var(--accent-warn); }
  .jb-dot.is-run { background: var(--accent-lms); box-shadow: 0 0 0 4px rgba(126, 214, 188, 0.18); }
  .jb-dot.is-wait { background: transparent; box-shadow: inset 0 0 0 2px var(--ink-quiet); }
  .jb-label { margin: 0; display: flex; align-items: center; gap: 10px; font: 600 12px var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-quiet); }
  .jb-tl { display: flex; flex-direction: column; gap: 22px; }
  .jb-group { display: flex; flex-direction: column; gap: 10px; }
  .jb-gcard { padding: 4px 20px; gap: 0; }
  .jb-item { border-bottom: 1px solid var(--line); scroll-margin-top: 72px; }
  .jb-item:last-child { border-bottom: 0; }
  .jb-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto auto; gap: 2px 14px; align-items: center; width: 100%; min-height: 60px; padding: 10px 0; border: 0; background: transparent; color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
  .jb-row__main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
  .jb-row__title { font-weight: 700; overflow-wrap: anywhere; }
  .jb-row__title i { font-style: normal; color: var(--accent-lms); }
  .jb-row__meta { font-size: 14px; color: var(--ink-muted); overflow-wrap: anywhere; }
  .jb-row__time { font: 600 13px var(--font-mono); color: var(--ink-quiet); white-space: nowrap; }
  .jb-chev { width: 8px; height: 8px; border-right: 2px solid var(--ink-quiet); border-bottom: 2px solid var(--ink-quiet); transform: rotate(45deg); margin: 0 6px 4px; }
  .jb-item.is-open > .jb-row .jb-chev, .jb-stepitem.is-open > .jb-stepline .jb-chev { transform: rotate(225deg); margin-bottom: -4px; }
  .jb-who { display: inline-block; margin-left: 8px; padding: 1px 8px; border-radius: var(--r-pill); background: var(--fill-raised); font: 600 12px var(--font-mono); letter-spacing: 0.04em; color: var(--ink-muted); vertical-align: 2px; }
  .jb-steps { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: 2px; }
  .jb-step { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--ink-muted); white-space: nowrap; }
  .jb-step + .jb-step::before { content: '›'; margin-right: 2px; color: var(--ink-quiet); font-size: 15px; }
  .jb-step .jb-dot { width: 8px; height: 8px; }
  .jb-step.is-run { color: var(--ink); font-weight: 700; }
  .jb-stepitem { display: flex; flex-direction: column; gap: 10px; }
  .jb-stepline { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 2px 12px; align-items: center; width: 100%; padding: 8px 12px; border: 0; border-radius: 10px; background: var(--fill); color: var(--ink); font: inherit; font-size: 14px; text-align: left; }
  .jb-stepline--btn { grid-template-columns: auto minmax(0, 1fr) auto auto; min-height: 44px; cursor: pointer; }
  .jb-stepline__main { display: flex; flex-wrap: wrap; gap: 2px 10px; min-width: 0; }
  .jb-stepline__main span { color: var(--ink-quiet); overflow-wrap: anywhere; }
  .jb-subreport { display: flex; flex-direction: column; gap: 14px; margin: 0 0 6px 12px; padding-left: 14px; border-left: 2px solid var(--line-strong); min-width: 0; }
  .jb-live { display: flex; flex-direction: column; gap: 8px; padding: 0 0 14px 24px; min-width: 0; }
  .jb-live__now { font-size: 14px; color: var(--ink-quiet); overflow-wrap: anywhere; }
  .jb-acts { gap: 8px; }
  .jb-small { min-height: 36px; padding: 0 12px; font-size: 14px; }
  .jb-report { display: flex; flex-direction: column; gap: 14px; padding: 4px 0 18px 24px; min-width: 0; }
  .jb-lead { margin: 0; font-size: 15px; color: var(--ink-body); }
  .jb-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
  .jb-tile { padding: 12px 14px; gap: 2px; }
  .jb-tile .cq-tile__num { font-size: 22px; }
  .jb-tile .cq-tile__label { font-size: 14px; }
  .jb-tile .cq-hint { font-size: 13px; }
  .jb-tile.is-warn .cq-tile__num { color: var(--accent-warn); }
  .jb-lines { display: flex; flex-direction: column; gap: 6px; }
  .jb-line { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; justify-content: space-between; padding: 8px 12px; border-radius: 10px; background: var(--fill); font-size: 14px; }
  .jb-line strong { min-width: 0; overflow-wrap: anywhere; }
  .jb-line span { color: var(--ink-quiet); overflow-wrap: anywhere; }
  @media (hover: hover) {
    .jb-stepline--btn:hover { background: var(--fill-raised); }
  }
  @media (max-width: 760px) {
    .jb-gcard { padding: 4px 16px; }
    .jb-live, .jb-report { padding-left: 0; }
    .jb-subreport { margin-left: 4px; padding-left: 12px; }
    .jb-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .jb-row { grid-template-columns: auto minmax(0, 1fr) auto; }
    .jb-row > .jb-dot { grid-row: 1; align-self: start; margin-top: 6px; }
    .jb-row__main { grid-column: 2; grid-row: 1; }
    .jb-row__time { grid-column: 2; grid-row: 2; }
    .jb-row > .jb-chev { grid-column: 3; grid-row: 1; }
  }
</style>
