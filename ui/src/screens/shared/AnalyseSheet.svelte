<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Analyse the albums' sound, said before it starts (SoundAnalysis.dc.html, canvas version
     121; decision 0047): how many, what is worked out where, how long at the user's
     settings, and that nothing is written until it is checked and written (decision 0081). -->
<script>
  import ConfirmSheet from './ConfirmSheet.svelte';
  import { isOk } from '../../lib/api.js';
  import { say, failed } from '../../lib/toast.svelte.js';
  import { current } from '../../lib/library.svelte.js';
  import { sound, analyse, duration } from '../../lib/sound.svelte.js';
  import { WHEN } from '../settings/mock.js';

  /** @type {{ close: () => void }} */
  let { close } = $props();
  const n = $derived(sound.albums ?? 0);
  const models = $derived(sound.models === 'ready');
  const lines = $derived.by(() => {
    const library = current();
    const perAlbum = library?.counts?.albums ? library.counts.files / library.counts.albums : 10;
    const s = sound.settings;
    const long = duration(Math.round(n * perAlbum), s, models);
    const when = s.when === 'between' ? `between ${s.from} and ${s.until}` : (WHEN.find(([id]) => id === s.when)?.[1] ?? '').toLowerCase();
    return [
      `Each track’s tempo and key${models ? ', and its moods and styles,' : ''} worked out from the sound on this server. Nothing is sent anywhere.`,
      'Nothing is written: what is found shows on Library, for you to check and write. Styles are added to the genres; a tempo or key already in a file is kept, and one the analysis isn’t sure of is shown, not written.',
      long
        ? `It takes ${long} at your settings (${when}, ${s.at} ${s.at === 1 ? 'album' : 'albums'} at once); slower processors take longer. It pauses and carries on by itself, and after a restart.`
        : 'The analysis is paused in Settings → Sound: it starts once you choose when it runs.',
      ...(models ? [] : ['Moods and styles need the mood and style models, downloaded once in Settings → Sound. Without them, only tempo and key.']),
    ];
  });
  async function go() {
    const result = await analyse();
    if (isOk(result.status)) say('Analysing · what is found shows on Library, for you to check and write');
    else failed(result, 'The analysis didn’t start');
  }
</script>

<ConfirmSheet
  title={n ? `Analyse ${n} ${n === 1 ? 'album' : 'albums'}?` : 'No album to analyse'}
  {lines}
  note="When it runs, how many albums at once and its priority are set in Settings → Sound."
  confirm="Analyse"
  ready={n > 0}
  {go}
  {close}
/>
