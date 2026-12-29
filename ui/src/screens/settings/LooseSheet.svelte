<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- What becomes of a library's folders of loose tracks (decision 0097), as drawn on the
     canvas page "Loose tracks" (Loose.dc.html): each in its own album by default (0129). -->
<script>
  import { onMount, untrack } from 'svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { WAYS, wayName, setLoose } from '../../lib/loose.svelte.js';
  import { onTop } from '../../lib/onTop.js';

  /** @type {{ library: import('../../lib/library.svelte.js').Library, close: () => void }} */
  let { library, close } = $props();
  let draft = $state(untrack(() => library.loose));
  let busy = $state(false);
  /** @type {HTMLDivElement | undefined} */
  let dialog = $state();
  onMount(() => dialog?.focus());

  async function save() {
    if (busy) return;
    const chosen = draft;
    if (chosen === library.loose) {
      close();
      return;
    }
    busy = true;
    const result = await setLoose(library.id, { way: chosen });
    busy = false;
    close();
    if (!isOk(result.status)) failed(result, 'The choice wasn’t saved');
    else say(`Loose tracks: ${wayName(chosen).toLocaleLowerCase()}`);
  }
</script>

<button type="button" class="cq-scrim" aria-label="Close" onclick={close}></button>
<div class="cq-modal" role="dialog" aria-modal="true" aria-labelledby="lo-title" tabindex="-1" style="outline: none;" bind:this={dialog} use:onTop={close}>
  <div class="cq-stack" style="gap: 16px;">
    <h2 id="lo-title" class="cq-h2" style="margin: 0;">Loose tracks</h2>
    <p class="cq-sub" style="margin: 0;">For {library.name}. A folder can hold single tracks of many albums. Those that make up enough of an album become that album, as the library’s profile says; this says where the rest goes, unless you choose another way in Identify.</p>
    <div class="cq-stack" role="radiogroup" aria-label="Loose tracks" style="gap: 10px;">
      {#each WAYS as [id, title, note] (id)}
        {@const on = id === draft}
        <button type="button" role="radio" aria-checked={on ? 'true' : 'false'} class="cq-choice {on ? 'is-on' : ''}" disabled={busy} onclick={() => (draft = id)}
          ><span class="cq-radio" aria-hidden="true"></span><span style="display: flex; flex-direction: column; gap: 4px;"><strong>{title}</strong><span class="cq-hint">{note}{id === 'albums' ? ' The default.' : ''}</span></span></button
        >
      {/each}
    </div>
    <p class="cq-hint" style="margin: 0;">What was written already stays as it is.</p>
    <div class="cq-row">
      <button type="button" class="cq-btn cq-btn--primary" disabled={busy} onclick={save}>Save</button>
      <button type="button" class="cq-btn cq-btn--ghost" disabled={busy} onclick={close}>Cancel</button>
    </div>
  </div>
</div>
