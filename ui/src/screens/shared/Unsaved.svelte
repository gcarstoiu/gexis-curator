<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An editor about to close with changes in it (decision 0095; Better25.dc.html): a tap outside
     it, Escape or Close asks first, where Save and Cancel were. -->
<script>
  import { givesBack } from '../../lib/onTop.js';

  /** @type {{ n: number, keep: () => void, discard: () => void }} */
  let { n, keep, discard } = $props();
  /** @param {HTMLElement} node */
  const focused = (node) => node.focus();
</script>

<div class="ed-foot un" role="alertdialog" aria-label="{n === 1 ? '1 change isn’t' : `${n} changes aren’t`} saved">
  <strong>{n === 1 ? '1 change isn’t' : `${n} changes aren’t`} saved</strong>
  <button type="button" class="cq-btn cq-btn--ghost cq-warn" onclick={discard}>Discard {n === 1 ? 'it' : 'them'}</button>
  <button type="button" class="cq-btn cq-btn--primary" onclick={keep} use:givesBack use:focused>Keep editing</button>
</div>

<style>
  .un {
    border-top-color: rgba(224, 167, 88, 0.6);
    background: linear-gradient(rgba(224, 167, 88, 0.12), rgba(224, 167, 88, 0.12)), var(--bg-panel);
  }
  .un strong {
    margin-right: auto;
  }
</style>
