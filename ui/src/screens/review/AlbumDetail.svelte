<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/AlbumDetail.dc.html: one album, its candidates and its files. -->
<script>
  import SectionLabel from '../../lib/ds/SectionLabel.svelte';

  /**
   * @type {{ view: {
   *   title: string, artist: string, meta: string, why: string, whyCls: string, note: string,
   *   busy: boolean, hasCands: boolean, candCount: number, hasRows: boolean, noRows: boolean, tracks: number, missing: number,
   *   cards: { title: string, artist: string, meta: string, dist: string, hasFrom: boolean, from: string, fp: string, order: string, orderCls: string, diffs: string, best: boolean, tie: boolean, sel: boolean, cls: string, pick: () => void }[],
   *   rows: { pos: string, moved: string, file: string, title: string, tagSays: string, tagCls: string, len: string, rel: string, fp: string, fpCls: string }[]
   * } }}
   */
  let { view: v } = $props();
</script>

<div class="cq-stack" style="font-family: var(--font-ui); color: var(--ink); min-width: 0; padding: 0;">
  <div style="display: flex; flex-direction: column; gap: 6px; min-width: 0;">
    <span class="cq-mono cq-quiet" style="font-size: 14px;">{v.meta}</span>
    <h1 class="cq-h1" style="overflow-wrap: anywhere;">{v.title}</h1>
    <p class="cq-sub" style="margin: 0;">{v.artist}</p>
    <span class="cq-chip {v.whyCls}" style="align-self: flex-start; margin-top: 4px;">{v.why}</span>
  </div>
  <p style="margin: 0; max-width: 76ch; color: var(--ink-body);">{v.note}</p>

  {#if v.busy}
    <div class="cq-banner" style="margin: 0;">
      <span class="cq-dot" aria-hidden="true"></span>
      <span>No candidates yet: an outside service didn’t answer. The album is tried again in the next match.</span>
    </div>
  {/if}

  {#if v.hasCands}
    <div class="cq-stack">
      <SectionLabel count={v.candCount}>Candidates</SectionLabel>
      <div class="cq-cands">
        {#each v.cards as c, i (i)}
          <button type="button" class="cq-cand {c.cls}" onclick={c.pick}>
            {#if c.best}<span class="cq-badge">Best fit</span>{/if}
            {#if c.tie}<span class="cq-tie">As close as the best</span>{/if}
            <span class="cq-cand__title">{c.title}</span>
            <span class="cq-quiet" style="font-size: 14px; overflow-wrap: anywhere;">{c.artist}</span>
            <span class="cq-mono cq-quiet" style="font-size: 13px;">{c.meta}</span>
            <span class="cq-cand__dist"
              >{c.dist} <span class="cq-quiet" style="font-family: var(--font-ui); font-size: 14px; font-weight: 400;">distance</span></span
            >
            <span class="cq-facts">
              {#if c.hasFrom}<span class="cq-quiet">From</span><span>{c.from}</span>{/if}
              <span class="cq-quiet">Fingerprints</span><span>{c.fp}</span>
              <span class="cq-quiet">Track order</span><span class={c.orderCls}>{c.order}</span>
              <span class="cq-quiet">Differs in</span><span>{c.diffs}</span>
            </span>
            <!-- On a phone the chosen candidate's files unfold under it (0069; canvas page "rc.15 findings"). -->
            {#if c.sel}
              <span class="cq-candfiles">
                {#if v.hasRows}
                  <span class="cq-candfiles__head">Your files on this release · {v.rows.length} of its {v.tracks} tracks</span>
                  {#each v.rows as r, i (i)}
                    <span class="cq-candfile">
                      <span class="cq-candfile__pos">{r.pos}</span>
                      <span class="cq-candfile__title">{r.title}</span>
                      <span class="cq-candfile__len">{r.len}</span>
                      <span class="cq-candfile__sub"
                        >{r.file} · release {r.rel}{#if r.moved} · <span class="cq-warn">{r.moved}</span>{/if}{#if r.tagSays} · <span class={r.tagCls}>{r.tagSays}</span>{/if} · <span class={r.fpCls}>{r.fp}</span></span
                      >
                    </span>
                  {/each}
                  {#if v.missing}<span class="cq-candfiles__gap">{v.missing} {v.missing === 1 ? 'track' : 'tracks'} of the release {v.missing === 1 ? 'has' : 'have'} no file here.</span>{/if}
                {:else if v.noRows}
                  <span class="cq-candfiles__gap">No file’s fingerprint is on this release: it is a different album, so its track list isn’t compared.</span>
                {/if}
              </span>
            {:else}
              <span class="cq-candmore">Its files ›</span>
            {/if}
          </button>
        {/each}
      </div>

      <div class="cq-filestable">
      <SectionLabel>Files on the chosen release</SectionLabel>
      {#if v.hasRows}
        <div class="cq-tablebox">
          <!-- Narrower than the shared table, so it fits beside the queue on a computer (rc.13 walk). -->
          <table class="cq-t" style="min-width: 520px;">
            <thead>
              <tr>
                <th scope="col" style="width: 7%;">Track</th>
                <th scope="col" style="width: 25%;">File</th>
                <th scope="col" style="width: 28%;">Title on this release</th>
                <th scope="col" style="width: 15%;">Length</th>
                <th scope="col" style="width: 25%;">Fingerprint</th>
              </tr>
            </thead>
            <tbody>
              {#each v.rows as r, i (i)}
                <tr>
                  <td><span class="cq-mono">{r.pos}</span><span class="cq-small cq-mono" style="color: var(--accent-warn);">{r.moved}</span></td>
                  <td><span style="overflow-wrap: anywhere;">{r.file}</span></td>
                  <td><span style="overflow-wrap: anywhere;">{r.title}</span><span class="cq-small {r.tagCls}">{r.tagSays}</span></td>
                  <td><span class="cq-mono">{r.len}</span><span class="cq-small cq-mono" style="white-space: nowrap;">release {r.rel}</span></td>
                  <td><span class={r.fpCls}>{r.fp}</span></td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
      {#if v.noRows}
        <p class="cq-quiet" style="margin: 0;">No file’s fingerprint is on this release: it is a different album, so its track list isn’t compared.</p>
      {/if}
      </div>
    </div>
  {/if}
</div>
