<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Find lyrics, said before it starts (Lyrics.dc.html, canvas version 124; decision 0049):
     how many tracks, from where, about how long, and that nothing is written yet. -->
<script>
  import ConfirmSheet from './ConfirmSheet.svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { lyrics, findLyrics } from '../../lib/lyrics.svelte.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  // LRCLIB asks for about 90 requests a minute; a track may take two (with its album, then without).
  const minutes = $derived(Math.max(1, Math.round((lyrics.tracks * 1.5) / 90)));
  const lines = $derived([
    `The tracks of ${lyrics.albums} ${lyrics.albums === 1 ? 'album' : 'albums'} not looked up yet. Each track without synced lyrics is looked up on LRCLIB by its title, artist, album and length; one with synced lyrics is left as it is.`,
    `About ${minutes < 60 ? `${minutes} ${minutes === 1 ? 'minute' : 'minutes'}` : `${Math.round(minutes / 60)} hours`}: LRCLIB is asked about 90 times a minute. Nothing is written: what is found shows on Library, for you to check and write.`,
  ]);
  async function go() {
    const result = await findLyrics();
    if (isOk(result.status)) say('Looking up lyrics · what is found shows on Library, for you to check and write');
    else failed(result, 'The lyrics look-up didn’t start');
  }
</script>

<ConfirmSheet
  title={lyrics.tracks ? `Find lyrics for ${lyrics.tracks} ${lyrics.tracks === 1 ? 'track' : 'tracks'}?` : 'No track to look up'}
  {lines}
  note="Lyrics are turned on and off in the library’s profile, in Settings → Profiles."
  confirm="Find lyrics"
  ready={lyrics.tracks > 0}
  {go}
  {close}
/>
