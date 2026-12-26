<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Home, Identify and Library while a library's files are loaded for the first time (decision
     0093; Find25.dc.html): how far it is, and nothing else. -->
<script>
  import { stillLoading, current, changeCheck } from '../../lib/library.svelte.js';
  import { left } from '../../lib/jobs.svelte.js';

  /** @type {{ title: string }} */
  let { title } = $props();
  const now = $derived(stillLoading());
  const n = (/** @type {number} */ x) => x.toLocaleString('en-GB');
  const report = $derived(!!now && !now.finding && now.read >= now.total);
  const far = $derived.by(() => {
    if (!now) return '';
    if (now.finding) return now.found ? `${n(now.found)} ${now.found === 1 ? 'folder' : 'folders'} found so far` : 'looking for its folders';
    if (report) return `${n(now.total)} ${now.total === 1 ? 'folder' : 'folders'} read`;
    return `${n(now.read)} of ${n(now.total)} folders read`;
  });
  const wrong = $derived(now?.wrong ?? 0);
  const says = $derived(
    !now
      ? ''
      : now.paused
        ? 'It carries on from the next folder.'
        : now.finding
          ? 'First its folders are found, then every file in them is read. Nothing is changed.'
          : report
            ? 'Its health report is being written. Nothing is changed.'
            : 'Each file is read, its first seconds are played and its end is looked for. Nothing is changed. You can close the page: loading carries on.',
  );
  let busy = $state(false);
  async function resume() {
    busy = true;
    await changeCheck('resume');
    busy = false;
  }
</script>

<div class="cq-page" style="max-width: none;">
  <h1 class="cq-h1">{title}</h1>
  {#if now}
    <section class="lo" role="status" aria-label="Loading {current()?.name ?? 'the library'}">
      <h2>Loading {current()?.name ?? 'the library'}{now.paused ? ' is paused' : ''}</h2>
      {#if now.finding && !now.paused}
        <div class="cq-finding" aria-hidden="true"><i></i></div>
      {:else}
        <div class="cq-bar {now.paused ? 'cq-bar--idle' : ''}" aria-hidden="true"><span style="width: {now.pct}%;"></span></div>
      {/if}
      <div class="lo-n"><span>{far}</span>{#if now.seconds != null && !now.paused}<span>{left(now.seconds)}</span>{/if}</div>
      <p>{says}</p>
      {#if wrong}<p class="cq-warn">{wrong === 1 ? 'One file doesn’t' : `${n(wrong)} files don’t`} play so far; {wrong === 1 ? 'it is' : 'they are'} listed in Identify, under Don’t play, once it has loaded.</p>{/if}
      {#if now.paused}<div><button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={resume}>Resume</button></div>{/if}
    </section>
  {/if}
</div>

<style>
  .lo {
    display: flex;
    flex-direction: column;
    gap: 16px;
    box-sizing: border-box;
    width: min(640px, 100%);
    margin: 48px auto 0;
    padding: 28px 30px;
    border-radius: var(--r-card);
    border: 1px solid rgba(126, 214, 188, 0.45);
    background: rgba(126, 214, 188, 0.07);
  }
  .lo h2 {
    margin: 0;
    font-size: 22px;
    overflow-wrap: anywhere;
  }
  .lo p {
    margin: 0;
    color: var(--ink-body);
  }
  .lo-n {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 4px 16px;
    font: 15px var(--font-mono);
    color: var(--ink-muted);
  }
  @media (max-width: 760px) {
    .lo {
      margin-top: 8px;
      padding: 22px 18px;
    }
  }
</style>
