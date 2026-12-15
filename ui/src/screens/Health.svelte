<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Ports design/screens/Health.dc.html -->
<script>
  import SectionLabel from '../lib/ds/SectionLabel.svelte';
  import { go } from '../lib/router.svelte.js';
  import { say } from '../lib/toast.svelte.js';
  import { TILES } from './health/mock.js';

  let now = $state(true);
  /** @type {[string, boolean][]} */
  const modes = [
    ['Before the last apply', false],
    ['Now', true]
  ];
  const tiles = $derived(
    TILES.map(([before, after, of, label, delta]) => ({
      num: now ? after : before,
      of,
      label: label.replace(' (mock)', ''),
      delta: now ? delta : 'as checked on 14 December, 21:40',
      deltaCls: now && delta.startsWith('+') ? 'cq-ok' : ''
    }))
  );
  const artCount = $derived(now ? 33 : 45);
  const galaxyArt = $derived(now ? 'in the preview, cover found' : 'no cover in any file');

  const check = () => say('Health check queued · it reads every file and changes nothing');
  const match = () => say('Queued for matching · it shows up in review or the preview');
</script>

<div class="cq-page">
  <div class="cq-pagehead">
    <div>
      <h1 class="cq-h1">Library health</h1>
      <p class="cq-sub" data-unwired="ph-health-report">Music · read from the files, nothing changed · checked 14 December, 21:40 · 772 files</p>
    </div>
    <div class="cq-row">
      <div class="cq-seg" role="tablist" aria-label="Compare">
        {#each modes as [label, v] (label)}
          <button type="button" role="tab" aria-selected={now === v} class={now === v ? 'is-on' : ''} onclick={() => (now = v)}>{label}</button>
        {/each}
      </div>
      <button type="button" class="cq-btn cq-btn--quiet" data-unwired="ph-health-report" onclick={check}>Check again</button>
    </div>
  </div>

  <div class="cq-grid" data-unwired="ph-health-report">
    {#each tiles as t (t.label)}
      <div class="cq-tile">
        <span class="cq-tile__num">{t.num}<span class="cq-quiet" style="font-size: 16px;">{' ' + t.of}</span></span>
        <span class="cq-tile__label">{t.label}</span>
        <span class="cq-hint {t.deltaCls}">{t.delta}</span>
      </div>
    {/each}
  </div>

  <div class="cq-grid2">
    <section class="cq-card" aria-label="No tags at all" data-unwired="ph-health-report">
      <SectionLabel count={4}>No tags at all</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Aerotrio</span><span class="cq-li__meta">Aerotrio · 10 files · Ogg Vorbis</span></div><button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-matching" onclick={match}>Match</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">The Pink and Black Album</span><span class="cq-li__meta">Dog Park Dissidents · 13 files · MP3</span></div><button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-matching" onclick={match}>Match</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Urban Life</span><span class="cq-li__meta">Electro Outlet · 4 files · waits for review</span></div><button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('review')}>Review</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Lost and Salvaged #05: Tiny Pill-Sized Plasma Bulb</span><span class="cq-li__meta">Yukiga Futte Uresii · 5 files · FLAC</span></div><button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-matching" onclick={match}>Match</button></div>
      </div>
    </section>

    <section class="cq-card" aria-label="Title tags that name another track" data-unwired="ph-health-report">
      <SectionLabel count={2}>Title tags that name another track</SectionLabel>
      <p class="cq-hint">The fingerprint says one recording, the title tag names another track of the same album.</p>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Age of Feminine</span><span class="cq-li__meta">Kellee Maize · 7 of 11 files · waits for review</span></div><button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('review')}>Review</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">.geom</span><span class="cq-li__meta">Lalo · 2 of 5 files, which hold each other’s audio · waits for review</span></div><button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('review')}>Review</button></div>
      </div>
    </section>

    <section class="cq-card" aria-label="Some tags missing" data-unwired="ph-health-report">
      <SectionLabel count={4}>Some tags missing</SectionLabel>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Improvisions</span><span class="cq-li__meta">Hydra feat. Stereorent · only title tags, every one reads “tmp”</span></div><button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('review')}>Review</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Songs of the Stars</span><span class="cq-li__meta">Nezumi · no album tag, every track number is 1</span></div><button type="button" class="cq-btn cq-btn--ghost" data-unwired="ph-matching" onclick={match}>Match</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Terribly Good</span><span class="cq-li__meta">zczero · 3 files without a track number, 2 share track 2 · in the preview</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('preview')}>Preview</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title cq-quiet">1 more</span></div></div>
      </div>
    </section>

    <section class="cq-card" aria-label="Artwork" data-unwired="ph-health-report">
      <SectionLabel count={artCount}>Without a front cover</SectionLabel>
      <p class="cq-hint">A cover counts when it is embedded in every file and saved in the folder.</p>
      <div class="cq-list">
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Galaxy Sleep</span><span class="cq-li__meta">AAGSF · {galaxyArt}</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('preview')}>Preview</button></div>
        <div class="cq-li"><div class="cq-li__main"><span class="cq-li__title">Adjusted For Low Noise Tape</span><span class="cq-li__meta">Bluebridge Quartet · in the preview, cover found</span></div><button type="button" class="cq-btn cq-btn--ghost" onclick={() => go('preview')}>Preview</button></div>
      </div>
    </section>
  </div>
</div>
