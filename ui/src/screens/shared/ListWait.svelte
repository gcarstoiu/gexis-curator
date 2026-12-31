<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- A list that isn't here yet, or couldn't be read (rc.23 findings; Find23.dc.html): its
     shape and what is being read, never that it is empty. In a sheet or a card, one line. -->
<script>
  import { refused, answerTo } from '../../lib/live.svelte.js';

  /** @type {{ what: string, failed?: boolean, covers?: boolean, line?: boolean, again?: () => void, path?: string }} */
  let { what, failed = false, covers = false, line = false, again, path = '' } = $props();
  // What the service said when it answered with an error: of any kind if it is the disk or the
  // curator's records, else of the request this list asked.
  // The service's words for what its own request was answered with (a refusal, or an error with
  // its reference in the log); "didn't answer" only where no answer came.
  const told = $derived(answerTo(path));
  const said = $derived(refused.text && refused.kind === 'storage' ? refused.text : (told?.text ?? ''));
  const answeredNot = $derived(!said && !!told);
</script>

{#if failed && line}
  <div class="cq-row" role="alert"><span class="cq-hint cq-warn">The {what} couldn’t be read.{#if said}{' '}{said.charAt(0).toUpperCase() + said.slice(1)}{:else if answeredNot}{' '}The curator answered, but not with it.{/if}</span><button type="button" class="cq-btn cq-btn--quiet" onclick={again}>Try again</button></div>
{:else if failed}
  <div class="cq-empty" style="margin: 12px auto;">
    <h2 class="cq-h2" style="margin: 0;">The {what} couldn’t be read</h2>
    <p class="cq-sub" style="margin: 0;">{said ? said.charAt(0).toUpperCase() + said.slice(1) : answeredNot ? 'The curator answered, but not with it.' : 'The curator didn’t answer.'} Nothing was changed.</p>
    <button type="button" class="cq-btn cq-btn--quiet" onclick={again}>Try again</button>
  </div>
{:else}
  <p class="cq-hint" role="status" style="margin: 0;">Reading the {what}…</p>
  {#if !line}
    <div class={covers ? 'lw-grid' : 'lw-rows'} aria-hidden="true">
      {#each { length: covers ? 12 : 6 } as _, i (i)}<div class={covers ? 'lw-card' : 'lw-row'}></div>{/each}
    </div>
  {/if}
{/if}

<style>
  .lw-rows {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .lw-row {
    height: 62px;
    border-radius: 12px;
    background: linear-gradient(90deg, rgba(233, 238, 242, 0.05), rgba(233, 238, 242, 0.09), rgba(233, 238, 242, 0.05));
  }
  .lw-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 18px;
  }
  .lw-card {
    aspect-ratio: 1;
    border-radius: 12px;
    background: linear-gradient(135deg, rgba(233, 238, 242, 0.05), rgba(233, 238, 242, 0.09));
  }
  @media (max-width: 640px) {
    .lw-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
</style>
