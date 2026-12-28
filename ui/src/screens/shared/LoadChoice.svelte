<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- The last step of New library and of first start (rc.25 findings; Find25.dc.html): what each
     way of loading does, then Back, Load and identify, Load only. -->
<script>
  /** sure: the profile that writes sure releases by itself, by name. goes: 'move' or 'copy' where the albums go into another folder.
   * @type {{ sure?: string, goes?: string, disabled: boolean, back: () => void, add: (load: 'identify' | 'load') => void }} */
  let { sure = '', goes = '', disabled, back, add } = $props();
</script>

<div class="lc-says">
  <p><strong>Load and identify</strong> reads every file, then looks up on MusicBrainz each folder whose files don’t name a release yet. {sure ? `Releases sure enough are written when it ends, as ${sure} says.` : 'A release is written only when you use it.'}</p>
  <p><strong>Load only</strong> reads every file. Nothing is looked up or changed. Albums whose files have a MusicBrainz ID already {goes ? `are ready to ${goes}` : 'show in Library'}; the rest wait in Identify.</p>
</div>
<div class="lc-acts">
  <button type="button" class="cq-btn cq-btn--ghost lc-back" onclick={back}>Back</button>
  <button type="button" class="cq-btn cq-btn--primary" {disabled} onclick={() => add('identify')}>Load and identify</button>
  <button type="button" class="cq-btn cq-btn--quiet" {disabled} onclick={() => add('load')}>Load only</button>
</div>

<style>
  .lc-says {
    display: flex;
    flex-direction: column;
    gap: 8px;
    font-size: 15px;
    color: var(--ink-body);
  }
  .lc-says p {
    margin: 0;
  }
  .lc-acts {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  @media (max-width: 640px) {
    .lc-acts .cq-btn {
      flex: 1 1 100%;
    }
    .lc-acts .lc-back {
      order: 3;
    }
  }
</style>
