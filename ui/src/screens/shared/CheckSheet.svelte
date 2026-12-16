<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Check the library, said before it starts (George, 16 December 2026): it only reads. -->
<script>
  import { lib, latestCheck } from '../../lib/library.svelte.js';
  import ConfirmSheet from './ConfirmSheet.svelte';

  /** @type {{ go: () => Promise<void> | void, close: () => void }} */
  let { go, close } = $props();

  const library = $derived(lib.libraries[0] ?? null);
  const before = $derived(!!latestCheck()?.finished);
  // Finding 007: 100,000 files read in 59 seconds on R2D2's own disk.
  const lines = $derived(
    before
      ? [`Reads what is new or changed in ${library?.folder ?? 'the library'} since the last check, then writes the health report again. It changes no file.`]
      : [`Reads the tags, covers and folder of every file in ${library?.folder ?? 'the library'} for the health report. It changes no file.`],
  );
  const note = $derived(before ? 'Usually a few seconds.' : 'About a minute for 100,000 files on a local disk; longer over the network.');
</script>

<ConfirmSheet title="Check the library?" {lines} {note} confirm="Check the library" {go} {close} />
