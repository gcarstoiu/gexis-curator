<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Look the album artists up, said before it starts (ArtistInfo.dc.html, canvas version 101;
     decision 0044): how many, which sources in which order, and that nothing is written. -->
<script>
  import ConfirmSheet from './ConfirmSheet.svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { artists, lookUp } from '../../lib/artists.svelte.js';
  import { SOURCE_NAMES } from '../settings/mock.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  const plan = $derived(artists.plan);
  /** @param {string[]} ids */
  const names = (ids) => ids.map((s) => SOURCE_NAMES[s]).join(', then ') || 'none';
  const lines = $derived.by(() => {
    if (!plan) return ['Working out which artists to look up…'];
    const out = [
      `The album artists of this library with a MusicBrainz artist, a folder of their own, and no picture or artist.nfo there yet.${plan.without_folder ? ` ${plan.without_folder} more have no folder of their own and are left out until their albums are in one.` : ''}`,
      `Each is looked up on MusicBrainz${plan.mirror ? ' (your mirror)' : ''}, then: picture from ${names(plan.order.picture)}; background from ${names(plan.order.background)}; biography from ${names(plan.order.biography)}.`,
      'Nothing is written: what is found shows on Library, with its source and licence, for you to check and write.',
    ];
    return out;
  });
  async function go() {
    const result = await lookUp();
    if (isOk(result.status)) say('Looking artists up · nothing is written');
    else failed(result, 'The artist look-up didn’t start');
  }
</script>

<ConfirmSheet
  title={plan ? (plan.artists ? `Look up ${plan.artists} ${plan.artists === 1 ? 'artist' : 'artists'}?` : 'No artist to look up') : 'Look up artists?'}
  {lines}
  note="The order of sources is set in the library’s profile, in Settings → Profiles."
  confirm="Look them up"
  ready={!!plan?.artists}
  {go}
  {close}
/>
