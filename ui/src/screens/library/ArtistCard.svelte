<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- An artist opened on the Library page's By artist view (ArtistInfo.dc.html, canvas version
     101; decision 0044): its picture, facts, biography and credits, where it stands, and Put
     back or Look up again. -->
<script>
  import ConfirmSheet from '../shared/ConfirmSheet.svelte';
  import { go } from '../../lib/router.svelte.js';
  import { say } from '../../lib/toast.svelte.js';
  import { lookUp, lookUpAgain, putBackArtists, pictureUrl, credits, factsLine } from '../../lib/artists.svelte.js';

  /** @type {{ artist: import('../../lib/artists.svelte.js').Artist }} */
  let { artist } = $props();
  let asking = $state(false);
  const url = $derived(pictureUrl(artist));
  const chip = $derived.by(() => {
    if (!artist.folder) return { text: 'no folder of its own', cls: '' };
    if (artist.state === 'written') return { text: `saved in ${artist.folder}/`, cls: 'cq-chip--ok' };
    if (artist.state === 'writing') return { text: 'being written', cls: 'cq-chip--ok' };
    if (artist.state === 'found') return { text: 'waiting in the preview', cls: '' };
    if (artist.state === 'dismissed') return { text: 'removed from the preview', cls: '' };
    if (artist.state === 'nothing') return { text: 'nothing found', cls: '' };
    if (artist.state === 'failed') return { text: 'look-up failed', cls: 'cq-chip--warn' };
    return { text: 'not looked up yet', cls: '' };
  });

  async function again() {
    if (!artist.id) return;
    await lookUpAgain(artist.id);
    const { status } = await lookUp();
    say(status === 202 ? `Looking ${artist.name} up again · nothing is written` : 'A look-up is running already, or there is nothing to look up');
  }
  async function putBack() {
    if (!artist.id) return;
    const { status } = await putBackArtists([artist.id]);
    say(status === 202 ? `Putting ${artist.name}’s files back · a file changed since is kept` : 'Nothing to put back');
  }
</script>

<div class="ai-card">
  {#if url}<img class="ai-big" src={url} alt={'Picture of ' + artist.name} />{:else}<div class="ai-big is-none">No picture</div>{/if}
  <div class="cq-stack" style="gap: 8px; min-width: 0;">
    <div class="cq-row" style="justify-content: space-between; align-items: flex-start;">
      <span class="cq-sub" style="margin: 0;">{factsLine(artist)}</span>
      <span class="cq-chip {chip.cls}">{chip.text}</span>
    </div>
    {#if artist.detail?.bio}<p class="ai-bio">{artist.detail.bio.text}</p>{/if}
    {#if artist.detail}<p class="cq-hint" style="margin: 0;">{credits(artist)}</p>{/if}
    {#if artist.detail?.bio?.page}<a class="lb-release" style="color: var(--accent-lms); font-weight: 600; font-size: 14px;" href={artist.detail.bio.page} target="_blank" rel="noopener noreferrer">Read on {artist.detail.bio.source} ↗</a>{/if}
    {#if !artist.folder}<p class="cq-hint" style="margin: 0;">Its albums aren’t in one folder of their own, so nothing is written for it until they are.</p>{/if}
    <div class="cq-row" style="gap: 8px;">
      {#if artist.state === 'written'}
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => (asking = true)}>Put back</button>
      {:else if artist.state === 'found'}
        <button type="button" class="cq-btn cq-btn--quiet" onclick={() => go('preview')}>Open the preview</button>
      {:else if artist.folder && artist.state !== 'writing'}
        <button type="button" class="cq-btn cq-btn--quiet" onclick={again}>Look up again</button>
      {/if}
    </div>
  </div>
</div>

{#if asking}
  <ConfirmSheet
    title={`Put back ${artist.name}’s files?`}
    lines={[`Removes what the curator wrote into ${artist.folder}/: ${(artist.detail?.written ?? []).map((f) => f.name).join(', ')}.`, 'A file changed since it was written is kept. What was found waits in the preview again.']}
    confirm="Put back"
    go={putBack}
    close={() => (asking = false)}
  />
{/if}
